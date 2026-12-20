"""Author an O3DE review level prefab: lit, coloured actors playing one clip each.

The prefab format is taken from shipped content that is known to animate
(`/opt/O3DE/26.05/Gems/NvCloth/Assets/prefabs/Cloth/Chicken_Actor.prefab`):
`EditorActorComponent` holds `ActorAsset` / `MaterialPerActor`,
`EditorSimpleMotionComponent` holds `Configuration.MotionAsset`. Entities are
authored directly with no mesh component, so nothing can hide the actor.

The lighting rig (`Global Sky` IBL, `Sun` directional light, `ExposureControl`)
is copied out of the project's existing level, so the review capture is lit and
coloured instead of black and white.
"""

import json
import os
import random
import sys

random.seed(1979)
PROJECT = "/home/zero/O3DE/Projects/Test"
ESB = PROJECT + "/Levels/ESB_Level/ESB_Level.prefab"
TRANSFORM = "{27F1E1A1-8D9D-4C3B-BD3A-AFB9762449C0} TransformComponent"
CAMERA = "{CA11DA46-29FF-4083-B5F6-E02C3A8C3A3D} EditorCameraComponent"
LIGHT_ENTITIES = ("Global Sky", "Sun", "ExposureControl")


def cid():
    return random.getrandbits(62)


def asset(a):
    return {"assetId": {"guid": a["guid"], "subId": a["subId"]}, "assetHint": a["hint"]}


def reid(entity):
    """Deep-copy an entity template, giving it fresh entity/component ids."""
    entity = json.loads(json.dumps(entity))
    eid = "Entity_[%d]" % cid()
    entity["Id"] = eid
    for comp in entity.get("Components", {}).values():
        comp["Id"] = cid()
        if "Parent Entity" in comp:
            comp["Parent Entity"] = "ContainerEntity"
    return eid, entity


def build(level_name, clips, actor, material=None, cols=4, spacing=2.4,
          fov=55.0, cam_dist=9.5, with_ground=False, retarget=False, cam_front=False):
    template = json.load(open(ESB))
    container = json.loads(json.dumps(template["ContainerEntity"]))
    by_name = {e["Name"]: e for e in template["Entities"].values()}

    entities, order = {}, []

    for name in LIGHT_ENTITIES + (("Ground",) if with_ground else ()):
        eid, ent = reid(by_name[name])
        entities[eid] = ent
        order.append(eid)

    rows = (len(clips) + cols - 1) // cols
    cx = (cols - 1) * spacing / 2.0
    cy = (rows - 1) * spacing / 2.0

    # camera at chest height; actors face +Y, so the default -Y shot is their back
    cam_y = cy + cam_dist if cam_front else cy - cam_dist
    cam_yaw = 180.0 if cam_front else 0.0
    eid = "Entity_[%d]" % cid()
    entities[eid] = {"Id": eid, "Name": "Review Camera", "Components": {
        "Component_[%d]" % cid(): {
            "$type": TRANSFORM, "Id": cid(), "Parent Entity": "ContainerEntity",
            "Transform Data": {"Translate": [cx, cam_y, 1.15],
                               "Rotate": [0.0, 0.0, cam_yaw]},
        },
        "Component_[%d]" % cid(): {
            "$type": CAMERA, "Id": cid(),
            "Controller": {"Configuration": {"Field of View": fov}},
        },
    }}
    order.append(eid)

    for i, clip in enumerate(clips):
        col, row = i % cols, i // cols
        eid = "Entity_[%d]" % cid()
        comps = {
            "Component_[%d]" % cid(): {
                "$type": TRANSFORM, "Id": cid(), "Parent Entity": "ContainerEntity",
                "Transform Data": {"Translate": [col * spacing, (rows - 1 - row) * spacing, 0.0],
                                   "Rotate": [0.0, 0.0, clip.get("yaw", 0.0)]},
            },
            "Component_[%d]" % cid(): {
                "$type": "EditorActorComponent", "Id": cid(),
                "ActorAsset": asset(clip.get("actor") or actor),
            },
            "Component_[%d]" % cid(): {
                "$type": "EditorSimpleMotionComponent", "Id": cid(),
                "Configuration": {"MotionAsset": asset(clip), "Loop": True,
                                  "PlaySpeed": clip.get("play_speed", 1.0),
                                  "Retarget": bool(retarget)},
            },
        }
        if material:
            actor_comp = [c for c in comps.values() if c["$type"] == "EditorActorComponent"][0]
            actor_comp["MaterialPerActor"] = asset(material)
            actor_comp["MaterialPerLOD"] = [{"AssetPath": material["hint"]}]
        entities[eid] = {"Id": eid, "Name": clip["name"], "Components": comps}
        order.append(eid)

    container["Components"]["EditorEntitySortComponent"]["Child Entity Order"] = order
    path = "%s/Levels/%s/%s.prefab" % (PROJECT, level_name, level_name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        json.dump({"ContainerEntity": container, "Entities": entities}, fh, indent=1)
    print("WROTE", path, len(clips), "actors, cols", cols)


if __name__ == "__main__":
    spec = json.load(open(sys.argv[1]))
    build(spec["level"], spec["clips"], spec["actor"], spec.get("material"),
          spec.get("cols", 4), fov=spec.get("fov", 55.0),
          cam_dist=spec.get("cam_dist", 9.5), with_ground=spec.get("ground", False),
          retarget=spec.get("retarget", False), cam_front=spec.get("cam_front", False))
