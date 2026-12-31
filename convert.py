"""GLB (rig VRM) -> ped GTA 5 via Blender + Sollumz.
Jalan: blender -b -P convert.py   (env: SOLLUMZ_ZIP, INPUT_GLB, OUT_DIR)
"""
import bpy, bmesh, os, sys, glob
from collections import Counter

INPUT = os.environ.get("INPUT_GLB", "input/model.glb")
OUT = os.path.abspath(os.environ.get("OUT_DIR", "output"))
ZIP = os.environ.get("SOLLUMZ_ZIP", "")
PED_NAME = os.environ.get("PED_NAME", "custom_ped")
TARGET_TRIS = 40000
os.makedirs(OUT, exist_ok=True)

# ---------- 1. Pasang Sollumz ----------
bpy.ops.wm.read_factory_settings(use_empty=True)
if ZIP:
    try:
        bpy.ops.preferences.addon_install(filepath=ZIP)
    except Exception as e:
        print("addon_install gagal:", e)
for mod in ("Sollumz", "sollumz", "bl_ext.user_default.sollumz"):
    try:
        bpy.ops.preferences.addon_enable(module=mod)
        print("Sollumz aktif:", mod)
        break
    except Exception:
        pass

# ---------- 2. Import GLB ----------
bpy.ops.import_scene.gltf(filepath=INPUT)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
# ambil mesh terbesar (badan); sisanya (bola bantu bone) dibuang
meshes = sorted((o for o in bpy.data.objects if o.type == "MESH"),
                key=lambda o: len(o.data.vertices), reverse=True)
mesh = meshes[0]
for o in meshes[1:]:
    bpy.data.objects.remove(o)
print("Vertex mesh utama:", len(mesh.data.vertices))
try:
    print("Op export Sollumz:", [n for n in dir(bpy.ops.sollumz) if "export" in n])
except Exception as e:
    print("bpy.ops.sollumz tidak ada:", e)

# ---------- 3. Rename tulang VRM -> GTA ----------
MAP = {
    "Hips": "SKEL_Pelvis", "Spine": "SKEL_Spine0", "Chest": "SKEL_Spine1",
    "UpperChest": "SKEL_Spine2", "Neck": "SKEL_Neck_1", "Head": "SKEL_Head",
}
for s, S in (("L", "L"), ("R", "R")):
    MAP[f"{s}_Shoulder"] = f"SKEL_{S}_Clavicle"
    MAP[f"{s}_UpperArm"] = f"SKEL_{S}_UpperArm"
    MAP[f"{s}_LowerArm"] = f"SKEL_{S}_Forearm"
    MAP[f"{s}_Hand"] = f"SKEL_{S}_Hand"
    MAP[f"{s}_UpperLeg"] = f"SKEL_{S}_Thigh"
    MAP[f"{s}_LowerLeg"] = f"SKEL_{S}_Calf"
    MAP[f"{s}_Foot"] = f"SKEL_{S}_Foot"
    MAP[f"{s}_ToeBase"] = f"SKEL_{S}_Toe0"
    for fi, fn in enumerate(["Thumb", "Index", "Middle", "Ring", "Little"]):
        for k in (1, 2, 3):
            MAP[f"{s}_{fn}{k}"] = f"SKEL_{S}_Finger{fi}{k-1}"

bpy.context.view_layer.objects.active = arm
for b in arm.data.bones:
    key = b.name.replace("J_Bip_C_", "").replace("J_Bip_", "")
    if key in MAP:
        old = b.name
        b.name = MAP[key]
        vg = mesh.vertex_groups.get(old)
        if vg:
            vg.name = MAP[key]
    else:
        print("Tulang tidak dipetakan:", b.name)

