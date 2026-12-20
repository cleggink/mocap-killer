# O3DE animation import standards

Owner: Rigging. Scope: taking a graded take onto a character and proving it plays in **O3DE 26.05**
(EMotionFX + glTF, project `/home/zero/O3DE/Projects/Test`). Each rule below exists because something
failed; the failure is named with it so the rule can be argued with, not just obeyed. The measured
record behind these — numbers, artefacts, session logs — is in `docs/RIGGING_PLAN.md`.

## 1. The chain

```
take (BVH/GLB)  →  Blender bake or retarget  →  GLB  →  Asset Processor  →  .actor + .motion
                →  motion set + anim graph  →  entity under the level's root  →  save
                →  verify the prefab on disk  →  play-mode capture
```

Every arrow is a separate agent call or process. Nothing is created and saved in one call (§4), and
nothing is called verified until it is *seen* (§5).

## 2. Export contract: Blender → GLB

| Requirement | Value | Why — the failure that set it |
| --- | --- | --- |
| **Identity root node** | apply the armature's object rotation *and* scale before export | The catalogue Quaternius asset keeps a −90° X node on `CharacterArmature`; keeping it built the O3DE actor **lying on its back** (`media/o3de_quaternius/play/s03.png`). The working Fused52 file reads `ROOT node … rotation None`. |
| **Unit object scale** | apply a 100× armature scale (catalogue convention) before rigging | Untouched, every pose matrix pulled into armature space through `matrix_world.inverted()` carries a 0.01 bone scale: the skin collapsed into spikes and the meshes measured **338 m** tall. |
| **No placement after export** | no `--flip-z`, no half turn, `engine_placement = identity` | `Rotation(X, π) @ Rotation(Z, π)` is a half turn about Blender's **forward** axis, not the vertical: the 26 Nov build shipped upside down with the root node still identity, so nothing upstream could see it. |
| **Upright, gated** | `python3 tools/glb_skeleton_check.py --glb <glb> --expect-upright` | Reads the file's own node tree and accessor bounds, composes world transforms, exits 1 when the spine is below the floor. For non-`DEF-*` rigs pass the joint names: `--joints Body,Head,Foot.L`. |
| **One clip per file** | keep only the action being delivered, remove the rest | The catalogue character carried **18** stock clips; the delivered GLB must report one animation of the expected length. |
| **UV streams present** | every mesh needs `UVMap` and `UV1` | The catalogue meshes have none and O3DE logged `[Warning] (Mesh) - Mesh does not have all the required input streams. Missing 'UV0'` twelve times, then drew the actor as a **bare selection outline** with no surface. Zeroed layers are enough for flat-colour materials. |
| **Frame rate and range** | 30 fps, frames `1..N`, `scene.frame_start/end` set | A 1,083-frame take is **36.100 s**; the GLB's own `max` input time is the check, not the Blender scene. |
| **One armature** | `export_anim_single_armature=True` | Multi-armature exports bind the motion to whichever skeleton the builder picks first. |

The exporter settings that produced every accepted build:

```python
bpy.ops.export_scene.gltf(
    filepath=glb, export_format="GLB", use_selection=True, export_apply=False,
    export_yup=True, export_animations=True, export_animation_mode="ACTIONS",
    export_nla_strips=False, export_frame_range=False,
    export_anim_single_armature=True, export_skins=True, export_def_bones=False,
    export_optimize_animation_size=False,
    export_optimize_animation_keep_anim_armature=True,
    export_force_sampling=True, export_morph=False)
```

`export_force_sampling=True` and `export_optimize_animation_size=False` are not cosmetic: the motion
must be dense enough that a joint step measured on the GLB is the step the take has.

**Reusing a baker on a scaled rig.** `build_mocap52.apply_pose` assumes the armature object's world
matrix is the identity, as the `DEF` rig's is. On a catalogue rig with a 100× scale it keyed a pose
100× the rest (`POSED Body world (0.214 −15.489 72.210)` against a wanted `(0.001 −0.155 0.720)`).
Key world-space poses through `matrix_world.inverted()` and require the **rest pose to round-trip**
before writing frames — measured 0.0005 mm on the accepted build.

## 3. Assets in the project

- One directory per character: `Assets/Characters/<Name>/` holding the GLB, `<name>.animgraph`,
  `<name>.motionset`. Products land under `Cache/linux/assets/characters/<name>/` as `.actor`,
  `.motion`, `.azmodel`, `.azmaterial`, `.skinmeta`.
