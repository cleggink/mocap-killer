# mocap-killer — handoff

QA workspace for the RGB MoCap Linux port. The motion work is handed to
Engineering; this page is the shortest path to it.

## The clip

| | |
|---|---|
| File | [`media/dropkick_source.webm`](media/dropkick_source.webm) |
| Format | vp9 1280x720, 50 fps, 271 frames, 5.441 s, with opus audio |
| SHA-256 | `28896bc32222bc0c8f7ce8aed8df70d266b5669e3d43ae2cdb51ac843d93189c` |

It is the only file in `media/`. Everything QA generated from it — pose capture,
rig, retarget, previews, engine captures — was withdrawn and deleted, so none of
QA's own motion work remains; the only reconstruction here is Engineering's, under
`out/mocap_delivery/`.

**Attribution.** *Dropkick - pro wrestling move.webm* by **ROEwrestling**, via
[Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Dropkick_-_pro_wrestling_move.webm),
licensed [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Any published
derivative must carry that credit, the licence link, and a note that it is a
reconstruction of the original footage.

## Start here

[`docs/ENGINEERING_HANDOFF.md`](docs/ENGINEERING_HANDOFF.md) → section
**"Source clip for the mocap pass — attribution, format, acceptance gate"**.
That section is the contract: what is being processed, the cadence question
(271 @ 50 fps native vs 163 @ 30 fps after resampling), and **G1–G10**, the ten
checks a returned animation must pass.

The rest of that document is the defect log (D-01 … D-12a). It is history, not
instructions; the handoff section at the end supersedes it.

## Running the gate

```bash
python3 tools/acceptance_gate.py --export <dir>
python3 tools/acceptance_gate.py --export <dir> \
    --blend <build>.blend --o3de-frames <stills> --repeat <second-run> \
    --pose <pose.json> --json out/gate_report.json
```

G1–G10 each print PASS, FAIL or BLOCKED with its measured numbers. Exit 0
means everything passed, 1 means something failed, 2 means something could not
be evaluated — a blocked gate is not a working gate. G10 needs `--pose` (a
MediaPipe sidecar from `tools/pose_extract.py`); without it that row is BLOCKED.

## Layout

| Path | Contents |
|---|---|
| `media/` | the source clip only |
| `tools/` | QA harness: pose extraction, rig/retarget, stretch check, O3DE client, `acceptance_gate.py` |
| `out/` | working area; `out/mocap_delivery/` holds Engineering's ExMR and FlowHMR export of this clip (BVH + FBX + `manifest.json`) |
| `docs/QA_REPORT.md` | verdicts, test matrix, defect log |
| `docs/ENGINEERING_HANDOFF.md` | defects for Engineering, and the handoff section above |
| `_rgbmocap/` | upstream source drop — Engineering's, do not restructure |
| `AGENTS.md` | the shared working contract for this folder |
