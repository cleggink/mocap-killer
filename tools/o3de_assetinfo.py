"""Write an O3DE FBX settings (.assetinfo) file for the animated Thanos FBX.

O3DE only produces .actor / .motion products when the FBX has explicit settings
groups. This mirrors what the editor's FBX Settings dialog writes:
MeshGroup + ActorGroup + MotionGroup.

Usage: python3 tools/o3de_assetinfo.py <fbx-path> [root-bone]
"""
from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path


def guid(name: str) -> str:
    return "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, "thanos-dropkick:" + name)).upper() + "}"


def main() -> int:
    fbx = Path(sys.argv[1])
    root_bone = sys.argv[2] if len(sys.argv) > 2 else "ThanosRig.Hips"
    stem = fbx.stem

    actor_rules = "\n".join([
        f'AdjustActor -actorID $(ACTORID) -name "{stem}"',
        'ActorSetCollisionMeshes -actorID $(ACTORID) -lod 0 -nodeList ""',
        'AdjustActor -actorID $(ACTORID) -nodesExcludedFromBounds "" -nodeAction "select"',
        'AdjustActor -actorID $(ACTORID) -nodeAction "replace" -attachmentNodes ""',
        f'AdjustActor -actorID $(ACTORID) -motionExtractionNodeName "{root_bone}"',
        'AdjustActor -actorID $(ACTORID) -mirrorSetup ""',
    ]) + "\n"

    data = {
        "values": [
            {
                "$type": "MeshGroup",
                "id": guid(stem + ":mesh"),
                "name": stem,
                "rules": {"rules": [{"$type": "SkinRule"}, {"$type": "MaterialRule"}]},
            },
            {
                "$type": "ActorGroup",
                "id": guid(stem + ":actor"),
                "name": stem,
                "rules": {"rules": [{"$type": "MetaDataRule", "metaData": actor_rules}]},
            },
            {
                "$type": "MotionGroup",
                "id": guid(stem + ":motion"),
                "name": stem,
                "selectedRootBone": root_bone,
                "rules": {"rules": [{"$type": "MotionSamplingRule"}]},
            },
        ]
    }
    out = fbx.with_suffix(".fbx.assetinfo")
    out.write_text(json.dumps(data, indent=4), encoding="utf-8")
    print("wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
