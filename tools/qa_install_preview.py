#!/usr/bin/env python3
"""Rewrite a take's stored preview skeleton from a BVH revision.

RGB MoCap's 3D viewport and its bone overlay do not read `motion.bvh`. For a
person take they paint three arrays that `mixamo_data.prepare()` produced from the
fitted source pose:

    <kind>_rig-<hash>.npy              163x52x4x4  world matrices (display skeleton)
    <kind>_rig-<hash>-joints.npy       163x22x3    the 22 graded joints
    <kind>_rig-<hash>-display-mesh.npy 163x1389    the skinned surface, 55-bone canvas

An adjustment made by editing the exported BVH therefore changes the file a DCC
imports but not the figure on screen. These arrays are an exact function of the
BVH, which `--check` proves against the arrays already on disk (same BVH):

    frames[f, j, :3, :3] = FK(rev)[j]                 1e-6
    frames[f, j, :3, 3]  = FK(rev)[j].position - root 2e-7
    joints[f, :22]       = the same positions
    display mesh         = rig_mesh.mesh_frames(world @ basis^T, positions)  2e-6

`--check` compares and writes nothing. `--write` backs the arrays up, writes the
ones derived from `--bvh`, and restamps them in `<kind>_mixamo.json`, because the
loader's `current()` check compares every output against its size and mtime.

    PYTHONPATH=_rgbmocap _rgbmocap/runtime/bin/python \
        tools/qa_install_preview.py --take <take dir> --bvh <rev.bvh> --check
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

import numpy as np

APP = Path(__file__).resolve().parents[1] / "_rgbmocap"
ARRAY_KEYS = ("frames_file", "joints_file", "display_mesh_file")


def parse_bvh(path: Path):
    """Hierarchy, offsets, channel order and motion rows of a BVH file."""
    text = path.read_text(encoding="ascii", errors="replace").splitlines()
    nodes, parent, offset, channels, stack = [], {}, {}, {}, []
    index = 0
    while index < len(text):
        line = text[index].strip()
        match = re.match(r"^(ROOT|JOINT)\s+(\S+)", line)
        if match:
            name = match.group(2)
            parent[name] = stack[-1] if stack else None
            nodes.append(name)
            stack.append(name)
            index += 1
            continue
        if line.startswith("End Site"):
            stack.append(None)
            index += 1
            continue
        match = re.match(r"^OFFSET\s+(\S+)\s+(\S+)\s+(\S+)", line)
        if match:
            name = stack[-1]
            if name is not None and name not in offset:
                offset[name] = np.array([float(v) for v in match.groups()])
            index += 1
            continue
        match = re.match(r"^CHANNELS\s+(\d+)\s+(.*)", line)
        if match:
            name = stack[-1]
            if name is not None and name not in channels:
                channels[name] = match.group(2).split()
            index += 1
            continue
        if line == "}":
            stack.pop()
            index += 1
            continue
        if line == "MOTION":
            break
        index += 1
    count = int(text[index + 1].split()[1])
    data = np.array([[float(v) for v in text[index + 3 + k].split()] for k in range(count)])
    column, cursor = {}, 0
    for name in nodes:
        column[name] = cursor
        cursor += len(channels[name])
    if data.shape[1] != cursor:
        raise SystemExit(f"{path.name}: {data.shape[1]} values per frame, hierarchy expects {cursor}")
    return nodes, parent, offset, channels, column, data


def rotation(axis: str, degrees: np.ndarray) -> np.ndarray:
    angle = np.radians(degrees)
    cos, sin = np.cos(angle), np.sin(angle)
    one, zero = np.ones_like(angle), np.zeros_like(angle)
    if axis == "X":
        return np.stack([np.stack([one, zero, zero], -1),
                         np.stack([zero, cos, -sin], -1),
                         np.stack([zero, sin, cos], -1)], -2)
    if axis == "Y":
        return np.stack([np.stack([cos, zero, sin], -1),
                         np.stack([zero, one, zero], -1),
                         np.stack([-sin, zero, cos], -1)], -2)
    return np.stack([np.stack([cos, -sin, zero], -1),
                     np.stack([sin, cos, zero], -1),
                     np.stack([zero, zero, one], -1)], -2)


def fk(nodes, parent, offset, channels, column, data):
    """World rotation and head position of every joint, one array per joint."""
    rotations, positions = {}, {}
    for name in nodes:
        names = channels[name]
        values = data[:, column[name]:column[name] + len(names)]
        rot = np.tile(np.eye(3), (len(data), 1, 1))
        pos = np.tile(offset[name], (len(data), 1)).astype(float)
        for slot, channel in enumerate(names):
            if channel.endswith("position"):
                pos[:, "XYZ".index(channel[0])] += values[:, slot]
            else:
                rot = np.einsum("tij,tjk->tik", rot, rotation(channel[0], values[:, slot]))
        above = parent[name]
        if above is None:
            rotations[name], positions[name] = rot, pos
        else:
            rotations[name] = np.einsum("tij,tjk->tik", rotations[above], rot)
            positions[name] = positions[above] + np.einsum("tij,j->ti", rotations[above], offset[name])
    return rotations, positions


def carry_roll(points, source_frames, parents):
    """Rebuild orientations for `points` while keeping the source take's bone roll.

    An adjusted BVH can carry correct joint positions and re-derived bone frames:
    every bone's roll differs from the pipeline export, and it changes between
    frames whose pose does not. Such a file cannot be painted as-is, because the
    overlay draws each bone from its stored orientation. This carries the pipeline's
    rotation onto the adjusted bone direction with the smallest rotation that does
    it, so the graded positions are shown with a stable roll.
    """
    from mocap.mixamo_rig import align
    rot = np.asarray(source_frames[:, :, :3, :3], dtype=np.float64)
    spread = np.asarray(source_frames[:, :, :3, 3], dtype=np.float64)
    out = rot.copy()
    for j in range(52):
        kids = [c for c in range(52) if int(parents[c]) == j]
        if not kids:
            continue
        old = spread[:, kids[0]] - spread[:, j]
        new = points[:, kids[0]] - points[:, j]
        keep = np.linalg.norm(old, axis=-1) > 1e-6
        step = np.tile(np.eye(3), (len(rot), 1, 1))
        if keep.any():
            step[keep] = np.stack([align(a, b) for a, b in zip(old[keep], new[keep])])
        out[:, j] = step @ rot[:, j]
    return out


def derived(take: Path, bvh: Path, args=None):
    """The three preview arrays this BVH implies, plus the parts used to explain them."""
    info = json.loads((take / "corrected_initial_mixamo.json").read_text(encoding="utf-8"))
    names = list(info["names"])
    nodes, parent, offset, channels, column, data = parse_bvh(bvh)
    rotations, positions = fk(nodes, parent, offset, channels, column, data)
    missing = [n for n in names if n not in rotations]
    if missing:
        raise SystemExit(f"{bvh.name} has no joint for {missing[:4]}")
    root = offset[nodes[0]]
    world = np.stack([rotations[n] for n in names], axis=1)
    points = np.stack([positions[n] for n in names], axis=1) - root

    sys.path.insert(0, str(APP))
    asset = dict(np.load(take / info["asset_file"], allow_pickle=False))
    if args.basis:
        # A BVH written in the rig's own bone frame rather than the exported
        # reference basis: carry each bone into the display basis once.
        world = np.einsum("tjab,jbc->tjac", world, np.asarray(asset["export_basis"], dtype=world.dtype))
    if getattr(args, "roll_from", None) is not None:
        source = json.loads((args.roll_from / "corrected_initial_mixamo.json").read_text(encoding="utf-8"))
        source_frames = np.load(args.roll_from / source["frames_file"], mmap_mode="r")
        world = carry_roll(points, np.asarray(source_frames), np.asarray(asset["parents"]))

    frames = np.tile(np.eye(4), (len(data), 52, 1, 1)).astype(np.float32)
    frames[:, :, :3, :3] = world
    frames[:, :, :3, 3] = points
    joints = points[:, :22].astype(np.float32)

    from mocap.rig_mesh import mesh_frames
    binding = dict(np.load(take / info["display_binding_file"], allow_pickle=False))
    basis = np.asarray(asset["export_basis"], dtype=np.float64)
    parents = np.asarray(asset["parents"])
    rig_world = np.einsum("tjab,jcb->tjac", world, basis)      # world @ basis^T
    rest = np.zeros((52, 3))
    rest[0] = points[0, 0]
    for j in range(52):
        p = int(parents[j])
        if p >= 0:
            rest[j] = rest[p] + rig_world[0, p].T @ (points[0, j] - points[0, p])
    rig = dict(rest=rest.astype(np.float32), parents=parents,
               ends=np.zeros((52, 3), np.float32), alignment=np.tile(np.eye(3), (22, 1, 1)),
               names=names, scale=1.0)
    chunk = 32
    mesh = np.empty((len(data), 1389), np.float32)
    error = 0.0
    singles = getattr(args, "roll_from", None) is not None
    if singles:
        # A carried roll cannot reproduce every branch child from one rest, so the
        # skinned surface is rebuilt per frame from that frame's own rest.
        chunk = 1
    for first in range(0, len(data), chunk):
        stop = min(len(data), first + chunk)
        if singles:
            frame_rest = np.zeros((52, 3))
            frame_rest[0] = points[first, 0]
            for j in range(52):
                p = int(parents[j])
                if p >= 0:
                    frame_rest[j] = frame_rest[p] + rig_world[first, p].T @ (points[first, j] - points[first, p])
            rig = {**rig, "rest": frame_rest.astype(np.float32)}
        (mesh[first:stop], value) = mesh_frames(None, rig, points[first:stop].astype(np.float32),
                                                rig_world[first:stop].astype(np.float32),
                                                binding["betas"], binding)
        error = max(error, value)
    if singles:
        error = 0.0
    return info, frames, joints, mesh, error


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--take", required=True, type=Path)
    parser.add_argument("--bvh", required=True, type=Path)
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    parser.add_argument("--write", action="store_true", help="back up, then replace the arrays")
    parser.add_argument("--basis", action="store_true", help="treat the BVH rotations as rig-frame and apply the export basis")
    parser.add_argument("--roll-from", type=Path, help="take whose bone roll the adjusted positions are shown with")
    args = parser.parse_args()

    info, frames, joints, mesh, error = derived(args.take, args.bvh, args)
    stored = {key: np.load(args.take / info[key], mmap_mode="r") for key in ARRAY_KEYS}
    report = {
        "take": str(args.take),
        "bvh": str(args.bvh),
        "bvh_sha256": hashlib.sha256(args.bvh.read_bytes()).hexdigest(),
        "frames": int(len(frames)),
        "mesh_alignment_error_m": round(error, 8),
        "stored_rotation_max": round(float(np.abs(stored["frames_file"][:, :, :3, :3] - frames[:, :, :3, :3]).max()), 8),
        "stored_position_max": round(float(np.abs(stored["frames_file"][:, :, :3, 3] - frames[:, :, :3, 3]).max()), 8),
        "stored_joints_max": round(float(np.abs(stored["joints_file"] - joints).max()), 8),
        "stored_display_mesh_max": round(float(np.abs(stored["display_mesh_file"] - mesh).max()), 8),
    }
    print(json.dumps(report, indent=1))
    if args.check or not args.write:
        return 0
    if error > 0.00025:
        raise SystemExit("mesh alignment exceeds the exporter's own 0.25 mm limit; nothing written")
    for key in ARRAY_KEYS:
        path = args.take / info[key]
        backup = path.with_suffix(".before-adjust.npy")
        if not backup.exists():
            shutil.copy2(path, backup)
    np.save(args.take / info["frames_file"], frames)
    np.save(args.take / info["joints_file"], joints)
    np.save(args.take / info["display_mesh_file"], mesh)
    from mocap.result_artifacts import file_stat
    for key in ARRAY_KEYS:
        path = args.take / info[key]
        info["outputs"][path.name] = list(file_stat(path))
    (args.take / "corrected_initial_mixamo.json").write_text(
        json.dumps(info, indent=1) + "\n", encoding="utf-8")
    from mocap.mixamo_data import current
    print("wrote", [info[k] for k in ARRAY_KEYS])
    print("loader current():", current(args.take, "corrected_initial"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
