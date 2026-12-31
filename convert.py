"""GLB (rig VRM) -> ped GTA 5 via Blender + Sollumz.
Jalan: blender -b -P convert.py   (env: SOLLUMZ_ZIP, INPUT_GLB, OUT_DIR)
"""
import bpy, bmesh, os, sys, glob, json, shutil, zlib
from mathutils import Matrix, Vector, Quaternion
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
    "UpperChest": "SKEL_Spine3", "Neck": "SKEL_Neck_1", "Head": "SKEL_Head",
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

# ---------- Retarget ke skeleton donor ----------
DONOR = json.load(open(os.environ.get("SKELETON", "skeleton.json")))
NAMES = [b["name"] for b in DONOR]
world = []
for b in DONOR:
    x, y, z, w = b["rot"]
    m = Matrix.Translation(b["pos"]) @ Quaternion((w, x, y, z)).to_matrix().to_4x4()
    world.append(m if b["parent"] < 0 else world[b["parent"]] @ m)
POS = {b["name"]: m.translation.copy() for b, m in zip(DONOR, world)}

# satukan ruang koordinat mesh dan armature
for o in (mesh, arm):
    mw = o.matrix_world.copy()
    o.parent = None
    o.data.transform(mw)
    o.matrix_world = Matrix.Identity(4)

def joint(n):
    return arm.data.bones[n].head_local.copy()

# hadap (-Y) dan tinggi disamakan dengan donor
fix = Matrix.Identity(4)
if joint("SKEL_L_Foot").x * POS["SKEL_L_Foot"].x < 0:
    fix = Matrix.Rotation(3.14159265, 4, "Z")
scale = (POS["SKEL_Head"].z - POS["SKEL_L_Foot"].z) / (joint("SKEL_Head").z - joint("SKEL_L_Foot").z)
fix = Matrix.Scale(scale, 4) @ fix
mesh.data.transform(fix)
arm.data.transform(fix)

CHILD = {"SKEL_Pelvis": None, "SKEL_Spine0": "SKEL_Spine1", "SKEL_Spine1": "SKEL_Spine2",
         "SKEL_Spine2": "SKEL_Spine3", "SKEL_Spine3": "SKEL_Neck_1", "SKEL_Neck_1": "SKEL_Head"}
for S in "LR":
    CHILD.update({f"SKEL_{S}_Clavicle": f"SKEL_{S}_UpperArm", f"SKEL_{S}_UpperArm": f"SKEL_{S}_Forearm",
                  f"SKEL_{S}_Forearm": f"SKEL_{S}_Hand", f"SKEL_{S}_Hand": f"SKEL_{S}_Finger20",
                  f"SKEL_{S}_Thigh": f"SKEL_{S}_Calf", f"SKEL_{S}_Calf": f"SKEL_{S}_Foot"})
    for f in range(5):
        CHILD[f"SKEL_{S}_Finger{f}0"] = f"SKEL_{S}_Finger{f}1"
        CHILD[f"SKEL_{S}_Finger{f}1"] = f"SKEL_{S}_Finger{f}2"

bpy.context.view_layer.objects.active = arm
def depth(pb):
    return len(pb.parent_recursive)
for pb in sorted(arm.pose.bones, key=depth):
    if pb.name not in POS:
        continue
    bpy.context.view_layer.update()
    head = pb.head.copy()
    rot = Matrix.Identity(4)
    c = CHILD.get(pb.name)
    if c and c in arm.pose.bones and c in POS:
        rot = (arm.pose.bones[c].head - head).rotation_difference(POS[c] - POS[pb.name]).to_matrix().to_4x4()
    pb.matrix = Matrix.Translation(POS[pb.name]) @ rot @ Matrix.Translation(-head) @ pb.matrix
bpy.context.view_layer.update()

# bekukan pose ke mesh
bpy.context.view_layer.objects.active = mesh
for m in list(mesh.modifiers):
    if m.type != "ARMATURE":
        mesh.modifiers.remove(m)
if mesh.data.shape_keys:
    mesh.shape_key_clear()
bpy.ops.object.modifier_apply(modifier=mesh.modifiers[0].name)

# bobot tulang non-donor (rambut, rok, dll.) pindah ke induk SKEL_
parents = {b.name: (b.parent.name if b.parent else None) for b in arm.data.bones}
def target(n):
    while n and n not in POS:
        n = parents.get(n)
    return n or "SKEL_Pelvis"