# Tag tulang standar GTA (supaya animasi game cocok). Tulang lain dihitung otomatis dari nama.
TAGS = {
    "SKEL_Pelvis": 11816, "SKEL_L_Thigh": 58271, "SKEL_L_Calf": 63931, "SKEL_L_Foot": 14201,
    "SKEL_L_Toe0": 2108, "SKEL_R_Thigh": 51826, "SKEL_R_Calf": 36864, "SKEL_R_Foot": 52301,
    "SKEL_R_Toe0": 20781, "SKEL_Spine0": 23553, "SKEL_Spine1": 24816, "SKEL_Spine2": 24817,
    "SKEL_Neck_1": 39317, "SKEL_Head": 31086, "SKEL_L_Clavicle": 64729, "SKEL_L_UpperArm": 45509,
    "SKEL_L_Forearm": 61163, "SKEL_L_Hand": 18905, "SKEL_R_Clavicle": 10706,
    "SKEL_R_UpperArm": 40269, "SKEL_R_Forearm": 28252, "SKEL_R_Hand": 57005,
}
# SKEL_ROOT: tulang akar di bawah pelvis
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode="EDIT")
eb = arm.data.edit_bones
pelvis = eb.get("SKEL_Pelvis")
if pelvis and "SKEL_ROOT" not in eb:
    root = eb.new("SKEL_ROOT")
    root.head = (pelvis.head.x, pelvis.head.y, 0.0)
    root.tail = (pelvis.head.x, pelvis.head.y, 0.1)
    pelvis.parent = root
bpy.ops.object.mode_set(mode="OBJECT")
try:
    for b in arm.data.bones:
        if b.name in TAGS:
            b.bone_properties.use_manual_tag = True
            b.bone_properties.manual_tag = TAGS[b.name]
except Exception as e:
    print("Set tag gagal:", e)

# ---------- 4. Decimate ----------
mesh.data.calc_loop_triangles()
tris = len(mesh.data.loop_triangles)
print("Tris awal:", tris)
if tris > TARGET_TRIS:
    bpy.context.view_layer.objects.active = mesh
    mod = mesh.modifiers.new("dec", "DECIMATE")
    mod.ratio = TARGET_TRIS / tris
    # taruh paling atas supaya bisa di-apply
    bpy.ops.object.modifier_move_to_index(modifier="dec", index=0)
    bpy.ops.object.modifier_apply(modifier="dec")
    print("Tris akhir:", len(mesh.data.polygons))

# UV dan vertex color dengan nama yang diminta Sollumz
uvs = mesh.data.uv_layers
if uvs:
    uvs[0].name = "UVMap 0"
else:
    uvs.new(name="UVMap 0")
if "UVMap 1" not in uvs:
    uvs.new(name="UVMap 1")
for cname, rgba in (("Color 1", (1, 1, 1, 1)), ("Color 2", (0, 0, 0, 1))):
    ca = mesh.data.color_attributes.get(cname) or mesh.data.color_attributes.new(cname, "BYTE_COLOR", "CORNER")
    for d in ca.data:
        d.color = rgba

# ---------- 5. Pisah mesh per komponen ped ----------
def cat_of(name):
    if any(k in name for k in ("Head", "Neck")):
        return "head_000_r"
    if "Foot" in name or "Toe" in name:
        return "feet_000_u"
    if any(k in name for k in ("Pelvis", "Thigh", "Calf")):
        return "lowr_000_u"
    return "uppr_000_u"

def skel_of(name):
    """Tulang SKEL_ terdekat (diri sendiri atau induk)."""
    bone = arm.data.bones.get(name)
    while bone and not bone.name.startswith("SKEL_"):
        bone = bone.parent
    return bone.name if bone and bone.name != "SKEL_ROOT" else "SKEL_Pelvis"

vg_names = {vg.index: vg.name for vg in mesh.vertex_groups}
me = mesh.data
vcat = []
for v in me.vertices:
    if v.groups:
        n = vg_names[max(v.groups, key=lambda x: x.weight).group]
        vcat.append("hair_000_r" if "Hair" in n else cat_of(skel_of(n)))
    else:
        vcat.append("uppr_000_u")
print("Vertex per komponen:", Counter(vcat))

# bobot tulang non-GTA (J_Sec dll.) dipindah ke induk SKEL_
for old in [g.name for g in mesh.vertex_groups if not g.name.startswith("SKEL_")]:
    src = mesh.vertex_groups[old]
    dst_name = skel_of(old)
    dst = mesh.vertex_groups.get(dst_name) or mesh.vertex_groups.new(name=dst_name)
    for v in me.vertices:
        for g in v.groups:
            if g.group == src.index:
                dst.add([v.index], g.weight, "ADD")
                break
    mesh.vertex_groups.remove(src)
fcat = [Counter(vcat[i] for i in p.vertices).most_common(1)[0][0] for p in me.polygons]

parts = []
for cat in sorted(set(fcat)):
    o = mesh.copy()
    o.data = mesh.data.copy()
    bpy.context.collection.objects.link(o)
    o.name = cat
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.faces.ensure_lookup_table()
    kill = [f for f in bm.faces if fcat[f.index] != cat]
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    bm.to_mesh(o.data)
    bm.free()
    o.parent = arm
    parts.append(o)
