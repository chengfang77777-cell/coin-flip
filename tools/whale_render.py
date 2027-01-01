"""由 whale.py 在 Blender 里调用：读取网格，正交渲染出颜色、浮雕高度和分类。"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

PITCH = math.radians(16)  # 与 whale.py 相同的镜头俯角


def render(source: Path, target: Path, size: int, samples: int) -> None:
    """渲染颜色，再用自发光渲染浮雕高度和分类"""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    data = np.load(source)
    made = []
    for name in sorted({k.split(".")[0] for k in data.files}):
        v, f = data[f"{name}.v"], data[f"{name}.f"]
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(v.tolist(), [], f.tolist())
        mesh.shade_smooth()
        for key in ("color", "rough", "relief", "kind"):
            value = data[f"{name}.{key}"]
            if key == "color":  # 颜色按 sRGB 给出，渲染用线性值
                value = np.column_stack([np.clip(value, 0, 1) ** 2.2, np.ones(len(value))])
            attr = mesh.attributes.new(f"my_{key}", "FLOAT_COLOR" if key == "color" else "FLOAT", "POINT")
            attr.data.foreach_set("color" if key == "color" else "value", value.astype(np.float32).ravel())
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        made.append(obj)

    def material(name: str) -> tuple[object, object, object]:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        m.node_tree.nodes.clear()
        return m, m.node_tree, m.node_tree.nodes.new("ShaderNodeOutputMaterial")

    def attribute(tree: object, name: str) -> object:
        node = tree.nodes.new("ShaderNodeAttribute")
        node.attribute_name = f"my_{name}"
        return node

    for obj in made:
        m, tree, out = material(obj.name)
        s = tree.nodes.new("ShaderNodeBsdfPrincipled")
        tree.links.new(attribute(tree, "color").outputs["Color"], s.inputs["Base Color"])
        tree.links.new(attribute(tree, "rough").outputs["Fac"], s.inputs["Roughness"])
        s.inputs["Coat Weight"].default_value = {"whale": 0.55, "eye": 1.0}.get(obj.name, 0.0)
        s.inputs["Coat Roughness"].default_value = 0.10
        if obj.name in ("whale", "jet", "drops"):
            s.inputs["Subsurface Weight"].default_value = 0.22
            s.inputs["Subsurface Radius"].default_value = (0.3, 0.6, 1.0)
            s.inputs["Subsurface Scale"].default_value = 0.05
        tree.links.new(s.outputs[0], out.inputs["Surface"])
        obj.data.materials.append(m)

    camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = 2
    right, up, back = Vector((1, 0, 0)), Vector((0, math.sin(PITCH), math.cos(PITCH))), Vector((0, -math.cos(PITCH), math.sin(PITCH)))
    camera.matrix_world = Matrix.Translation(back * 6) @ Matrix((right, up, back)).transposed().to_4x4()
    scene.collection.objects.link(camera)
    scene.camera = camera

    def lamp(at: tuple[float, float, float], size_m: float, power: float, color: tuple[float, float, float]) -> None:
        light = bpy.data.lights.new("lamp", "AREA")
        light.size, light.energy, light.color = size_m, power, color
        obj = bpy.data.objects.new("lamp", light)
        obj.location = at
        obj.rotation_euler = (-Vector(at)).to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(obj)

    lamp((-2.2, -2.4, 3.2), 1.6, 150, (1.0, 0.96, 0.90))
    lamp((2.6, 1.6, 2.2), 1.2, 130, (0.55, 0.85, 1.0))
    lamp((0.6, -3.2, -0.6), 3.0, 26, (0.55, 0.75, 1.0))
    world = bpy.data.worlds.new("world")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.55, 0.74, 1.0, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.55
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
            prefs.refresh_devices()
            if any(d.type == kind for d in prefs.devices):
                for d in prefs.devices:
                    d.use = d.type == kind
                scene.cycles.device = "GPU"
                break
        except TypeError:
            continue
    scene.render.film_transparent = True
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "32"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True

    def shoot(name: str) -> None:
        scene.render.filepath = str(target / f"{name}.exr")
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(scene.render.filepath)
        px = np.empty(size * size * 4, np.float32)
        image.pixels.foreach_get(px)
        np.save(target / f"{name}.npy", px.reshape(size, size, 4)[::-1])

    shoot("color")
    for obj in made:
        m, tree, out = material("relief")
        glow = tree.nodes.new("ShaderNodeEmission")
        pack = tree.nodes.new("ShaderNodeCombineXYZ")
        tree.links.new(attribute(tree, "relief").outputs["Fac"], pack.inputs[0])
        tree.links.new(attribute(tree, "kind").outputs["Fac"], pack.inputs[1])
        tree.links.new(pack.outputs[0], glow.inputs["Color"])
        tree.links.new(glow.outputs[0], out.inputs["Surface"])
        obj.data.materials[0] = m
    scene.cycles.samples = 16
    scene.cycles.use_denoising = False
    shoot("relief")


src, dst, size_px, count = sys.argv[sys.argv.index("--") + 1:]
render(Path(src), Path(dst), int(size_px), int(count))
