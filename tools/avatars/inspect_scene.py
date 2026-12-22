"""Read-only check of a Yui Blender scene and registered VRM operators."""

import json
import bpy


def inspect_scene():
    meshes = {}
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        armature = obj.find_armature()
        keys = obj.data.shape_keys
        meshes[obj.name] = {
            "vertices": len(obj.data.vertices),
            "bones": len(armature.data.bones) if armature else 0,
            "shape_keys_excluding_basis": len(keys.key_blocks) - 1 if keys else 0,
        }
    print(json.dumps({
        "blender": bpy.app.version_string,
        "file": bpy.data.filepath,
        "meshes": meshes,
        "packed_images": sum(bool(image.packed_file) for image in bpy.data.images),
        "vrm_import": "vrm" in dir(bpy.ops.import_scene),
        "vrm_export": "vrm" in dir(bpy.ops.export_scene),
    }, ensure_ascii=False, indent=2))
    if not any(m["bones"] for m in meshes.values()):
        raise RuntimeError("No rigged mesh in the active scene")


if __name__ == "__main__":
    inspect_scene()