bpy.data.objects.remove(mesh)

# ---------- Tekstur: simpan sebagai DDS + mipmap ----------
import numpy as np, struct

def diffuse_of(mat):
    nodes = mat.node_tree.nodes
    for n in nodes:
        if n.type == "BSDF_PRINCIPLED" and n.inputs["Base Color"].is_linked:
            src = n.inputs["Base Color"].links[0].from_node
            if src.type == "TEX_IMAGE":
                return src.image
    return next((n.image for n in nodes if n.type == "TEX_IMAGE" and n.image), None)

def to_dds(img, name, size=1024):
    img = img.copy()
    img.scale(size, size)
    px = np.empty(size * size * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(size, size, 4)[::-1]
    levels = [px]
    while levels[-1].shape[0] > 4:
        p = levels[-1]
        h = p.shape[0] // 2
        levels.append(p.reshape(h, 2, h, 2, 4).mean(axis=(1, 3)))
    head = [124, 0x2100F, size, size, size * 4, 0, len(levels)] + [0] * 11
    head += [32, 0x41, 0, 32, 0xFF0000, 0xFF00, 0xFF, 0xFF000000]
    head += [0x401008, 0, 0, 0, 0]
    path = os.path.join(OUT, name + ".dds")
    with open(path, "wb") as f:
        f.write(b"DDS " + struct.pack("<31I", *head))
        for lv in levels:
            f.write((np.clip(lv[..., [2, 1, 0, 3]], 0, 1) * 255 + 0.5).astype(np.uint8).tobytes())
    out = bpy.data.images.load(path)
    out.name = name
    return out

# ---------- 6. Susun struktur Sollumz & export ----------
try:
    import importlib
    create_shader = None
    for name in ("Sollumz.ydr.shader_materials", "Sollumz.ydr.gta5.shader_materials"):
        try:
            create_shader = importlib.import_module(name).create_shader
            print("Pakai modul shader:", name)
            break
        except Exception:
            pass
    if create_shader is None:
        raise RuntimeError("create_shader tidak ditemukan di Sollumz")
    from Sollumz.sollumz_properties import LODLevel

    # armature = drawable (struktur ped rigged di Sollumz)
    arm.name = PED_NAME
    arm.sollum_type = "sollumz_drawable_dictionary"

    SHADER_CACHE = {}
    for o in parts:
        comp = o.name
        o.name = comp + "_mesh"
        drw = bpy.data.objects.new(comp, None)
        bpy.context.collection.objects.link(drw)
        drw.sollum_type = "sollumz_drawable"
        drw.parent = arm
        o.sollum_type = "sollumz_drawable_model"
        o.parent = drw
        for slot in o.material_slots:
            if slot.material is None:
                continue
            key = slot.material.name
            if key not in SHADER_CACHE:
                old = slot.material
                tex = diffuse_of(old)
                if tex:
                    tex = to_dds(tex, f"{PED_NAME}_diff_{len(SHADER_CACHE):03d}")
                else:
                    print("Tekstur tidak ditemukan:", key)
                mat = create_shader("ped.sps")
                for n in mat.node_tree.nodes:
                    if n.type == "TEX_IMAGE" and n.name == "DiffuseSampler" and tex:
                        n.image = tex
                        try:
                            n.texture_properties.embedded = True
                        except Exception as e:
                            print("Embed gagal:", e)
                SHADER_CACHE[key] = mat
            slot.material = SHADER_CACHE[key]
        # daftarkan mesh ke slot LOD High
        lods = o.sz_lods
        lods.get_lod(LODLevel.HIGH).mesh = o.data
        lods.active_lod_level = LODLevel.HIGH
        print("Model siap:", o.name, "mat:", [m.name for m in o.data.materials])

    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.sollumz.export_assets(directory=OUT)
    ydd = glob.glob(os.path.join(OUT, "**", "*.ydd"), recursive=True)
    if not ydd:
        raise RuntimeError(".ydd tidak terbentuk")
    print("Export selesai:", ydd)
except Exception as e:
    import traceback
    traceback.print_exc()
    print("Export Sollumz gagal:", e)
    sys.exit(1)

bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "ped_prepared.blend"))
print(glob.glob(OUT + "/*"))
