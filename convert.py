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

# ---------- 5. Pisah mesh per komponen ped ----------
def cat_of(name):
    if any(k in name for k in ("Head", "Neck")):
        return "head_000_r"
    if "Foot" in name or "Toe" in name:
        return "feet_000_u"
    if any(k in name for k in ("Pelvis", "Thigh", "Calf")):
        return "lowr_000_u"
    return "uppr_000_u"

vg_names = {vg.index: vg.name for vg in mesh.vertex_groups}
me = mesh.data
vcat = []
for v in me.vertices:
    if v.groups:
        g = max(v.groups, key=lambda x: x.weight)
        vcat.append(cat_of(vg_names[g.group]))
    else:
        vcat.append("uppr_000_u")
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

# ---------- 6. Susun struktur Sollumz & export ----------
try:
    from bpy import context as C
    import importlib
    create_shader = None
    for name in ("Sollumz.ydr.gta5.shader_materials", "Sollumz.ydr.shader_materials",
                 "Sollumz.shared.shader_materials"):
        try:
            create_shader = importlib.import_module(name).create_shader
            print("Pakai modul shader:", name)
            break
        except Exception:
            pass
    if create_shader is None:
        for name, m in list(sys.modules.items()):
            if "shader" in name.lower() and "sollumz" in name.lower():
                print("modul:", name, "create_shader" in dir(m))
                if hasattr(m, "create_shader"):
                    create_shader = m.create_shader
                    break
    if create_shader is None:
        raise RuntimeError("create_shader tidak ditemukan di Sollumz")
    SHADER_CACHE = {}
    drawable = bpy.data.objects.new(PED_NAME, None)
    bpy.context.collection.objects.link(drawable)
    drawable.sollum_type = "sollumz_drawable"
    arm.parent = drawable
    for o in parts:
        o.sollum_type = "sollumz_drawable_model"
        o.parent = drawable
        # shader ped Sollumz (satu material dipakai bersama)
        try:
            for slot in o.material_slots:
                if slot.material is None:
                    continue
                if slot.material.name in SHADER_CACHE:
                    slot.material = SHADER_CACHE[slot.material.name]
                    continue
                old = slot.material
                tex = next((n.image for n in old.node_tree.nodes
                            if n.type == "TEX_IMAGE" and n.image), None)
                mat = create_shader("ped.sps")
                for n in mat.node_tree.nodes:
                    if n.type == "TEX_IMAGE" and n.name == "DiffuseSampler" and tex:
                        n.image = tex
                SHADER_CACHE[old.name] = mat
                slot.material = mat
        except Exception as e:
            print("Shader Sollumz gagal (atur manual):", e)

    bpy.ops.object.select_all(action="DESELECT")
    drawable.select_set(True)
    bpy.context.view_layer.objects.active = drawable
    bpy.ops.sollumz.export_assets(directory=OUT)
    print("Export selesai ke", OUT)
except Exception as e:
    print("Export Sollumz gagal:", e)
    # fallback: simpan .blend supaya bisa dilanjut manual
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "ped_prepared.blend"))
    sys.exit(0)

bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "ped_prepared.blend"))
print(glob.glob(OUT + "/*"))
