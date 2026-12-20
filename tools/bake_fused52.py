"""Bake the graded fused 52-bone take onto the base character, for O3DE.

    blender -b --factory-startup --python tools/bake_fused52.py -- \
        [--bvh out/mocap_delivery/cam2_cam3_fused_52/fused_motion.bvh] \
        [--out out/mocap52/fused52] [--width 540] [--height 720] [--no-render]

Why this is not `bake_combat_review.py`. `mocap52.read_bvh` models the source the way a
Mixamo BVH reads: a column rest, every joint's own frame the identity, bone axis = world
up. That is true of `Combat_Vol2/*.bvh` and it is **not** true of this delivery: the fused
file is written with the reference rig's per-bone Euler orders and rolls, so its OFFSET
lines are not a column (`Hips` OFFSET 0.0024 0.8424 0.0242) and its joints carry rest
rotations. Read with the column assumption the take lands at a 180 deg mean bone-direction
error and a 45 deg pelvis error -- a fully turned body, not a small offset (measured; see
the `COLUMN-READ` lines this file prints before refusing).

So the source is taken from **Blender's own BVH importer**, which Quality already checked
against `fused_mesh.npz` to under 1 mm, and handed to `mocap52.transfer_world` the way that
function documents for a Blender-imported skeleton: `rest_rot` per joint, `axis=(0,1,0)`.
The importer's frame is yawed 180 deg into the character's (front +Y), measured from the
foot->toe direction at frame 1 rather than assumed.

From there the approved pipeline applies unchanged: `apply_pose` keys the rig, the review
video is rendered in Blender's own frame, and the GLB is exported for O3DE with **no** extra
placement -- see the note at the export for why an added half turn is what shipped the 26 Nov
build upside down.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402
import mocap52                                                     # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--bvh", default="out/mocap_delivery/cam2_cam3_fused_52/fused_motion.bvh")
ap.add_argument("--out", default="out/mocap52/fused52")
ap.add_argument("--width", type=int, default=540)
ap.add_argument("--height", type=int, default=720)
ap.add_argument("--no-render", action="store_true")
ap.add_argument("--stills", action="store_true",
                help="render a spread of stills and stop, to look before the full bake")
args = ap.parse_args(argv)

NAME = "cam2_cam3_fused_52"
BVH = os.path.abspath(args.bvh)
OUT = os.path.abspath(args.out)
os.makedirs(OUT, exist_ok=True)
t0 = time.time()


def rot_z(a):
    s, c = math.sin(a), math.cos(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


# --- 1. the take, through Blender's importer ------------------------------------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 30, 1.0
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False, global_scale=1.0)
take_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
act = take_arm.animation_data.action if take_arm.animation_data else None
if act is None:
    raise SystemExit("the importer produced no action")
first, last = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
mw = take_arm.matrix_world.copy()
bones = list(take_arm.data.bones)
names = [b.name for b in bones]
index = {n: i for i, n in enumerate(names)}
parents = np.array([index[b.parent.name] if b.parent else -1 for b in bones])
rest = np.array([np.array((mw @ b.matrix_local).to_3x3().normalized()) for b in bones])
F = last - first + 1
rot = np.zeros((F, len(bones), 3, 3))
head = np.zeros((F, len(bones), 3))
for i, f in enumerate(range(first, last + 1)):
    scene.frame_set(f)
    for j, b in enumerate(bones):
        m = mw @ take_arm.pose.bones[b.name].matrix
        rot[i, j] = np.array(m.to_3x3().normalized())
        head[i, j] = np.array(m.translation)
print("TAKE %s: %d bones, frames %d..%d (%d), scene fps %d"
      % (os.path.basename(BVH), len(bones), first, last, F, scene.render.fps), flush=True)

# tails from the first child, as `mocap52.fk` reports them (a leaf keeps a short stub)
tail = np.zeros_like(head)
for j, p in enumerate(parents):
    kids = sorted((k for k in range(len(parents)) if parents[k] == j), key=lambda k: names[k])
    if kids:
        tail[:, j] = head[:, kids[0]]
    else:
        tail[:, j] = head[:, j] + 0.02 * (rot[:, j] @ np.array([0.0, 1.0, 0.0]))

# --- 2. into the character's frame ----------------------------------------------------
fwd = head[0, index["LeftToeBase"]] - head[0, index["LeftFoot"]]
fwd[2] = 0.0
fwd /= max(np.linalg.norm(fwd), 1e-9)
yaw = max((0.0, math.pi), key=lambda a: (rot_z(a) @ fwd)[1])
aligned = rot_z(yaw) @ fwd
print("FACING foot->toe frame 1 (%+.3f %+.3f %+.3f) -> correction %+.1f deg -> (%+.3f %+.3f)"
      % (*fwd, math.degrees(yaw), aligned[0], aligned[1]), flush=True)
if aligned[1] < 0.90:
    raise SystemExit("the take's front is not +-Y after the yaw; refusing to guess")
c = rot_z(yaw)
rot = np.einsum("ab,fsbc->fsac", c, rot)
rest = np.einsum("ab,sbc->sac", c, rest)
head = np.einsum("ab,fsb->fsa", c, head)
tail = np.einsum("ab,fsb->fsa", c, tail)

# what the column read would have produced, so the reason for this file is on the record
try:
    col = mocap52.transfer(mocap52.read_bvh(BVH), {"names": names, "parents": parents,
                                                   "head": head[0], "rot": rest},
                           roll=1.0, verbose=False)
    print("COLUMN-READ (rejected): bone direction %.1f deg mean, pelvis %.1f deg"
          % (col["metrics"]["direction_mean_all_deg"], col["metrics"]["pelvis_axis_deg"][0]),
          flush=True)
except Exception as exc:                                            # noqa: BLE001
    print("COLUMN-READ (rejected) failed: %s: %s" % (type(exc).__name__, exc), flush=True)

# --- 3. the character and the transfer ------------------------------------------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 30, 1.0
arm, mesh = B.load_rig(B.CATALOG)
mesh.hide_render = False
mesh.hide_viewport = False
rig = B.rig_arrays(arm)
R_NAMES = list(rig["names"])
R_PAR = np.asarray(rig["parents"])
R_HEAD = np.asarray(rig["head"], float)
R_ROT = np.asarray(rig["rot"], float)
J = len(R_NAMES)
ORDER = list(mocap52.topo(R_PAR))
src_index = {n: i for i, n in enumerate(names)}
PAIR = {j: src_index[mocap52.TARGET_TO_SOURCE[n]] for j, n in enumerate(R_NAMES)}
KIDS = [[k for k in range(J) if R_PAR[k] == j] for j in range(J)]

# Stature ratio from the same two landmarks on both -- head joint to lowest ankle, as the
# rest of this project measures it, never the toe markers.
src_h = float(np.median(head[:, src_index["Head"], 2]
                        - np.minimum(head[:, src_index["LeftFoot"], 2],
                                     head[:, src_index["RightFoot"], 2])))
tgt_h = float(R_HEAD[R_NAMES.index("DEF-head"), 2]
              - min(R_HEAD[R_NAMES.index("DEF-foot.L"), 2],
                    R_HEAD[R_NAMES.index("DEF-foot.R"), 2]))
ratio = tgt_h / src_h
root_src = PAIR[int(np.flatnonzero(R_PAR < 0)[0])]
root_offset = (head[:, root_src] - head[0, root_src]) * ratio

# The rotation model is `retarget_take.py`'s, which is what the Thanos delivery used and
# what a rest-mismatched pair needs: each bone carries the source's *change from its own
# rest*, applied to this rig's rest. `mocap52.transfer`'s aim-and-twist model is built for a
# column-rest Mixamo BVH and cannot express this file: the source's hips *bone* points at a
# thigh (Blender builds it from the first child) while `DEF-hips` points at the spine, so an
# aim there rolls the whole pelvis -- measured 38 deg of pelvis twist and 0.11 m of hip
# displacement against 2 deg here.
local_off = np.zeros((J, 3))
for j in range(J):
    p = R_PAR[j]
    if p >= 0:
        local_off[j] = R_ROT[p].T @ (R_HEAD[j] - R_HEAD[p])

F = rot.shape[0]
W = np.zeros((F, J, 3, 3))
H = np.zeros((F, J, 3))
for t in range(F):
    for j in ORDER:
        s = PAIR[j]
        W[t, j] = (rot[t, s] @ rest[s].T) @ R_ROT[j]
    for j in ORDER:
        p = R_PAR[j]
        H[t, j] = R_HEAD[j] + root_offset[t] if p < 0 else H[t, p] + W[t, p] @ local_off[j]
tail = np.zeros_like(H)
for j in range(J):
    if KIDS[j]:
        tail[:, j] = H[:, KIDS[j][0]]
    else:
        tail[:, j] = H[:, j] + 0.02 * (W[:, j] @ np.array([0.0, 1.0, 0.0]))

# Scored against the source's *anatomically matched* tips -- the joint -> the child the rig
# pairs it with -- because the source's own bone tips follow Blender's first-child choice.
errs = []
for t in range(0, F, 5):
    for j in range(J):
        s = PAIR[j]
        sd = (head[t, PAIR[KIDS[j][0]]] - head[t, s]) if KIDS[j] else (rot[t, s] @ np.array([0.0, 1.0, 0.0]))
        sd = sd / max(np.linalg.norm(sd), 1e-9)
        errs.append(math.degrees(math.acos(float(np.clip((W[t, j] @ np.array([0.0, 1.0, 0.0])) @ sd,
                                                          -1.0, 1.0)))))
pelvis, chest = [], []
for t in range(F):
    a = H[t, R_NAMES.index("DEF-thigh.L")] - H[t, R_NAMES.index("DEF-thigh.R")]
    b = head[t, src_index["LeftUpLeg"]] - head[t, src_index["RightUpLeg"]]
    a[2] = b[2] = 0.0
    pelvis.append(math.degrees(math.acos(float(np.clip(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)),
                                                   -1.0, 1.0)))))
    a = H[t, R_NAMES.index("DEF-upper_arm.L")] - H[t, R_NAMES.index("DEF-upper_arm.R")]
    b = head[t, src_index["LeftArm"]] - head[t, src_index["RightArm"]]
    a[2] = b[2] = 0.0
    chest.append(math.degrees(math.acos(float(np.clip(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)),
                                                    -1.0, 1.0)))))
m = dict(direction_mean_all_deg=round(float(np.mean(errs)), 2),
         direction_max_deg=round(float(np.max(errs)), 2),
         pelvis_axis_deg=[round(float(np.mean(pelvis)), 2), round(float(np.max(pelvis)), 2)],
         chest_axis_deg=[round(float(np.mean(chest)), 2), round(float(np.max(chest)), 2)])
result = dict(rot=W, head=H, tail=tail, frames=F, fps=30.0, ratio=ratio, metrics=m,
              pairs=PAIR)
print("TRANSFER bones=%d frames=%d ratio=%.4f  anatomical direction %.2f deg mean / %.2f max  "
      "pelvis %.2f/%.2f  chest %.2f/%.2f"
      % (J, F, ratio, m["direction_mean_all_deg"], m["direction_max_deg"],
         m["pelvis_axis_deg"][0], m["pelvis_axis_deg"][1],
         m["chest_axis_deg"][0], m["chest_axis_deg"][1]), flush=True)
if m["direction_mean_all_deg"] > 10.0 or m["pelvis_axis_deg"][0] > 8.0:
    raise SystemExit("transfer is not credible (see TRANSFER above); nothing written")
result["bvh"] = NAME
action = B.apply_pose(arm, rig, result)
scene.frame_start, scene.frame_end = 1, result["frames"]

# finger motion, from the world rotations the transfer produced
fingers = [j for j, n in enumerate(rig["names"]) if n.startswith(("DEF-f_", "DEF-thumb"))]
prnts = list(rig["parents"])
rot_out = result["rot"]


def q_angle(a, b):
    d = np.trace(np.swapaxes(a, -1, -2) @ b)
    return float(np.degrees(np.arccos(np.clip((d - 1.0) / 2.0, -1.0, 1.0))))


finger_rows, steps = {}, {}
for j in fingers:
    p = prnts[j]
    spans = [q_angle(rot_out[0, p].T @ rot_out[0, j], rot_out[t, p].T @ rot_out[t, j])
             for t in range(result["frames"])]
    finger_rows[rig["names"][j]] = round(max(spans), 2)
    steps[rig["names"][j]] = round(max(q_angle(rot_out[t - 1, p].T @ rot_out[t - 1, j],
                                              rot_out[t, p].T @ rot_out[t, j])
                                       for t in range(1, result["frames"])), 2)
print("FINGERS %d bones, local span %.1f..%.1f deg, worst step %.2f deg/frame"
      % (len(fingers), min(finger_rows.values()), max(finger_rows.values()),
         max(steps.values())), flush=True)

root = int(np.flatnonzero(np.asarray(prnts) < 0)[0])
hips = result["head"][:, root]

report = dict(
    bvh=BVH, bvh_sha256=hashlib.sha256(open(BVH, "rb").read()).hexdigest(),
    bones=len(rig["names"]), frames=result["frames"], fps=30.0,
    seconds=round(result["frames"] / 30.0, 3), action=action.name,
    stature_ratio=round(result["ratio"], 5),
    yaw_into_character_deg=round(math.degrees(yaw), 1),
    metrics=m, hips_z=[round(float(hips[:, 2].min()), 4), round(float(hips[:, 2].max()), 4)],
    hips_xz_span_m=[round(float(np.ptp(hips[:, 0])), 3), round(float(np.ptp(hips[:, 1])), 3)],
    fingers=dict(count=len(fingers), local_span_deg=finger_rows,
                 worst_step_deg=steps),
)

# --- 4. review video, in Blender's own frame ------------------------------------------
lo_hi = None
scene = bpy.context.scene
step = max(1, result["frames"] // 16)
los, his = [], []
for f in range(1, result["frames"] + 1, step):
    scene.frame_set(f)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = mesh.evaluated_get(dg)
    mw_mesh = mesh.matrix_world
    pts = np.array([[*(mw_mesh @ ev.data.vertices[i].co)]
                    for i in range(0, len(ev.data.vertices), 7)])
    los.append(pts.min(0))
    his.append(pts.max(0))
lo = Vector(np.percentile(np.array(los), 10, axis=0))
hi = Vector(np.percentile(np.array(his), 90, axis=0))
lo_hi = [list(lo), list(hi)]
centre, size = (lo + hi) * 0.5, hi - lo
span = max(size.x, size.y, size.z, 0.5)
report["framing"] = lo_hi
report["span_m"] = round(span, 3)


def setup_camera():
    cam_data = bpy.data.cameras.new("ReviewCam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = span * 1.30
    cam = bpy.data.objects.new("ReviewCam", cam_data)
    scene.collection.objects.link(cam)
    direction = Vector((-0.45, 1.0, 0.18)).normalized()
    cam.location = centre + direction * (span * 4.0)
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    bpy.ops.mesh.primitive_plane_add(size=max(6.0, span * 6.0),
                                     location=(0.0, 0.0, lo.z - 0.005))
    floor = bpy.context.active_object
    floor.name = "floor"
    floor.data.materials.append(B.material("floor_mat", B.COL["ground"]))
    scene.render.engine = "BLENDER_WORKBENCH"
    sh = scene.display.shading
    sh.light, sh.studio_light = "STUDIO", "rim.sl"
    sh.color_type = "MATERIAL"
    sh.show_shadows = sh.show_cavity = True
    sh.cavity_type = "WORLD"
    sh.background_type = "VIEWPORT"
    sh.background_color = (0.055, 0.06, 0.075)
    scene.display.render_aa = "8"
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x, scene.render.resolution_y = args.width, args.height
    scene.render.resolution_percentage = 100
    r = scene.render
    r.use_stamp = True
    r.use_stamp_note = True
    r.stamp_note_text = NAME
    r.use_stamp_frame = True
    r.use_stamp_date = r.use_stamp_time = r.use_stamp_render_time = False
    r.use_stamp_scene = r.use_stamp_camera = r.use_stamp_filename = False
    r.use_stamp_lens = r.use_stamp_marker = r.use_stamp_memory = False
    r.use_stamp_hostname = False
    r.stamp_font_size = 20
    r.stamp_foreground = (1.0, 1.0, 1.0, 1.0)
    r.stamp_background = (0.0, 0.0, 0.0, 0.6)
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"


if args.stills:
    setup_camera()
    out_dir = os.path.join(OUT, "stills")
    os.makedirs(out_dir, exist_ok=True)
    for f in (1, 180, 360, 540, 720, 900, 1083):
        scene.frame_set(min(f, result["frames"]))
        scene.render.filepath = os.path.join(out_dir, "still_%04d.png" % f)
        bpy.ops.render.render(write_still=True)
    print("STILLS %s" % out_dir, flush=True)
    with open(os.path.join(OUT, "report.json"), "w") as fh:
        json.dump(report, fh, indent=1, default=float)
    raise SystemExit(0)

if not args.no_render:
    setup_camera()
    r = scene.render
    frame_dir = os.path.join(OUT, "frames")
    os.makedirs(frame_dir, exist_ok=True)
    r.filepath = os.path.join(frame_dir, "f_")
    scene.frame_set(1)
    bpy.ops.render.render(animation=True)
    video = os.path.join(OUT, NAME + ".mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "30",
                    "-i", os.path.join(frame_dir, "f_%04d.png"),
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart", video], check=True)
    shutil.rmtree(frame_dir, ignore_errors=True)
    report["video"] = video
    report["video_bytes"] = os.path.getsize(video)

# --- 5. the engine asset: export as it stands, then check the axes --------------------
# There is deliberately no placement here. The take is already yawed into the character's
# frame (toes +Y in Blender), and the z-up -> y-up export turns that into head +y, toes /
# facing -Z, which is exactly what the working reference `block_52j_69h.glb` measures at rest
# (DEF-hips y +0.903, DEF-head +1.555, toe-foot facing -Z, root node with no rotation).
#
# `--flip-z` copied from `bvh_bake_action.py` is what put the 26 Nov build on its head:
# `Rotation(X, pi) @ Rotation(Z, pi)` is a half turn about Blender's FORWARD axis (y), so in
# glTF it negates x and y and leaves z -- a somersault, with the root node still identity, so
# nothing upstream could see it. `bvh_bake_action.py` says the same thing in its own comment
# ("the up axis (z) is flipped as well"); the reference GLB was exported without it. The
# measurement that settles it is tools/glb_skeleton_check.py, gated below.
scene = bpy.context.scene
scene.frame_set(1)
bpy.context.view_layer.update()
bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
mesh.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
for other in [a for a in bpy.data.actions if a is not action]:
    other.use_fake_user = False
    bpy.data.actions.remove(other)
glb = os.path.join(OUT, NAME + ".glb")
bpy.ops.export_scene.gltf(
    filepath=glb, export_format="GLB", use_selection=True, export_apply=False,
    export_yup=True, export_animations=True, export_animation_mode="ACTIONS",
    export_nla_strips=False, export_frame_range=False,
    export_anim_single_armature=True, export_skins=True, export_def_bones=False,
    export_optimize_animation_size=False,
    export_optimize_animation_keep_anim_armature=True,
    export_force_sampling=True, export_morph=False)
report["glb"] = glb
report["glb_bytes"] = os.path.getsize(glb)
report["engine_placement"] = "identity (no half turn; see stage 5)"

# the export's own axes, on the file that goes to the engine
orient = {}
check = subprocess.run([sys.executable, os.path.join(HERE, "glb_skeleton_check.py"),
                        "--glb", glb, "--expect-upright"], capture_output=True, text=True)
print(check.stdout.strip(), flush=True)
if check.returncode != 0:
    print(check.stderr.strip(), flush=True)
    raise SystemExit("export is not upright in glTF (see above); refusing to ship this GLB")
for line in check.stdout.splitlines():
    if line.startswith("JOINT") or line.startswith("FACING"):
        orient[line.split()[1]] = line.split("world ", 1)[-1] if line.startswith("JOINT") \
            else line.split("  ")[-1].strip()
report["gltf_orientation"] = orient
report["elapsed_s"] = round(time.time() - t0, 1)

with open(os.path.join(OUT, "report.json"), "w") as fh:
    json.dump(report, fh, indent=1, default=float)
print("WROTE %s in %.1f min" % (os.path.join(OUT, "report.json"), (time.time() - t0) / 60.0),
      flush=True)