- **Paths are lowercase and prefixed.** `AssetCatalogRequestBus → GetAssetIdByPath` resolves
  **products**, not sources: `assets/characters/mocap52quaternius/quaternius_fused52.actor`. The
  source is `Assets/Characters/Mocap52Quaternius/quaternius_fused52.glb`.
- **The motion id must be the same string in three places**: the anim graph's motion node
  `motionIds` value, the motion set's key, and the motion set entry's `id`. A graph asking for an id
  the motion set does not define resolves nothing, and the actor **holds bind pose while every
  `SetComponentProperty` reports success** (`docs/QA_REPORT.md` §44.2). Copy an existing graph and
  motion set rather than writing them by hand, then replace the id in both.
- **`loop="false"` for a one-shot clip.** A take that does not return to its start must not be looped:
  measure the wrap (f1 → last frame) against the clip's own worst frame-to-frame joint displacement
  and set the node from that number, not from taste. The Fused52 graph had `loop="true"` over a clip
  whose wrap is **1,012.7 mm** against a 234.7 mm motion scale.
- **`inPlace=true` only strips root-node motion.** Bone-driven travel (a `Body`/`Hips` translation)
  is still played; say so when handing over a clip that walks a couple of metres.
- **`retarget=false`** when the motion was baked for the actor's own skeleton. Turn it on only for a
  motion authored on a different skeleton, and then verify by capture — the setting is a hint, not a
  fix for a mismatched rig.
- After any GLB recompile, **restart the editor**: a long-lived session keeps the old actor and the
  new clip plays on a stale skeleton.

## 4. Entities in the level

1. **Parent by name, never by an invalid id.** `CreateNewEntityAtPosition(pos, entity.EntityId())`
   creates an orphan; a level saved from that session came back with
   `[Error] (Prefab) - 'Levels/Basic/Basic.prefab' lacks 'Parent Entity' value in
   TransformComponent of Entity (…, 'Basic')`. Look the parent up
   (`general.find_editor_entity("Basic")`) and refuse if it is not valid.
2. **Create and save in separate calls.** The save, not the creation, is what wrote the bad prefab.
   Creation scripts end with `-- NOT saved`.
3. **Wait for the level to instantiate.** On a freshly opened level the parent entity can be
   invalid for tens of seconds; poll `find_editor_entity("Basic")` for up to ~2 minutes before
   creating. On a level that has been open for hours an entity can report success and draw nothing —
   prefer a fresh editor.
4. **One entity per character.** Creation scripts delete a stale one of the same name first.
5. **Uniform scale only.** A catalogue character 3.76 m tall is scaled on the entity (0.48) to stand
   on the same floor as a 1.80 m one; never stretch bones to change size.
6. **Verify the file, not the editor.** After saving:

   ```bash
   python3 tools/o3de_prefab_parents.py /home/zero/O3DE/Projects/Test/Levels/Basic/Basic.prefab
   ```

   It must print `PARENTS ok`, every entity named, and each character parented to the level's root.
   Then prove the clean load: a **fresh editor** on the same prefab with **0**
   `lacks 'Parent Entity'` lines in `user/log/Editor.log`.

## 5. What counts as proof

| Claim | Proof |
| --- | --- |
| the GLB is the clip | animation count = 1 and duration = frames / 30 (1,083 → 36.100 s), read from the GLB's own accessors |
| the GLB is upright | `tools/glb_skeleton_check.py --expect-upright`, joint heights in metres |
| the actor is bound | the surfaces draw with their materials, and the entity outline is the character's silhouette |
| it is **playing** | ≥ 2 captures during simulation, **separated by seconds**, that differ measurably — report the mean \|diff\| and the changed-pixel count, not "the actor moved" |
| the level survives a restart | saved prefab parsed on disk, then a fresh editor load with no parent error |

What is **not** proof: `SetComponentProperty` returning success, an Asset Processor exit code, a
compiled `.actor` file, or a successful upload. All four have passed while the actor stood in bind
pose or drew nothing.

Capture protocol (measured constraints):

- `FrameCaptureRequestBus` honours **one request per frame** — one capture per agent call, ≥ 3 s apart,
  or two requests land in the same frame.