for old in [g.name for g in mesh.vertex_groups if g.name not in POS]:
    src = mesh.vertex_groups[old]
    dst = mesh.vertex_groups.get(target(old)) or mesh.vertex_groups.new(name=target(old))
    for v in mesh.data.vertices:
        for g in v.groups:
            if g.group == src.index:
                dst.add([v.index], g.weight, "ADD")
                break
    mesh.vertex_groups.remove(src)

# armature baru, urutan tulang sama persis dengan donor
bpy.data.objects.remove(arm)
arm = bpy.data.objects.new(PED_NAME, bpy.data.armatures.new(PED_NAME))
bpy.context.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode="EDIT")
made = []
for b, m in zip(DONOR, world):
    eb = arm.data.edit_bones.new(b["name"])
    eb.head, eb.tail = (0, 0, 0), (0, 0.05, 0)
    eb.matrix = m
    if b["parent"] >= 0:
        eb.parent = made[b["parent"]]
    made.append(eb)
bpy.ops.object.mode_set(mode="OBJECT")
got = [b.name for b in arm.data.bones]
if got != NAMES:
    raise SystemExit(f"Urutan tulang beda: {got}")
for bone, b in zip(arm.data.bones, DONOR):
    bone.bone_properties.use_manual_tag = True
    bone.bone_properties.manual_tag = b["tag"]
mesh.parent = arm
mesh.modifiers.new("arm", "ARMATURE").object = arm
bpy.context.view_layer.objects.active = mesh
bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)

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
    if any(k in name for k in ("Pelvis", "Thigh", "Calf", "Foot", "Toe")):
        return "lowr_000_u"
    return "uppr_000_r"

vg_names = {vg.index: vg.name for vg in mesh.vertex_groups}
me = mesh.data
vcat = [cat_of(vg_names[max(v.groups, key=lambda x: x.weight).group]) if v.groups else "uppr_000_r"
        for v in me.vertices]
print("Vertex per komponen:", Counter(vcat))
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

    # donor punya varian 001 untuk head dan uppr: isi dengan salinan
    for d0 in [c for c in arm.children if c.name in ("head_000_r", "uppr_000_r")]:
        d1 = d0.copy()
        d1.name = d0.name.replace("_000_", "_001_")
        bpy.context.collection.objects.link(d1)
        for c in d0.children:
            c1 = c.copy()
            bpy.context.collection.objects.link(c1)
            c1.parent = d1

    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.sollumz.export_assets(directory=OUT)
    ydd = glob.glob(os.path.join(OUT, "**", "*.ydd"), recursive=True)
    if not ydd:
        raise RuntimeError(".ydd tidak terbentuk")
    print("Export selesai:", ydd)

    # DDS bernama sama dengan tekstur donor, untuk di-replace di ytd lewat OpenIV
    tdir = os.path.join(OUT, "untuk_ytd")
    os.makedirs(tdir, exist_ok=True)
    src = os.path.join(OUT, f"{PED_NAME}_diff_000.dds")
    for n in ("head_diff_000_a_whi", "head_diff_000_b_whi", "head_diff_001_a_chi", "head_diff_001_b_chi",
              "lowr_diff_000_a_uni", "lowr_diff_000_b_uni", "lowr_diff_000_c_uni",
              "uppr_diff_000_a_whi", "uppr_diff_000_b_whi", "uppr_diff_000_c_chi", "uppr_diff_000_d_chi",
              "uppr_diff_001_a_whi", "uppr_diff_001_b_whi", "uppr_diff_001_c_chi", "uppr_diff_001_d_chi"):
        shutil.copy(src, os.path.join(tdir, n + ".dds"))

    # salinan berkompresi zstd (format file donor)
    try:
        import zstandard
        zdir = os.path.join(OUT, "zstd")
        os.makedirs(zdir, exist_ok=True)
        for f in [p for p in ydd if "gen8" in p]:
            raw = open(f, "rb").read()
            body = zlib.decompressobj(-15).decompress(raw[16:])
            open(os.path.join(zdir, os.path.basename(f)), "wb").write(
                raw[:16] + zstandard.ZstdCompressor(level=9).compress(body))
    except Exception as e:
        print("Salinan zstd gagal:", e)
except Exception as e:
    import traceback
    traceback.print_exc()
    print("Export Sollumz gagal:", e)
    sys.exit(1)

bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "ped_prepared.blend"))
print(glob.glob(OUT + "/*"))
