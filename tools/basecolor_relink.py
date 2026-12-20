"""Keep every material's Base Color on its glTF albedo (defect S6, tools/ side).

thanos.gltf declares ``pbrMetallicRoughness.baseColorTexture`` for all 17 of its
materials, and all 17 arrive in Blender with the image present. Boots and Pants
differ in what feeds Base Color: the glTF importer puts a ``Mix Vertex Color``
node (MULTIPLY, albedo x the mesh's ``Color`` attribute) between the image and
the socket, and the FBX exporter does not traverse that Mix. Those two slots
therefore exported no albedo, the O3DE azmaterial names only the normal map, and
the actor renders grey below the waist (docs/QA_REPORT.md, S6).

Linking by hand inside ``out/thanos_dropkick.blend`` does not survive the scripts
that rewrite that file, so the direct image -> Base Color link is rebuilt from the
glTF declaration at write time, in both places that produce the asset:

* ``tools/build_animation.py`` -- the QA build (``--factory-startup`` glTF import).
* ``tools/retarget_take.py``   -- the delivery export (ThanosRig52 blend -> FBX).

The multiply is a no-op on this asset: measured on every corner, the ``Color``
attribute is exactly 1.0 on Boot_L_baked and Boot_R_baked (47,550 corners each)
and on Pants_baked (1,494), so the direct link is colour-identical to the Mix it
replaces. ``relink()`` refuses to continue unless all 17 slots end up linked, so a
third slot cannot go white unnoticed.
"""
from __future__ import annotations

import json
import os

import bpy

GLTF = "/home/zero/O3DE/Projects/Test/Assets/Characters/Thanos/thanos.gltf"


def _gltf_basecolor(path: str = GLTF) -> dict[str, str]:
    """material name -> albedo image filename, read from the glTF declaration."""
    with open(path, encoding="utf-8") as handle:
        gltf = json.load(handle)
    images = gltf.get("images", [])
    textures = gltf.get("textures", [])
    mapping: dict[str, str] = {}
    for material in gltf.get("materials", []):
        index = (material.get("pbrMetallicRoughness", {}).get("baseColorTexture") or {}).get("index")
        if index is None or not material.get("name"):
            continue
        source = textures[index].get("source")
        if source is None:
            continue
        uri = os.path.basename(images[source].get("uri") or "")
        if uri:
            mapping[material["name"]] = uri
    return mapping


GLTF_BASECOLOR = _gltf_basecolor()


def _stem(value: str) -> str:
    return os.path.splitext(os.path.basename(value or ""))[0].lower()


def basecolor_src(material) -> str | None:
    """Image name feeding Principled Base Color, or None when it is not an image."""
    if not material.use_nodes or material.node_tree is None:
        return None
    principled = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if principled is None:
        return None
    socket = principled.inputs.get("Base Color")
    if socket is None or not socket.is_linked:
        return None
    image = getattr(socket.links[0].from_node, "image", None)
    return image.name if image is not None else None


def gltf_slot(material_name: str) -> str | None:
    """The glTF material this Blender material belongs to ('.001' copies included)."""
    if material_name in GLTF_BASECOLOR:
        return material_name
    return next((name for name in GLTF_BASECOLOR if material_name.startswith(name)), None)


def _albedo_node(material, wanted: str):
    """The image node holding this slot's glTF albedo, a BASE COLOR label first."""
    candidates = [n for n in material.node_tree.nodes
                  if n.type == "TEX_IMAGE" and n.image is not None
                  and wanted in (_stem(n.image.name), _stem(n.image.filepath))]
    candidates.sort(key=lambda n: n.label.upper() != "BASE COLOR")
    return candidates[0] if candidates else None


def _socket_source(material) -> str:
    """What feeds Base Color right now, for the log (a MIX here is S6's cause)."""
    principled = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    socket = principled.inputs.get("Base Color") if principled is not None else None
    if socket is None or not socket.is_linked:
        return "unlinked"
    node = socket.links[0].from_node
    return f"{node.type}:{node.label or node.name}"


def relink(stage: str = "", materials=None, gltf_path: str = GLTF) -> dict:
    """Point every slot's Base Color at its glTF albedo, print the result, assert all 17."""
    mapping = GLTF_BASECOLOR if gltf_path == GLTF else _gltf_basecolor(gltf_path)
    materials = list(bpy.data.materials if materials is None else materials)
    repaired = []
    for material in materials:
        slot = gltf_slot(material.name)
        if slot is None or material.node_tree is None:
            continue
        principled = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if principled is None:
            continue
        socket = principled.inputs["Base Color"]
        node = _albedo_node(material, _stem(mapping[slot]))
        if node is None:
            node = material.node_tree.nodes.new("ShaderNodeTexImage")
            node.image = bpy.data.images.load(os.path.join(os.path.dirname(gltf_path), mapping[slot]),
                                              check_existing=True)
            node.label = "basecolor"
        # bpy wraps RNA objects per access, so compare by name, not by identity.
        if socket.is_linked and socket.links[0].from_node.name == node.name:
            continue
        before = _socket_source(material)
        for link in list(socket.links):
            material.node_tree.links.remove(link)
        material.node_tree.links.new(node.outputs["Color"], socket)
        repaired.append({"slot": slot, "from": before, "to": basecolor_src(material)})

    state = {m.name: basecolor_src(m) for m in materials}
    matched = [name for name in state if gltf_slot(name) is not None]
    unlinked = [name for name in matched if state[name] is None]
    result = {"at": stage, "slots_matched": len(matched), "repaired": repaired, "unlinked": unlinked,
              "images": {name: state[name] for name in matched}}
    print(f"BASECOLOR {stage} slots: {json.dumps(result['images'], indent=1)}", flush=True)
    print(f"BASECOLOR {stage}: {len(matched)} of {len(mapping)} glTF slots present; "
          f"repaired={[r['slot'] for r in repaired]}; unlinked={unlinked}", flush=True)
    if len(matched) != len(mapping):
        raise SystemExit(f"base colour: {len(matched)} of {len(mapping)} glTF materials in the scene")
    if unlinked:
        raise SystemExit(f"base colour unlinked after repair: {unlinked}")
    return result