- `enter_simulation_mode()` resets the viewport to `(0, −10, 4)`, so **park the camera after** entering,
  not before.
- yaw 0 looks along **+Y**, so park the camera on −Y to photograph a character at the origin.
- capture as `.ppm` (`CaptureScreenshot` writes PPM), then convert; delete the PPMs afterwards (15 MB
  each).

## 6. Traps, by symptom

| Symptom | Cause | Fix |
| --- | --- | --- |
| actor is a bare orange outline, grid visible through it | mesh has no `UV0`/`UV1`; material cannot bind | add UV layers in Blender, re-export, recompile |
| actor lies on its back, face up | root node keeps the catalogue's −90° X rotation | apply armature rotation before export; check `ROOT node … rotation None` |
| mesh exploded, spikes metres above the head | armature object scale not applied before posing | apply scale, re-bake |
| actor in bind pose, properties "set" | motion id ≠ motion set key (or no matching `.motion` product) | make the three strings identical; restart the editor |
| `lacks 'Parent Entity'` on load | entity created with `entity.EntityId()` and saved in the same call | parent by name, save separately, check the prefab |
| new entity created but not drawn | level open for hours / not instantiated | fresh editor, poll for the parent, create again |
| agent replies `Can not ExecuteByString() since the embeded Python VM is not ready` | editor still starting; port 4600 listens long before Python is up | poll `print('R')` until it answers; readiness is the reply, not the port |
| editor dies with a `PyRun_StringFlags` assert | reading component properties back through the Python binding | do not read them back — verify by rendering |
| a shell command kills its own shell | `pkill -f '…Editor…'` matched the command line | kill by recorded PID, never by pattern |

## 7. Scope boundaries

- **Placement and floor contact are not fixed here.** They are graded at the mocap stage on the
  delivered mesh, lowest vertex per frame against Y=0, 30 mm band (`AGENTS.md` process rule 7 and
  acceptance criterion 6; `docs/QA_REPORT.md` §50). A placement defect found in the engine returns to
  the take that produced it. The rig neither re-bakes nor re-places to hide one.
- **A graph setting is fixed in the graph.** A one-shot clip that does not close is fixed with
  `loop="false"`, not by trimming or blending the take.
- **The take's numbers are not re-graded here.** The rig reports what it worked around (a rig with no
  shin joint, a character whose proportions differ) and leaves the acceptance rows to Quality.

## 8. Checklist before handoff

```bash
# 1. the file
python3 tools/glb_skeleton_check.py --glb out/mocap52/<build>/<name>.glb        # upright, facing
python3 - <<'PY'                                                                 # one clip, right length
import json, struct
b = open("out/mocap52/<build>/<name>.glb", "rb").read(); off = 12; J = None
while off < len(b):
    n, t = struct.unpack_from("<II", b, off)
    if t == 0x4E4F534A: J = json.loads(b[off+8:off+8+n].decode())
    off += 8 + n + (-n % 4)
print(len(J.get("animations", [])), [a.get("name") for a in J.get("animations", [])],
      len(J["meshes"]))
PY

# 2. the project
cp out/mocap52/<build>/<name>.glb /home/zero/O3DE/Projects/Test/Assets/Characters/<Name>/
/opt/O3DE/26.05/bin/Linux/profile/Default/AssetProcessorBatch \
   --project-path /home/zero/O3DE/Projects/Test

# 3. the editor (fresh, because the actor changed)
setsid nohup /opt/O3DE/26.05/bin/Linux/profile/Default/Editor \
   --project-path /home/zero/O3DE/Projects/Test > /tmp/o3de_editor.log 2>&1 < /dev/null &
# wait for the Python VM: python3 tools/o3de_agent.py "print('R')" must print R

# 4. the entity, then the save, then the file check — three separate calls
python3 tools/o3de_agent.py "$(cat tools/o3de_import_quaternius52.py)"
python3 tools/o3de_agent.py "$(cat tools/o3de_save_quaternius52.py)"
python3 tools/o3de_prefab_parents.py /home/zero/O3DE/Projects/Test/Levels/Basic/Basic.prefab

# 5. play evidence: simstart, park the camera, one capture per call ≥ 3 s apart
```

Take `llm-driving on "O3DE"` before driving the editor and `llm-driving off <key>` when you are out of
it — play mode owns the pointer, and a mail delivery that arrives meanwhile types into the game
(`AGENTS.md` §1a).
