"""Bozze indossabili del progetto Eous, con una mano di riferimento procedurale.

Costruisce una scena per ogni variante (mano destra taglia M + dispositivo indossato),
una scena di confronto, render Cycles e turntable.

Uso:
  blender --background --python bozze_mano.py -- [--still] [--video] [--save] [--only A,B]
  oppure dentro Blender: apri ed esegui (costruisce solo le scene).
Unità: millimetri (1 unità Blender = 1 mm, scale_length 0.001).
Assi: mano destra con il palmo in basso; Y verso le dita, X+ verso il mignolo, Z+ verso il dorso.
"""
import importlib.util
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

# ============================== PARAMETRI ===================================
def _here():
    f = globals().get("__file__", "")
    if f and os.path.isfile(f):
        return os.path.dirname(os.path.abspath(f))
    for t in bpy.data.texts:
        if t.filepath and os.path.basename(t.filepath) == "bozze_mano.py":
            return os.path.dirname(bpy.path.abspath(t.filepath))
    return os.getcwd()


HERE = _here()
OUT_DIR = os.path.join(HERE, "bozze")

# --- Mano destra, taglia M (mm) ---
MB_RES = 0.9                # risoluzione delle metaball (più basso = più dettagliato)
MB_K = 0.574                # spessore visibile / raggio della metaball (tarato)
KNUCKLES = {                # nocche (articolazioni MCP): x, y, z
    "indice": (-27.0, 98.0, 1.0),
    "medio": (-8.5, 104.0, 1.5),
    "anulare": (10.5, 100.0, 1.0),
    "mignolo": (28.0, 89.0, 0.0),
}
PHALANX_LEN = {"indice": (40, 24, 20), "medio": (45, 28, 21), "anulare": (42, 26, 20), "mignolo": (33, 19, 18)}
PHALANX_R = {"indice": (9.4, 8.3, 7.4), "medio": (9.8, 8.6, 7.6), "anulare": (9.2, 8.1, 7.2),
             "mignolo": (8.0, 7.2, 6.5)}    # semispessore visibile
SPLAY = {"indice": 7.0, "medio": 1.0, "anulare": -5.0, "mignolo": -11.0}   # gradi, + verso il pollice
CURL = {"indice": (10, 16, 10), "medio": (12, 20, 12), "anulare": (14, 24, 14), "mignolo": (16, 27, 15)}
THUMB_CMC = (-17.0, 16.0, -7.0)
THUMB_MCP = (-42.0, 50.0, -9.0)
THUMB_LEN = (32, 27)
THUMB_R = (10.2, 9.4)
THUMB_DIR = (-0.22, 0.95, -0.12)   # direzione della falange prossimale
THUMB_DORSO = (-0.75, 0.0, 0.65)   # verso dell'unghia del pollice
THUMB_CURL = 10.0
FOREARM_LEN = 230.0
# ============================================================================


# --------------------------------- utilità ----------------------------------
def frame(origin, ydir, zhint=(0, 0, 1)):
    y = Vector(ydir).normalized()
    x = y.cross(Vector(zhint)).normalized()
    z = x.cross(y).normalized()
    m = Matrix((x, y, z)).transposed().to_4x4()
    m.translation = Vector(origin)
    return m


def link(ob, coll):
    coll.objects.link(ob)
    return ob


def new_collection(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(c)
    return c


def material(name, color, rough=0.5, metal=0.0, sss=0.0, emit=None, alpha=1.0, transmission=0.0, coat=0.0):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.diffuse_color = color
    if not m.node_tree:
        try:
            m.use_nodes = True
        except Exception:
            pass
    bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return m

    def put(names, value):
        for n in names:
            s = bsdf.inputs.get(n)
            if s is not None:
                s.default_value = value
                return

    put(["Base Color"], color)
    put(["Roughness"], rough)
    put(["Metallic"], metal)
    if sss:
        put(["Subsurface Weight", "Subsurface"], sss)
        put(["Subsurface Scale"], 2.0)
        put(["Subsurface Radius"], (1.0, 0.35, 0.2))
    if emit:
        put(["Emission Color", "Emission"], emit[0])
        put(["Emission Strength"], emit[1])
    if transmission:
        put(["Transmission Weight", "Transmission"], transmission)
    if coat:
        put(["Coat Weight", "Clearcoat"], coat)
    if alpha < 1.0:
        put(["Alpha"], alpha)
    return m


def set_mat(ob, mat):
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    return ob


def mesh_from_bm(name, bm, coll, smooth=False):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        me.shade_smooth()
    return link(bpy.data.objects.new(name, me), coll)


# ---------------------------------- mano ------------------------------------
def capsule(mb, a, b, r_vis, stiff=2.0):
    a, b = Vector(a), Vector(b)
    e = mb.elements.new(type="CAPSULE")
    e.co = (a + b) / 2
    e.radius = r_vis / MB_K
    e.size_x = (b - a).length / 2
    e.rotation = Vector((1, 0, 0)).rotation_difference((b - a).normalized())
    e.stiffness = stiff
    return e


def ellipsoid(mb, co, r_vis, size, rot=None):
    e = mb.elements.new(type="ELLIPSOID")
    e.co = co
    e.radius = r_vis / MB_K
    e.size_x, e.size_y, e.size_z = size
    if rot:
        e.rotation = rot
    return e


def finger_chain(name):
    """Giunture e sistemi di riferimento di un dito (lista di (inizio, fine, matrice 3x3))."""
    p = Vector(KNUCKLES[name])
    r = Matrix.Rotation(math.radians(SPLAY[name]), 3, "Z")
    segs = []
    for ln, ang in zip(PHALANX_LEN[name], CURL[name]):
        r = r @ Matrix.Rotation(math.radians(-ang), 3, "X")
        q = p + r @ Vector((0, ln, 0))
        segs.append((p.copy(), q.copy(), r.copy()))
        p = q
    return segs


def thumb_chain():
    p = Vector(THUMB_MCP)
    r = frame((0, 0, 0), THUMB_DIR, THUMB_DORSO).to_3x3()
    segs = []
    for ln in THUMB_LEN:
        q = p + r @ Vector((0, ln, 0))
        segs.append((p.copy(), q.copy(), r.copy()))
        r = r @ Matrix.Rotation(math.radians(-THUMB_CURL), 3, "X")
        p = q
    return segs


def build_hand(coll, name="mano"):
    """Mano destra a metaball, convertita in mesh. Ritorna (oggetto, scheletro)."""
    parts = []

    def family(fname):
        mb = bpy.data.metaballs.new(fname)
        mb.resolution = MB_RES
        mb.render_resolution = MB_RES
        mb.threshold = 0.6
        ob = bpy.data.objects.new(fname, mb)
        coll.objects.link(ob)
        parts.append(ob)
        return mb

    # palmo, polso e avambraccio (una famiglia: si fondono tra loro)
    mb = family(name + "_palmo")
    base_y = 12.0
    for k, (x, y, z) in KNUCKLES.items():
        xb = x * 0.55
        capsule(mb, (xb, base_y, -1.0), (x, y - 4.0, z - 1.0), 10.5)
    ellipsoid(mb, (0.0, 55.0, -2.5), 22.0, (1.45, 1.75, 0.46))
    ellipsoid(mb, (-23.0, 36.0, -6.0), 15.0, (1.0, 1.4, 0.8))      # tenare
    ellipsoid(mb, (24.0, 44.0, -4.0), 11.0, (0.85, 2.0, 0.8))       # ipotenare
    capsule(mb, THUMB_CMC, THUMB_MCP, 11.5)                           # metacarpo del pollice
    n = 11
    for i in range(n):
        t = i / (n - 1)
        y = 0.0 - t * FOREARM_LEN
        w = 28.5 + 7.5 * t          # semilarghezza
        h = 17.5 + 8.0 * t          # semispessore
        ellipsoid(mb, (0.0, y, -3.0 - 2.0 * t), 20.0, (w / 20.0 * 0.82, 1.15, h / 20.0 * 0.82))

    skel = {}
    for fname in KNUCKLES:
        segs = finger_chain(fname)
        skel[fname] = segs
        mbf = family(name + "_" + fname)
        for (a, b, _), rv in zip(segs, PHALANX_R[fname]):
            capsule(mbf, a, b, rv)
    segs = thumb_chain()
    skel["pollice"] = segs
    mbt = family(name + "_pollice")
    capsule(mbt, THUMB_MCP, segs[0][1], THUMB_R[0])
    capsule(mbt, segs[0][1], segs[1][1], THUMB_R[1])

    # conversione: una mesh chiusa per parte (per le booleane) e una mesh unica da mostrare
    dg = bpy.context.evaluated_depsgraph_get()
    bm = bmesh.new()
    pieces = {}
    for ob in parts:
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
        bm.from_mesh(me)
        key = ob.name[len(name) + 1:]
        me.name = name + "_parte_" + key
        pieces[key] = link(bpy.data.objects.new(me.name, me), coll)
        pieces[key].hide_render = True
        pieces[key].hide_set(True)
    for ob in parts:
        mbd = ob.data
        bpy.data.objects.remove(ob)
        bpy.data.metaballs.remove(mbd)
    hand = mesh_from_bm(name, bm, coll, smooth=True)
    return hand, skel, pieces


def bvh_of(objs):
    bm = bmesh.new()
    for ob in objs:
        tmp = bmesh.new()
        tmp.from_mesh(ob.data)
        tmp.transform(ob.matrix_world)
        me = bpy.data.meshes.new("_tmp")
        tmp.to_mesh(me)
        tmp.free()
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
    tree = BVHTree.FromBMesh(bm)
    bm.free()
    return tree


def build_nails(skel, bvh, coll, mat):
    out = []
    for fname, segs in skel.items():
        a, b, r = segs[-1]
        axis = (b - a).normalized()
        dors = r @ Vector((0, 0, 1))
        c = a + (b - a) * 0.62
        hit = bvh.ray_cast(c + dors * 30, -dors)
        if hit[0] is None:
            continue
        rv = (THUMB_R[-1] if fname == "pollice" else PHALANX_R[fname][-1])
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=1.0)
        bmesh.ops.scale(bm, vec=(rv * 0.62, (b - a).length * 0.36, 0.9), verts=bm.verts)
        m = frame(hit[0] + dors * 0.1, axis, dors)
        bm.transform(m)
        out.append(set_mat(mesh_from_bm("unghia_" + fname, bm, coll, smooth=True), mat))
    return out


# --------------------------------- scena ------------------------------------
def setup_units(scene):
    us = scene.unit_settings
    us.system = "METRIC"
    us.scale_length = 0.001
    us.length_unit = "MILLIMETERS"


def setup_render(scene, samples=128, res=(1600, 1000)):
    try:
        scene.render.engine = "CYCLES"
    except TypeError as e:
        print("Motore non disponibile:", e)
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for dev_type in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = dev_type
            prefs.get_devices()
            if any(d.type == dev_type for d in prefs.devices):
                for d in prefs.devices:
                    d.use = d.type == dev_type
                scene.cycles.device = "GPU"
                break
        except TypeError:
            continue
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    # denoiser sulla GPU: con OpenImageDenoise su CPU il collo di bottiglia era la CPU
    den = [i.identifier for i in scene.cycles.bl_rna.properties["denoiser"].enum_items]
    if scene.cycles.device == "GPU" and "OPTIX" in den and prefs.compute_device_type == "OPTIX":
        scene.cycles.denoiser = "OPTIX"
    elif hasattr(scene.cycles, "denoising_use_gpu"):
        scene.cycles.denoising_use_gpu = True
    scene.render.resolution_x, scene.render.resolution_y = res
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX" if "AgX" in [
        i.identifier for i in bpy.types.ColorManagedViewSettings.bl_rna.properties["view_transform"].enum_items
    ] else scene.view_settings.view_transform


def setup_world(scene):
    w = bpy.data.worlds.get("studio") or bpy.data.worlds.new("studio")
    scene.world = w
    if not w.node_tree:
        try:
            w.use_nodes = True
        except Exception:
            pass
    bg = next((n for n in w.node_tree.nodes if n.type == "BACKGROUND"), None)
    if bg:
        bg.inputs[0].default_value = (0.62, 0.66, 0.72, 1.0)
        bg.inputs[1].default_value = 0.55


def add_lights(coll):
    def sun(name, rot, energy, angle, color=(1, 1, 1)):
        ld = bpy.data.lights.new(name, "SUN")
        ld.energy = energy
        ld.angle = math.radians(angle)
        ld.color = color
        ob = link(bpy.data.objects.new(name, ld), coll)
        ob.rotation_euler = [math.radians(a) for a in rot]
        return ob
    sun("sole_chiave", (40, 10, 35), 3.2, 8, (1.0, 0.97, 0.92))
    sun("sole_riempimento", (60, -20, -130), 1.0, 25, (0.85, 0.9, 1.0))
    sun("sole_contro", (-60, 0, 180), 1.6, 5)


def add_floor(coll, z=-60.0):
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=4000)
    bmesh.ops.translate(bm, vec=(0, 0, z), verts=bm.verts)
    ob = mesh_from_bm("pavimento", bm, coll)
    set_mat(ob, material("pavimento", (0.55, 0.57, 0.6, 1), rough=0.8))
    return ob


def add_camera(coll, name, target, direction, dist, lens=60.0, ortho=0.0):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    if ortho:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho
    cd.clip_start, cd.clip_end = 1.0, 20000.0
    ob = link(bpy.data.objects.new(name, cd), coll)
    d = Vector(direction).normalized()
    ob.location = Vector(target) + d * dist
    ob.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    return ob


def render_still(scene, cam, path):
    scene.camera = cam
    scene.render.filepath = path
    scene.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(write_still=True, scene=scene.name)
    print("Render:", path)


def clear_all():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)
    for blocks in (bpy.data.meshes, bpy.data.metaballs, bpy.data.cameras, bpy.data.lights, bpy.data.curves,
                   bpy.data.materials):
        for b in list(blocks):
            if b.users == 0:
                blocks.remove(b)


# ------------------------------ dispositivi ---------------------------------
def load_case(fname, modname):
    spec = importlib.util.spec_from_file_location(modname, os.path.join(HERE, fname))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ESP = load_case("case.py", "eous_case_esp32")
MPU = load_case("case_mpu6050.py", "eous_case_mpu6050")

M = {}   # materiali


def make_materials():
    M["pelle"] = material("pelle", (0.80, 0.56, 0.44, 1), rough=0.45, sss=0.25)
    M["unghia"] = material("unghia", (0.86, 0.66, 0.6, 1), rough=0.25)
    M["guscio"] = material("PLA grafite", (0.035, 0.04, 0.045, 1), rough=0.55)
    M["coperchio"] = material("PLA arancio Eous", (0.95, 0.36, 0.06, 1), rough=0.45)
    M["sella"] = material("TPU grigio chiaro", (0.72, 0.74, 0.74, 1), rough=0.7)
    M["eso"] = material("PETG verde acqua", (0.08, 0.55, 0.52, 1), rough=0.35, coat=0.3)
    M["fumé"] = material("PETG fume", (0.35, 0.37, 0.42, 1), rough=0.08, transmission=1.0)
    M["velcro"] = material("velcro", (0.025, 0.027, 0.03, 1), rough=0.95)
    M["rame"] = material("pad rame", (0.8, 0.33, 0.14, 1), rough=0.42, metal=0.7)
    M["pcb"] = material("PCB", (0.01, 0.012, 0.015, 1), rough=0.4)
    M["oled_pcb"] = material("PCB OLED", (0.01, 0.04, 0.16, 1), rough=0.4)
    M["vetro"] = material("vetro OLED", (0.0, 0.0, 0.0, 1), rough=0.05, coat=1.0)
    M["pixel"] = material("pixel OLED", (0.6, 0.95, 1.0, 1), emit=((0.55, 0.92, 1.0, 1), 6.0))
    M["oro"] = material("oro", (1.0, 0.78, 0.35, 1), rough=0.25, metal=1.0)
    M["metallo"] = material("schermatura", (0.75, 0.76, 0.78, 1), rough=0.3, metal=1.0)
    M["batteria"] = material("LiPo", (0.78, 0.8, 0.82, 1), rough=0.35, metal=0.8)
    M["calza"] = material("guaina cavo", (0.02, 0.02, 0.025, 1), rough=0.75)
    M["manica"] = material("manica felpa", (0.05, 0.07, 0.13, 1), rough=0.95)
    M["etichetta"] = material("etichetta", (0.12, 0.12, 0.13, 1), rough=0.6)
    M["jst"] = material("JST PA66", (0.93, 0.91, 0.86, 1), rough=0.45)
    M["bocca"] = material("JST interno", (0.02, 0.02, 0.02, 1), rough=0.6)
    for k, c in {"3V3": (0.8, 0.03, 0.03, 1), "GND": (0.015, 0.015, 0.015, 1), "SDA": (0.95, 0.75, 0.05, 1),
                 "SCL": (0.1, 0.6, 0.15, 1), "INT": (0.1, 0.3, 0.9, 1), "BTN": (0.92, 0.92, 0.9, 1)}.items():
        M["filo_" + k] = material("filo " + k, c, rough=0.4)


def build_library(coll):
    lib = {}
    for key, mod in (("esp", ESP), ("mpu", MPU)):
        b, l = mod.build_base(coll), mod.build_lid(coll)
        for part, ob in (("base", b), ("lid", l)):
            ob.data.materials.append(None)
            lib[key + "_" + part] = ob.data
    return lib


def empty(name, coll, matrix=None, parent=None):
    ob = link(bpy.data.objects.new(name, None), coll)
    ob.empty_display_size = 6
    if parent:
        ob.parent = parent
    if matrix is not None:
        if parent:
            ob.matrix_local = matrix
        else:
            ob.matrix_world = matrix
    return ob


def inst(name, me, coll, mat, parent=None, matrix=None):
    ob = link(bpy.data.objects.new(name, me), coll)
    if parent:
        ob.parent = parent
    if matrix is not None:
        ob.matrix_local = matrix
    if len(ob.material_slots):
        ob.material_slots[0].link = "OBJECT"
        ob.material_slots[0].material = mat
    return ob


def add_case(ctx, key, name, F, lid_mat=None):
    e = empty(name, ctx["coll"], F)
    inst(name + "_base", ctx["lib"][key + "_base"], ctx["coll"], M["guscio"], e)
    inst(name + "_coperchio", ctx["lib"][key + "_lid"], ctx["coll"], lid_mat or M["coperchio"], e)
    mod = ESP if key == "esp" else MPU
    ports = ctx.setdefault("ports", {})
    for p in mod.jst_ports():
        Wp = F @ mod.port_matrix(p)
        add_header(ctx, name + "_jst_" + p["nome"], Wp, p["A"], mod)
        ports[(name, p["nome"])] = (Wp, p)
    return e


def add_header(ctx, name, Wp, A, mod=ESP):
    """Header JST-PH laterale a pannello: frontale a filo della parete esterna."""
    pe = empty(name, ctx["coll"], Wp)
    box_obj(name + "_corpo", ctx["coll"], (A, mod.JST_D, mod.JST_H), (0, -mod.JST_D / 2, 0), M["jst"], pe)
    box_obj(name + "_bocca", ctx["coll"], (A - 1.0, 0.4, mod.JST_H - 1.3), (0, 0.05, 0.15), M["bocca"], pe)
    return pe


def add_plug(ctx, name, Wp, n, A):
    """Spina PHR-n inserita nell'header: ritorna i punti d'uscita dei fili."""
    pe = empty(name, ctx["coll"], Wp)
    box_obj(name + "_corpo", ctx["coll"], (A - 0.1, 6.0, 4.5), (0, 0.4, 0), M["jst"], pe, bevel=0.3)
    return [Wp @ Vector(((i - (n - 1) / 2) * 2.0, 3.4, 0.0)) for i in range(n)]


def jst_cable(ctx, name, Wa, Wb, kinds, mid=(), r=0.5):
    """Cavo con spina JST-PH a entrambe le estremità (Wa, Wb: matrici delle porte)."""
    n = len(kinds)
    A = 2.0 * (n - 1) + 3.8
    pa = add_plug(ctx, name + "_spina_a", Wa, n, A + 0.1)
    pb = add_plug(ctx, name + "_spina_b", Wb, n, A + 0.1)
    for i, k in enumerate(kinds):
        j = n - 1 - i
        ya, yb = Wa.col[1].to_3d(), Wb.col[1].to_3d()
        off = Wa.col[0].to_3d() * ((i - (n - 1) / 2) * 1.1)
        pts = [(pa[i], True), (pa[i] + ya * 4.0, True)]
        pts += [(Vector(q) + off, False) for q in mid]
        pts += [(pb[j] + yb * 4.0, True), (pb[j], True)]
        wire(ctx, "%s_%s" % (name, k), pts, k, r=r)


def jst_pigtail(ctx, name, Wp, kinds, path, r=0.5):
    """Spina JST-PH con fili che seguono path (lista di (punto, libero)) fino all'altro capo."""
    n = len(kinds)
    pa = add_plug(ctx, name + "_spina", Wp, n, 2.0 * (n - 1) + 3.9)
    ya = Wp.col[1].to_3d()
    xa = Wp.col[0].to_3d()
    for i, k in enumerate(kinds):
        off = xa * ((i - (n - 1) / 2) * 1.1)
        pts = [(pa[i], True), (pa[i] + ya * 4.0, True)] + [(q + off, f) for q, f in path]
        wire(ctx, "%s_%s" % (name, k), pts, k, r=r)


def box_obj(name, coll, size, center=(0, 0, 0), mat=None, parent=None, bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    bmesh.ops.translate(bm, vec=center, verts=bm.verts)
    ob = mesh_from_bm(name, bm, coll)
    if parent:
        ob.parent = parent
    if bevel:
        m = ob.modifiers.new("smusso", "BEVEL")
        m.width = bevel
        m.segments = 3
    if mat:
        set_mat(ob, mat)
    return ob


def text_obj(name, body, coll, size, mat, parent=None, matrix=None, align="CENTER"):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = body
    cu.size = size
    cu.align_x = align
    cu.align_y = "CENTER"
    ob = link(bpy.data.objects.new(name, cu), coll)
    if parent:
        ob.parent = parent
    if matrix is not None:
        ob.matrix_local = matrix
    cu.materials.append(mat)
    return ob


def add_oled(ctx, name, M_world, text="EOUS \u00b7 BLE\nGESTO: CLIC"):
    """Modulo OLED 0,91" 128x32 (38 x 12 mm). Origine al centro del fondo, lato lungo su X."""
    c = ctx["coll"]
    e = empty(name, c, M_world)
    box_obj(name + "_pcb", c, (38.0, 12.0, 1.2), (0, 0, 0.6), M["oled_pcb"], e)
    box_obj(name + "_vetro", c, (30.0, 11.5, 1.4), (2.5, 0, 1.9), M["vetro"], e)
    for i in range(4):
        box_obj(name + "_pin%d" % i, c, (1.2, 1.2, 1.6), (-17.0, -3.81 + i * 2.54, 0.8), M["oro"], e)
    text_obj(name + "_testo", text, c, 2.15, M["pixel"], e, Matrix.Translation((3.0, 0.2, 2.62)))
    return e


def add_badge(ctx, F, y, z=None):
    """Cornice sul coperchio con l'OLED orizzontale, leggibile da chi indossa."""
    z = ESP.Z_LID if z is None else z
    e = empty("cornice", ctx["coll"], F @ Matrix.Translation((0, y, z)))
    bez = box_obj("cornice_oled", ctx["coll"], (44.0, 18.0, 2.6), (0, 0, 1.3), M["guscio"], e, bevel=1.2)
    return add_oled(ctx, "oled", F @ Matrix.Translation((0, y, z + 2.6)))


def oled_pins(e):
    return [e.matrix_world @ Vector((-17.0, -3.81 + i * 2.54, 1.8)) for i in range(4)]


# ------------------------------ geometria mano ------------------------------
def grid(w, l, nx=5, ny=7, cx=0.0, cy=0.0):
    return [(cx - w / 2 + w * i / (nx - 1), cy - l / 2 + l * j / (ny - 1)) for i in range(nx) for j in range(ny)]


def seat_frame(bvh, center, ydir, footprint, gap=0.6, up=(0, 0, 1), ray_h=80.0, normal_fit=True):
    """Appoggia un oggetto a fondo piatto sulla superficie: ritorna la matrice con Z = normale media."""
    F = frame(center, ydir, up)
    if normal_fit:
        ns = []
        for x, y in footprint:
            h = bvh.ray_cast(F @ Vector((x, y, ray_h)), -F.col[2].to_3d(), ray_h * 2)
            if h[0] is not None:
                n = h[1] if h[1].dot(F.col[2].to_3d()) > 0 else -h[1]
                ns.append(n)
        if ns:
            F = frame(center, ydir, sum(ns, Vector()).normalized())
    zs = []
    for x, y in footprint:
        h = bvh.ray_cast(F @ Vector((x, y, ray_h)), -F.col[2].to_3d(), ray_h * 2)
        if h[0] is not None:
            zs.append((F.inverted() @ h[0]).z)
    top = max(zs) if zs else 0.0
    F = F @ Matrix.Translation((0, 0, top + gap))
    return F, (min(zs) if zs else 0.0) - (top + gap)


def contour(c, u, v, bvh, n=120, off=0.8, rmax=120.0, inside_out=True):
    pts = []
    for i in range(n):
        th = 2 * math.pi * i / n
        d = u * math.cos(th) + v * math.sin(th)
        if inside_out:
            h = bvh.ray_cast(c, d, rmax)
        else:
            h = bvh.ray_cast(c + d * rmax, -d, rmax)
        if h[0] is not None:
            pts.append((th, h[0] + d * off))
    return pts


def ribbon(name, pts, wdir, width, thick, c, coll, mat, closed=False):
    """Nastro (cinturino) lungo una polilinea: larghezza lungo wdir, spessore verso l'esterno da c."""
    n = len(pts)
    bm = bmesh.new()
    rows = []
    for i, p in enumerate(pts):
        a = pts[(i - 1) % n] if (closed or i > 0) else p
        b = pts[(i + 1) % n] if (closed or i < n - 1) else p
        t = (b - a)
        if t.length < 1e-6:
            t = Vector((1, 0, 0))
        nrm = wdir.cross(t).normalized()
        if nrm.dot(p - c) < 0:
            nrm = -nrm
        h = wdir * (width / 2)
        rows.append([bm.verts.new(p - h), bm.verts.new(p + h), bm.verts.new(p + h + nrm * thick),
                     bm.verts.new(p - h + nrm * thick)])
    m = n if closed else n - 1
    for i in range(m):
        r0, r1 = rows[i], rows[(i + 1) % n]
        for k in range(4):
            try:
                bm.faces.new((r0[k], r0[(k + 1) % 4], r1[(k + 1) % 4], r1[k]))
            except ValueError:
                pass
    if not closed:
        bm.faces.new(list(reversed(rows[0])))
        bm.faces.new(rows[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return set_mat(mesh_from_bm(name, bm, coll), mat)


def closed_band(ctx, name, c, u, v, w, bvh, width, thick=1.6, mat=None, inside_out=False, rmax=120.0, off=0.6):
    pts = [p for _, p in contour(c, u, v, bvh, 140, off, rmax, inside_out)]
    return ribbon(name, pts, w, width, thick, c, ctx["coll"], mat or M["velcro"], closed=True)


def strap_through_slots(ctx, name, F, ear, c_inside, bvh, width, thick=1.6, inside_out=False, rmax=120.0):
    """Cinturino che gira attorno alla mano e passa nelle due asole (come una fibbia)."""
    u, v, w = F.col[0].to_3d(), F.col[2].to_3d(), F.col[1].to_3d()
    o = F @ Vector((0, ear["y"], 0))
    c = c_inside + w * (o - c_inside).dot(w)
    pts = contour(c, u, v, bvh, 160, 0.7, rmax, inside_out)

    def pc(p):
        d = p - c
        return d.dot(u), d.dot(v)

    def wp(a, b):
        return c + u * a + v * b

    def ang(a, b):
        return math.atan2(b, a) % (2 * math.pi)

    tops = {}
    for s in (-1, 1):
        a_s, b_t = pc(F @ Vector((s * ear["xs"], ear["y"], ear["top"])))
        a_o, _ = pc(F @ Vector((s * ear["xo"], ear["y"], ear["top"])))
        h = bvh.ray_cast(wp(a_s, b_t), -v, 60)
        b_skin = pc(h[0])[1] + 0.8 if h[0] is not None else b_t - 6
        h = bvh.ray_cast(wp(a_o, b_t), -v, 60)
        b_out = pc(h[0])[1] + 0.8 if h[0] is not None else b_skin
        tops[s] = (a_s, a_o, b_t + 0.35, b_skin, b_out)
    th_l = ang(tops[-1][1], tops[-1][4])
    th_r = ang(tops[1][1], tops[1][4])
    span = (th_r - th_l) % (2 * math.pi)
    arc = sorted(((th - th_l) % (2 * math.pi), p) for th, p in pts)
    arc = [p for k, p in arc if 0.02 < k < span - 0.02]
    a_s, a_o, b_top, b_skin, b_out = tops[-1]
    left = [wp(a_s, b_skin), wp(a_s, b_top), wp(a_o - 0.6, b_top), wp(a_o - 1.2, b_out)]
    a_s, a_o, b_top, b_skin, b_out = tops[1]
    right = [wp(a_o + 0.2, b_out - 0.2), wp(a_s, b_skin), wp(a_s, b_top), wp(a_o + 0.8, b_top),
             wp(a_o + 2.2, b_out + thick + 0.3)]
    tail, length = [], 0.0
    for p in reversed(arc):
        d = (p - c).normalized()
        q = p + d * (thick + 0.3)
        if tail:
            length += (q - tail[-1]).length
        tail.append(q)
        if length > 28:
            break
    path = left + arc + right + tail
    return ribbon(name, path, w, width, thick, c, ctx["coll"], M["velcro"])


def ears_of(mod):
    sw = mod.STRAP_T + 2 * mod.SLOT_CLR
    return {"xs": mod.W_OUT / 2 + mod.EAR_GAP + sw / 2, "xo": mod.W_OUT / 2 + mod.EAR_GAP + sw + mod.EAR_MARGIN,
            "y": mod.EAR_Y, "top": mod.EAR_T}


def bool_keep(target, tool, op, self_check=False):
    m = target.modifiers.new("b", "BOOLEAN")
    m.operation = op
    m.solver = ESP._solver()
    m.object = tool
    if self_check and hasattr(m, "use_self"):
        m.use_self = True
    ESP.apply_modifiers(target)


def offset_copy(part, d, coll):
    ob = link(bpy.data.objects.new(part.name + "_off", part.data.copy()), coll)
    m = ob.modifiers.new("d", "DISPLACE")
    m.strength = d
    m.mid_level = 0.0
    ESP.apply_modifiers(ob)
    return ob


def remove_ob(ob):
    me = ob.data
    bpy.data.objects.remove(ob)
    if me and me.users == 0:
        bpy.data.meshes.remove(me)


def local_prism(name, pts, z0, z1, Fm, coll):
    ob = ESP.prism(name, pts, z0, z1, coll)
    ob.matrix_world = Fm
    return ob


def shell(name, ctx, part, region, thick, mat, cuts=(), gap=0.0):
    off = offset_copy(part, thick + gap, ctx["coll"])
    bool_keep(region, off, "INTERSECT", self_check=True)
    remove_ob(off)
    inner = offset_copy(part, gap, ctx["coll"]) if gap else part
    bool_keep(region, inner, "DIFFERENCE", self_check=True)
    if gap:
        remove_ob(inner)
    for cut in cuts:
        bool_keep(region, cut, "DIFFERENCE")
        remove_ob(cut)
    region.name = name
    region.data.shade_smooth()
    return set_mat(region, mat)


def finger_frame(segs, i, t, rv_extra=0.0):
    a, b, r = segs[i]
    m = r.to_4x4()
    m.translation = a.lerp(b, t)
    return m


def ring(ctx, name, finger, i=0, t=0.5, width=7.0, thick=2.2, mat=None):
    segs = ctx["skel"][finger]
    rv = THUMB_R[i] if finger == "pollice" else PHALANX_R[finger][i]
    Fm = finger_frame(segs, i, t)
    region = local_prism(name, ESP.rrect(60, width, 0), -30, 30, Fm, ctx["coll"])
    gapcut = local_prism(name + "_apertura", ESP.rrect(rv * 1.1, width + 4, 0), -30, -rv * 0.45, Fm, ctx["coll"])
    return shell(name, ctx, ctx["pieces"][finger], region, thick, mat or M["eso"], [gapcut], gap=0.25), Fm


def thimble(ctx, name, finger, thick=1.6, mat=None):
    segs = ctx["skel"][finger]
    a, b, r = segs[-1]
    ln = (b - a).length
    rv = THUMB_R[-1] if finger == "pollice" else PHALANX_R[finger][-1]
    Fm = finger_frame(segs, len(segs) - 1, 0.0)
    region = local_prism(name, ESP.rrect(60, ln + 20, 0, 0, ln * 0.12 + (ln + 20) / 2), -30, 30, Fm, ctx["coll"])
    win = local_prism(name + "_finestra", ESP.rrect(rv * 1.15, ln * 0.62, rv * 0.5, 0, ln * 0.6), -30, -rv * 0.25,
                      Fm, ctx["coll"])
    return shell(name, ctx, ctx["pieces"][finger], region, thick, mat or M["eso"], [win], gap=0.2)


def fingertip_pad(ctx, finger, d=10.0):
    segs = ctx["skel"][finger]
    a, b, r = segs[-1]
    c = a.lerp(b, 0.62)
    if finger == "pollice":
        tip = ctx["skel"]["indice"][-1][1]
        ax = (b - a).normalized()
        dirv = (tip - c)
        dirv = (dirv - ax * dirv.dot(ax)).normalized()
    else:
        dirv = -(r @ Vector((0, 0, 1)))
    h = ctx["bvh"].ray_cast(c, dirv, 40)
    n = h[1] if h[1].dot(dirv) > 0 else -h[1]
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=40, radius1=d / 2, radius2=d / 2, depth=0.4)
    m = frame(h[0] + n * 0.15, (b - a), n)
    bm.transform(m)
    ob = set_mat(mesh_from_bm("pad_" + finger, bm, ctx["coll"], smooth=False), M["rame"])
    return ob, h[0], n


# ---------------------------------- cavi ------------------------------------
def poly_curve(name, pts, r, mat, coll):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = r
    cu.bevel_resolution = 3
    cu.use_fill_caps = True
    cu.resolution_u = 4
    sp = cu.splines.new("NURBS")
    sp.points.add(len(pts) - 1)
    for i, p in enumerate(pts):
        sp.points[i].co = (p.x, p.y, p.z, 1.0)
    sp.order_u = min(4, len(pts))
    sp.use_endpoint_u = True
    cu.materials.append(mat)
    return link(bpy.data.objects.new(name, cu), coll)


def hug(p, bvh, r, down=Vector((0, 0, -1))):
    h = bvh.ray_cast(p - down * 60, down, 140)
    if h[0] is None:
        return p
    n = h[1] if h[1].dot(down) < 0 else -h[1]
    return h[0] + n * (r + 0.3)


def wire(ctx, name, waypoints, kind, r=0.55, bvh=None):
    """waypoints: lista di (punto, libero). I tratti non liberi seguono la superficie."""
    bvh = bvh or ctx["hug"]
    out, fixed = [], []
    for i in range(len(waypoints) - 1):
        (p0, f0), (p1, f1) = waypoints[i], waypoints[i + 1]
        n = max(1, int((p1 - p0).length / 2.0))
        for k in range(n):
            t = k / n
            p = p0.lerp(p1, t)
            if f0 and f1:
                out.append(p)
                fixed.append(True)
                continue
            q = hug(p, bvh, r)
            wgt = 1.0
            if f0:
                wgt = min(1.0, t * 2.5)
            if f1:
                wgt = min(wgt, (1 - t) * 2.5)
            out.append(p.lerp(q, wgt))
            fixed.append(k == 0 and f0)
    out.append(waypoints[-1][0] if waypoints[-1][1] else hug(waypoints[-1][0], bvh, r))
    fixed.append(True)
    fixed[0] = True
    # filo teso: lisciatura, senza mai scendere sotto la pelle
    down = Vector((0, 0, -1))
    for _ in range(6):
        new = list(out)
        for i in range(1, len(out) - 1):
            if fixed[i]:
                continue
            p = (out[i - 1] + out[i] * 2 + out[i + 1]) / 4
            q = hug(p, bvh, r)
            if (p - q).dot(-down) < 0:
                p = q
            new[i] = p
        out = new
    return poly_curve(name, out, r, M["filo_" + kind], ctx["coll"])


def esp_pin_exit(F, n, lane=0):
    """Punti di partenza di un filo dal pin n del connettore sinistro."""
    y = ESP.pin_y(n)
    x_pin = -(ESP.BOARD_W / 2 - 1.27)
    return [(F @ Vector((x_pin, y, ESP.Z_PCB + ESP.PCB_T + 0.7)), True),
            (F @ Vector((-ESP.W_OUT / 2 - 1.2, y, ESP.Z_CABLE + 0.9)), True),
            (F @ Vector((-ESP.W_OUT / 2 - 3.5 - lane * 1.25, y + 2.0, -2.0)), False)]


def surf_point(ctx, axis_pt, n, rv, r=0.55):
    """Punto sulla pelle nella direzione n dall'asse del dito (raycast dall'esterno)."""
    h = ctx["bvh"].ray_cast(axis_pt + n * 30, -n, 40)
    if h[0] is None:
        return axis_pt + n * (rv + 1.5)
    nn = h[1] if h[1].dot(n) > 0 else -h[1]
    return h[0] + nn * (r + 0.35)


FINGER_SIDE = {"indice": 1.15, "medio": 0.45, "anulare": 0.45, "mignolo": 0.45, "pollice": 0.0}


def finger_route(ctx, finger, lane=0.0, side=None):
    """Punti sul dorso del dito, spostati verso il lato del pollice."""
    side = FINGER_SIDE[finger] if side is None else side
    segs = ctx["skel"][finger]
    rads = THUMB_R if finger == "pollice" else PHALANX_R[finger]
    pts = []
    for (a, b, r), rv in zip(segs, rads):
        dors = r @ Vector((0, 0, 1))
        lat = -(r @ Vector((1, 0, 0)))
        n = (dors * math.cos(side + lane) + lat * math.sin(side + lane)).normalized()
        for t in (0.15, 0.5, 0.85):
            pts.append((surf_point(ctx, a.lerp(b, t), n, rv), True))
    return pts


def pad_wire(ctx, name, start, finger, pad, mcp_lane=0.0, via=()):
    segs = ctx["skel"][finger]
    a, b, r = segs[-1]
    rv = THUMB_R[-1] if finger == "pollice" else PHALANX_R[finger][-1]
    ppos, pn = pad[1], pad[2]
    fr = finger_route(ctx, finger, mcp_lane)
    a0, _, r0 = segs[0]
    rv0 = THUMB_R[0] if finger == "pollice" else PHALANX_R[finger][0]
    knuckle = (surf_point(ctx, a0, r0 @ Vector((0, 0, 1)), rv0, 1.2), True)
    route = list(start) + list(via) + [knuckle] + fr[:-2]
    # discesa morbida attorno al polpastrello fino al bordo del pad
    ax = (b - a).normalized()
    last = fr[-3][0]
    c0 = a + ax * (last - a).dot(ax)
    d0 = (last - c0)
    d0 = (d0 - ax * d0.dot(ax)).normalized()
    pn_ax = (pn - ax * pn.dot(ax)).normalized()
    end = []
    for k, sfac in enumerate((0.3, 0.55, 0.78)):
        dirv = d0.lerp(pn_ax, sfac).normalized()
        cc = a.lerp(b, 0.55 + 0.03 * k)
        end.append((surf_point(ctx, cc, dirv, rv), True))
    tang = (d0 - pn * d0.dot(pn)).normalized()
    end.append((ppos + tang * 5.6 + pn * 0.7, True))
    end.append((ppos + tang * 4.2 + pn * 0.5, True))
    return wire(ctx, name, route + end, "GND" if finger == "pollice" else "BTN")


# -------------------------------- varianti ----------------------------------
ESP_FOOT = grid(ESP.W_OUT, ESP.L_OUT, 5, 9, 0.0, ESP.CY) + [(s * ears_of(ESP)["xo"], ESP.EAR_Y + d)
                                          for s in (-1, 1) for d in (-7, 7)]
MPU_FOOT = grid(MPU.W_OUT, MPU.L_OUT, 5, 6, 0.0, MPU.CY) + [(s * ears_of(MPU)["xo"], MPU.EAR_Y + d)
                                                for s in (-1, 1) for d in (-7, 7)]
PAD_PINS = {"indice": 16, "medio": 17, "anulare": 18, "mignolo": 19}     # GPIO10-13
BUS = (("3V3", 1), ("GND", 22), ("SDA", 12), ("SCL", 15))


def pads_and_wires(ctx, F_esp=None, starts=None, fingers=("indice", "medio", "anulare", "mignolo"), via=None,
                   thumb_via=()):
    pads = {f: fingertip_pad(ctx, f) for f in fingers + ("pollice",)}
    for i, f in enumerate(fingers):
        st = starts[f] if starts else esp_pin_exit(F_esp, PAD_PINS[f], i)
        v = via(f, i) if via else ()
        pad_wire(ctx, "filo_" + f, st, f, pads[f], 0.0, v)
    st = starts["pollice"] if starts else esp_pin_exit(F_esp, 22, 5)
    pad_wire(ctx, "filo_pollice", st, "pollice", pads["pollice"], 0.0, thumb_via)
    return pads


def front_via(F, lane, ahead=1.5):
    return [(F @ Vector((-ESP.W_OUT / 2 - 3.5 - lane * 1.25, ESP.Y_OUT1 + ahead + lane * 1.2, -2.0)), False)]


MPU_KINDS = ("3V3", "GND", "SDA", "SCL", "INT")
OLED_KINDS = ("3V3", "GND", "SDA", "SCL")
BATT_KINDS = ("3V3", "GND")     # rosso = + batteria, nero = -


def mpu_link(ctx, esp="esp32", mpu="mpu6050", mid=()):
    """Cavo JST-PH 5 poli tra la porta MPU6050 del case ESP32 e la porta del case del sensore."""
    Wa, _ = ctx["ports"][(esp, "MPU6050")]
    Wb, _ = ctx["ports"][(mpu, "ESP32")]
    jst_cable(ctx, "cavo_mpu", Wa, Wb, MPU_KINDS, mid)


def oled_link(ctx, oled, esp="esp32"):
    """Cavetto dall'OLED sulla cornice alla porta OLED sul fianco del case."""
    Wp, _ = ctx["ports"][(esp, "OLED")]
    pins = oled_pins(oled)
    out = Wp.col[1].to_3d()
    path_for = []
    for i in range(4):
        path_for.append([(pins[i] + out * 3.0 + Vector((0, 0, 1.5)), True), (pins[i] + Vector((0, 0, 1.2)), True),
                         (pins[i], True)])
    n = 4
    pa = add_plug(ctx, "cavo_oled_spina", Wp, n, 2.0 * (n - 1) + 3.9)
    for i, k in enumerate(OLED_KINDS):
        pts = [(pa[i], True), (pa[i] + out * 4.5, True)] + path_for[i]
        wire(ctx, "cavo_oled_" + k, pts, k, r=0.45)


def battery_pod(ctx, name, F, exit_x=8.0):
    """Pod batteria (LiPo 502535 + modulo di carica) con cavo JST-PH 2 poli. Origine al centro del fondo."""
    c = ctx["coll"]
    e = empty(name, c, F)
    body = ESP.prism(name + "_guscio", ESP.rrect(38.0, 27.0, 6.0), 0.0, 7.5, c)
    body.parent = e
    set_mat(body, M["guscio"])
    top = ESP.prism(name + "_coperchio", ESP.rrect(36.0, 25.0, 5.0), 7.5, 9.0, c)
    top.parent = e
    set_mat(top, M["coperchio"])
    box_obj(name + "_usb", c, (9.4, 1.0, 3.4), (0, -13.6, 3.8), M["bocca"], e)
    box_obj(name + "_led", c, (1.6, 1.6, 0.4), (12.0, -8.0, 9.1), M["pixel"], e)
    return e, F @ Vector((exit_x, 13.5, 4.0)), F.col[1].to_3d()


def batt_link(ctx, pod_exit, pod_dir, path, esp="esp32"):
    Wp, _ = ctx["ports"][(esp, "BATT")]
    pb = add_plug(ctx, "cavo_batt_spina", Wp, 2, 5.9)
    yb = Wp.col[1].to_3d()
    for i, k in enumerate(BATT_KINDS):
        off = Wp.col[0].to_3d() * ((i - 0.5) * 1.1)
        pts = [(pod_exit + off, True), (pod_exit + pod_dir * 4.0 + off, True)]
        pts += [(q + off, f) for q, f in path]
        pts += [(pb[i] + yb * 5.0, True), (pb[i], True)]
        wire(ctx, "cavo_batt_" + k, pts, k, r=0.5)


def side_points(ctx, y, angles, off=2.5, cz=-4.0):
    """Punti sulla pelle attorno all'avambraccio/polso alla sezione y (angoli in gradi, 0 = X+, 90 = dorso)."""
    pts = []
    c = Vector((0.0, y, cz))
    for a in angles:
        d = Vector((math.cos(math.radians(a)), 0.0, math.sin(math.radians(a))))
        h = ctx["bvh_palmo"].ray_cast(c, d, 120)
        if h[0] is not None:
            pts.append((h[0] + d * off, True))
    return pts


def wrist_pod(ctx, y=-28.0):
    """Fascia elastica al polso con il pod batteria sul dorso."""
    band = closed_band(ctx, "fascia_batteria", Vector((0, y, -4)), Vector((1, 0, 0)), Vector((0, 0, 1)),
                       Vector((0, 1, 0)), ctx["bvh_palmo"], 18.0, 1.6, M["velcro"])
    P, _ = seat_frame(bvh_of([band]), (0, y, 0), (0, 1, 0), grid(38, 27, 5, 5), gap=0.2)
    return battery_pod(ctx, "pod_batteria", P)


def wires_to_oled(ctx, F, oled):
    pins = oled_pins(oled)
    for i, (k, pin) in enumerate(BUS):
        y = ESP.pin_y(pin)
        pts = [(F @ Vector((-(ESP.BOARD_W / 2 - 1.27), y, ESP.Z_PCB + ESP.PCB_T + 0.7)), True),
               (F @ Vector((-ESP.W_OUT / 2 - 1.0, y, ESP.Z_CABLE + 0.9)), True),
               (F @ Vector((-ESP.W_OUT / 2 - 1.6, y, ESP.Z_LID + 1.0)), True),
               (pins[i] + Vector((0, 0, 2.5)), True), (pins[i], True)]
        wire(ctx, "filo_oled_" + k, pts, k, r=0.45)


def sleeve(ctx, y0, length=230.0):
    bm = bmesh.new()
    rings = []
    steps = 24
    for j in range(steps + 1):
        y = y0 - length * j / steps
        row = []
        for i in range(64):
            th = 2 * math.pi * i / 64
            wob = 1.0 + 0.035 * math.sin(th * 5 + j * 0.9) + 0.02 * math.sin(th * 11 - j * 1.7)
            flare = 1.0 + 0.10 * max(0.0, 1 - j / 4)
            row.append(bm.verts.new((47 * flare * wob * math.cos(th), y, -6 + 38 * flare * wob * math.sin(th))))
        rings.append(row)
    for j in range(steps):
        for i in range(64):
            k = (i + 1) % 64
            bm.faces.new((rings[j][i], rings[j][k], rings[j + 1][k], rings[j + 1][i]))
    ob = mesh_from_bm("manica", bm, ctx["coll"], smooth=True)
    m = ob.modifiers.new("spessore", "SOLIDIFY")
    m.thickness = 2.5
    return set_mat(ob, M["manica"])


def add_hand(ctx, sleeve_y=-150.0):
    inst("mano", ctx["hand_me"], ctx["coll"], M["pelle"])
    for nm, me in ctx["nails"]:
        inst(nm, me, ctx["coll"], M["unghia"])
    sleeve(ctx, sleeve_y)


def esp_port_y(name):
    return next(p for p in ESP.jst_ports() if p["nome"] == name)["c"][1]


def right_side_path(F, z=-2.0):
    """Percorso lungo il fianco destro del case fino davanti alla porta BATT."""
    return [(F @ Vector((ESP.W_OUT / 2 + 5.0, ESP.Y_IN0 + 8.0, z)), False),
            (F @ Vector((ESP.W_OUT / 2 + 5.0, ESP.Y_OUT1 - 4.0, z)), False),
            (F @ Vector((ESP.W_OUT / 2 + 2.0, ESP.Y_OUT1 + 9.0, ESP.Z_JST + 1.0)), True)]


def variant_A(ctx):
    """Dorso + anello: ESP32 sul dorso con velcro, MPU6050 su un anello all'indice, pod batteria al polso."""
    add_hand(ctx)
    bvh = ctx["bvh"]
    F, _ = seat_frame(bvh, (0, 40, 0), (0, 1, 0), ESP_FOOT, gap=1.2)
    add_case(ctx, "esp", "esp32", F)
    strap_through_slots(ctx, "velcro_palmo", F, ears_of(ESP), F @ Vector((0, 0, -16)), ctx["bvh_palmo"],
                        ESP.STRAP_W)
    rg, Fr = ring(ctx, "anello_indice", "indice", 0, 0.62, width=12.0, thick=2.0, mat=M["coperchio"])
    rb = bvh_of([rg])
    a, b, r = ctx["skel"]["indice"][0]
    G, _ = seat_frame(rb, a.lerp(b, 0.62), b - a, grid(10, 10, 3, 3), gap=0.0, up=r @ Vector((0, 0, 1)),
                      ray_h=30)
    G = G @ Matrix.Translation((0, -MPU.CY, 0))
    add_case(ctx, "mpu", "mpu6050", G)
    oled = add_badge(ctx, F, esp_port_y("OLED"))
    oled_link(ctx, oled)
    mpu_link(ctx)
    pod, ex, d = wrist_pod(ctx, -24.0)
    batt_link(ctx, ex, d, right_side_path(F))
    pads_and_wires(ctx, F, via=lambda f, i: front_via(F, i, 2.0))
    return {"target": (0, 55, 0), "dist": 420,
            "dettaglio": (F @ Vector((-4.0, ESP.Y_OUT1 + 4.0, ESP.Z_JST)), (-0.55, 0.8, 0.55), 125)}


def variant_B(ctx):
    """Polso tipo orologio: ESP32 e OLED sul polso, batteria nel cinturino, MPU6050 sul dorso."""
    add_hand(ctx, -170.0)
    bvh = ctx["bvh"]
    F, _ = seat_frame(bvh, (0, -56, 0), (0, 1, 0), ESP_FOOT, gap=1.2)
    add_case(ctx, "esp", "esp32", F)
    strap = strap_through_slots(ctx, "velcro_polso", F, ears_of(ESP), F @ Vector((0, 0, -18)),
                                ctx["bvh_palmo"], ESP.STRAP_W)
    oled = add_badge(ctx, F, esp_port_y("OLED"))
    oled_link(ctx, oled)
    P, _ = seat_frame(bvh_of([strap, ctx["hand_ob"]]), F.translation, (0, 1, 0), grid(38, 27, 5, 5), gap=0.2,
                      up=(0, 0, -1), ray_h=90)
    pod, ex, d = battery_pod(ctx, "pod_batteria", P, exit_x=-8.0)
    y_side = F.translation.y + 12.0
    batt_link(ctx, ex, d, side_points(ctx, y_side, (-55, -15, 25, 60), 2.0)
              + [(F @ Vector((ESP.W_OUT / 2 + 2.0, ESP.Y_OUT1 + 9.0, ESP.Z_JST + 1.0)), True)])
    G, _ = seat_frame(bvh, (-17, 80, 0), (0, 1, 0), MPU_FOOT, gap=1.0)
    add_case(ctx, "mpu", "mpu6050", G)
    strap_through_slots(ctx, "velcro_dorso", G, ears_of(MPU), G @ Vector((0, 0, -14)), ctx["bvh_palmo"],
                        MPU.STRAP_W)
    mpu_link(ctx, mid=[Vector((-2.0, 10.0, 0.0)), Vector((-8.0, 30.0, 0.0)), Vector((-15.0, 48.0, 0.0))])
    pads_and_wires(ctx, F, via=lambda f, i: front_via(F, i, 10.0) + [
        (G @ Vector((-MPU.W_OUT / 2 - 14 - i * 1.2, 0, -2)), False)],
        thumb_via=[(Vector((-20.0, 8.0, 0.0)), False), (Vector((-30.0, 32.0, 0.0)), False)])
    return {"target": (0, 25, 0), "dist": 470}


def saddle(ctx, name, F0, outlines, slots, part, mat, min_t=2.5, extra_h=0.0, wings=()):
    """Sella conformata: profilo piatto sopra, sotto copia la forma della mano."""
    foot = []
    for pts in outlines:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        foot += [(x, y) for x, y in grid(max(xs) - min(xs), max(ys) - min(ys), 9, 9,
                                         (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2)]
    zs = []
    for x, y in foot:
        h = ctx["bvh"].ray_cast(F0 @ Vector((x, y, 90)), -F0.col[2].to_3d(), 200)
        if h[0] is not None:
            zs.append((F0.inverted() @ h[0]).z)
    z_top = max(zs) + min_t + extra_h
    z_bot = min(zs) - 3.0
    body = local_prism(name, outlines[0], z_bot, z_top, F0, ctx["coll"])
    for k, pts in enumerate(outlines[1:]):
        o = local_prism(name + "_p%d" % k, pts, z_bot, z_top, F0, ctx["coll"])
        bool_keep(body, o, "UNION")
        remove_ob(o)
    for k, (pts, zt) in enumerate(wings):
        o = local_prism(name + "_ala%d" % k, pts, z_bot, zt, F0, ctx["coll"])
        bool_keep(body, o, "UNION")
        remove_ob(o)
    for k, (cx, cy, w, l) in enumerate(slots):
        o = local_prism(name + "_asola%d" % k, ESP.rrect(w, l, w / 2 - 0.01, cx, cy), z_bot - 5, z_top + 5, F0,
                        ctx["coll"])
        bool_keep(body, o, "DIFFERENCE")
        remove_ob(o)
    bool_keep(body, part, "DIFFERENCE")
    return set_mat(body, mat), z_top


def variant_C(ctx):
    """Sella conformata: base morbida sul dorso, ESP32 sopra, MPU6050 sulla linguetta verso l'indice."""
    add_hand(ctx)
    bvh = ctx["bvh"]
    F0, _ = seat_frame(bvh, (0, 52, 0), (0, 1, 0), grid(40, 80), gap=0.0)
    F0 = F0 @ Matrix.Translation((0, 0, -20))
    body = ESP.rrect(42, 92, 9, 0, -10)
    wing = ESP.rrect(76, 28, 8, 0, -6)
    tab = ESP.rrect(30, 36, 8, -24, 48)
    sad, z_top = saddle(ctx, "sella", F0, [body, tab], [], ctx["pieces"]["palmo"], M["sella"])
    sad2, z_wing = saddle(ctx, "sella_ali", F0, [wing], [(-33.0, -6.0, 3.4, 21.0), (33.0, -6.0, 3.4, 21.0)],
                          ctx["pieces"]["palmo"], M["sella"], min_t=-3.0)
    bool_keep(sad, sad2, "UNION")
    remove_ob(sad2)
    F = F0 @ Matrix.Translation((0, -16.0, z_top))
    add_case(ctx, "esp", "esp32", F)
    G = F0 @ Matrix.Translation((-24.0, 52.0, z_top)) @ Matrix.Translation((0, -MPU.CY, 0))
    add_case(ctx, "mpu", "mpu6050", G)
    ear = {"xs": 33.0, "xo": 38.0, "y": -6.0, "top": z_wing}
    strap_through_slots(ctx, "fascia_palmo", F0, ear, F0 @ Vector((0, -6, 4)), ctx["bvh_palmo"], 20.0, thick=1.8)
    oled = add_badge(ctx, F, esp_port_y("OLED"))
    oled_link(ctx, oled)
    mpu_link(ctx)
    pod, ex, d = wrist_pod(ctx, -24.0)
    batt_link(ctx, ex, d, right_side_path(F, z=2.0))
    pads_and_wires(ctx, F, via=lambda f, i: front_via(F, i, 6.0))
    return {"target": (0, 55, 0), "dist": 420}


def variant_D(ctx):
    """Mezzo guanto / esoscheletro: placca dorsale, anelli e ditali stampati collegati da lamelle flessibili."""
    add_hand(ctx)
    c = ctx["coll"]
    region = local_prism("placca", ESP.rrect(60, 90, 14, 0, 46), 3.0, 60.0, Matrix(), c)
    plate = shell("placca", ctx, ctx["pieces"]["palmo"], region, 2.6, M["eso"], gap=0.3)
    rings, thimbles = {}, {}
    for f in ("indice", "medio", "anulare", "mignolo", "pollice"):
        rings[f] = ring(ctx, "anello_" + f, f, 0, 0.5, width=7.0, thick=2.0)
        thimbles[f] = thimble(ctx, "ditale_" + f, f)
    shells = [plate] + [r[0] for r in rings.values()] + list(thimbles.values())
    sb = bvh_of(shells)
    ctx["hug"] = bvh_of(shells + [ctx["hand_ob"]])
    F, _ = seat_frame(sb, (0, 40, 0), (0, 1, 0), grid(ESP.W_OUT, ESP.L_OUT, 5, 9, 0.0, ESP.CY), gap=0.4)
    add_case(ctx, "esp", "esp32", F, M["coperchio"])
    a, b, r = ctx["skel"]["indice"][0]
    G, _ = seat_frame(bvh_of([rings["indice"][0]]), a.lerp(b, 0.5), b - a, grid(8, 6, 3, 3), gap=0.0,
                      up=r @ Vector((0, 0, 1)), ray_h=30)
    G = G @ Matrix.Translation((0, -MPU.CY, 0))
    add_case(ctx, "mpu", "mpu6050", G)
    for f, (rg, Fr) in rings.items():
        segs = ctx["skel"][f]
        a, b, r = segs[0]
        dors = r @ Vector((0, 0, 1))
        rv = THUMB_R[0] if f == "pollice" else PHALANX_R[f][0]
        p_ring = Fr.translation + dors * (rv + 2.4)
        if f == "pollice":
            p0 = Vector((-26, 40, 0))
            pm = a + dors * (rv + 4)
        else:
            p0 = Vector((a.x * 0.85, 86, 0))
            pm = a + dors * (rv + 4.5)
        pts = [hug(q, ctx["hug"], 1.0) for q in (p0, p0.lerp(pm, 0.5), pm, pm.lerp(p_ring, 0.5), p_ring)]
        poly_curve("lamella_" + f, pts, 1.3, M["eso"], c)
    strap_through_slots(ctx, "velcro_palmo", F, ears_of(ESP), F @ Vector((0, 0, -16)),
                        bvh_of([ctx["pieces"]["palmo"], plate]), ESP.STRAP_W)
    oled = add_badge(ctx, F, esp_port_y("OLED"))
    oled_link(ctx, oled)
    mpu_link(ctx)
    pod, ex, d = wrist_pod(ctx, -24.0)
    batt_link(ctx, ex, d, right_side_path(F, z=2.0))
    pads_and_wires(ctx, F, via=lambda f, i: front_via(F, i, 2.0))
    return {"target": (0, 65, 0), "dist": 430}


def variant_E(ctx):
    """Avambraccio + batteria: modulo (ESP32 + LiPo) sull'avambraccio, cavo staccabile verso l'hub MPU sul dorso."""
    add_hand(ctx, -178.0)
    c = ctx["coll"]
    bvh = ctx["bvh"]
    F0, _ = seat_frame(bvh, (0, -105, 0), (0, 1, 0), grid(40, 100), gap=0.0)
    F0 = F0 @ Matrix.Translation((0, 0, -20))
    outline = ESP.rrect(44, 106, 11)
    shell_ob, z_top = saddle(ctx, "modulo", F0, [outline], [], ctx["pieces"]["palmo"], M["guscio"], min_t=13.0)
    z_wing = {}
    for k, y in enumerate((-30.0, 30.0)):
        wg, z_wing[k] = saddle(ctx, "modulo_ala%d" % k, F0, [ESP.rrect(70, 26, 7, 0, y)],
                               [(-30.5, y, 3.4, 21.0), (30.5, y, 3.4, 21.0)], ctx["pieces"]["palmo"], M["guscio"],
                               min_t=-4.0)
        bool_keep(shell_ob, wg, "UNION")
        remove_ob(wg)
    cav = local_prism("cavita", ESP.rrect(39, 101, 9), z_top - 12.5, z_top + 5, F0, c)
    bool_keep(shell_ob, cav, "DIFFERENCE")
    remove_ob(cav)
    T = F0 @ Matrix.Translation((0, 0, z_top))
    lid = local_prism("modulo_coperchio", outline, 0.0, 2.0, T, c)
    set_mat(lid, M["fumé"])
    e = empty("interno", c, T)
    box_obj("lipo_1200mAh", c, (34.0, 50.0, 6.0), (0, -20, -12.0 + 3.0), M["batteria"], e, bevel=1.0)
    box_obj("pcb_esp32", c, (28.0, 68.5, 1.6), (0, 8, -4.6), M["pcb"], e)
    box_obj("modulo_wroom", c, (18.0, 19.5, 3.0), (0, 30, -2.3), M["metallo"], e)
    box_obj("usb_c", c, (9.0, 7.3, 3.2), (-6, -23, -2.2), M["metallo"], e)
    box_obj("usb_c_2", c, (9.0, 7.3, 3.2), (6, -23, -2.2), M["metallo"], e)
    # JST-PH 2 poli interno tra LiPo e scheda (visibile dal coperchio fumé)
    Hb = T @ frame((9.0, -22.0, -3.8 + ESP.JST_H / 2), (0, -1, 0), (0, 0, 1))
    add_header(ctx, "jst_batteria", Hb, 5.9)
    pb = add_plug(ctx, "jst_batteria_spina", Hb, 2, 5.9)
    for i, k in enumerate(BATT_KINDS):
        wire(ctx, "batteria_" + k, [(pb[i], True), (pb[i] + Hb.col[1].to_3d() * 5, True),
                                   (T @ Vector((8.0 + i * 1.2, -40.0, -6.3)), True),
                                   (T @ Vector((8.0 + i * 1.2, -44.5, -8.0)), True)], k, r=0.5)
    oled = add_oled(ctx, "oled", T @ Matrix.Translation((0, 36.0, 2.0)))
    for k, y in enumerate((-30.0, 30.0)):
        ear = {"xs": 30.5, "xo": 35.0, "y": y, "top": z_wing[k]}
        strap_through_slots(ctx, "fascia_%d" % k, F0, ear, F0 @ Vector((0, y, 2)), ctx["bvh_palmo"], 20.0,
                            thick=1.8)
    G, _ = seat_frame(bvh, (-5, 66, 0), (0, 1, 0), MPU_FOOT, gap=1.0)
    add_case(ctx, "mpu", "mpu6050", G)
    strap_through_slots(ctx, "velcro_dorso", G, ears_of(MPU), G @ Vector((0, 0, -14)), ctx["bvh_palmo"],
                        MPU.STRAP_W)
    # cavo guainato dal modulo al nodo sul dorso; dal nodo: spina JST verso l'MPU e fili dei pad
    B, _ = seat_frame(bvh, (-5, 22, 0), (0, 1, 0), grid(10, 16, 3, 3), gap=0.3)
    nodo = empty("nodo_cavi", c, B)
    box_obj("nodo_cavi_corpo", c, (10.0, 16.0, 5.0), (0, 0, 2.5), M["calza"], nodo, bevel=1.5)
    start = T @ Vector((0, 53.5, -5.0))
    pts = [(start, True), (start + T.col[1].to_3d() * 6 - T.col[2].to_3d() * 3, False),
           (B @ Vector((0, -16.0, 0)), False), (B @ Vector((0, -8.0, 2.5)), True)]
    wire(ctx, "cavo_guainato", pts, "GND", r=2.2).data.materials[0] = M["calza"]
    Wm, _ = ctx["ports"][("mpu6050", "ESP32")]
    jst_pigtail(ctx, "cavo_mpu", Wm, MPU_KINDS,
                [(B @ Vector((0, 14.0, 0)), False), (B @ Vector((0, 8.5, 2.5)), True)])
    starts = {}
    for i, f in enumerate(("indice", "medio", "anulare", "mignolo", "pollice")):
        x = -4.0 + i * 2.0
        starts[f] = [(B @ Vector((x, 8.0, 2.0)), True), (B @ Vector((x * 1.6 - 6.0, 13.0, 0.5)), True),
                     (B @ Vector((-MPU.W_OUT / 2 - 5.0 - i * 1.3, 20.0, -2.0)), False)]
    starts["pollice"] = [(B @ Vector((-5.0, 2.0, 2.0)), True), (B @ Vector((-9.0, 2.0, 0.5)), True),
                         (B @ Vector((-16.0, 6.0, -2.0)), False)]
    pads_and_wires(ctx, starts=starts,
                   via=lambda f, i: [(G @ Vector((-MPU.W_OUT / 2 - 5.0 - i * 1.3, MPU.Y_OUT1 + 5 + i * 1.2,
                                                  -2.0)), False)])
    return {"target": (0, -10, 0), "dist": 520,
            "dettaglio": (G @ Vector((0.0, MPU.Y_OUT0 - 8.0, 2.0)), (-0.6, -0.65, 0.6), 120)}


VARIANTS = [
    ("A", "A \u00b7 Dorso + anello", variant_A),
    ("B", "B \u00b7 Polso orologio", variant_B),
    ("C", "C \u00b7 Sella conformata", variant_C),
    ("D", "D \u00b7 Esoscheletro", variant_D),
    ("E", "E \u00b7 Avambraccio + batteria", variant_E),
]
SPACING = 300.0


# --------------------------------- main -------------------------------------
SCENE_NAME = "Bozze Eous"


def prepare_scene():
    """Da terminale svuota tutto; in Blender aperto lavora in una scena separata senza toccare le altre."""
    if bpy.app.background:
        clear_all()
        return bpy.context.scene
    sc = bpy.data.scenes.get(SCENE_NAME)
    if sc:
        for ob in list(sc.objects):
            bpy.data.objects.remove(ob, do_unlink=True)
        for c in list(sc.collection.children_recursive):
            bpy.data.collections.remove(c)
    else:
        sc = bpy.data.scenes.new(SCENE_NAME)
    bpy.context.window.scene = sc
    return sc


def args():
    return sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def parent_all(coll, root):
    for ob in coll.objects:
        if ob is not root and ob.parent is None:
            ob.parent = root
            ob.matrix_parent_inverse = root.matrix_world.inverted()


def views_for(info):
    t = Vector(info["target"])
    d = info["dist"]
    return {"3q": ((-0.62, -0.55, 0.62), d), "fronte": ((0.35, 1.0, 0.65), d * 0.95),
            "dorso": ((0.0, -0.35, 1.0), d * 0.95), "lato": ((-1.0, 0.15, 0.25), d * 0.9)}, t


def main():
    a = args()
    only = None
    for x in a:
        if x.startswith("--only="):
            only = x.split("=", 1)[1].split(",")
    scene = prepare_scene()
    setup_units(scene)
    setup_world(scene)
    make_materials()
    luci = new_collection("luci")
    add_lights(luci)

    lib_coll = new_collection("libreria")
    lib = build_library(lib_coll)
    hand_coll = new_collection("mano_base")
    hand, skel, pieces = build_hand(hand_coll)
    set_mat(hand, M["pelle"])
    bvh = bvh_of([hand])
    bvh_palm = bvh_of([pieces["palmo"]])
    nails = build_nails(skel, bvh, hand_coll, M["unghia"])
    zmin = min(v.co.z for v in hand.data.vertices)
    floor = add_floor(luci, zmin - 0.3)

    infos = {}
    for idx, (key, title, fn) in enumerate(VARIANTS):
        if only and key not in only:
            continue
        coll = new_collection("variante_" + key)
        ctx = {"coll": coll, "lib": lib, "hand_me": hand.data, "hand_ob": hand, "skel": skel, "pieces": pieces,
               "bvh": bvh, "hug": bvh, "bvh_palmo": bvh_palm, "nails": [(n.name, n.data) for n in nails]}
        print("Costruisco", title)
        info = fn(ctx)
        root = empty("radice_" + key, coll)
        parent_all(coll, root)
        root.location.x = idx * SPACING
        info["x"] = idx * SPACING
        info["title"] = title
        info["coll"] = coll
        infos[key] = info
        lab = text_obj("etichetta_" + key, title, coll, 15.0, M["etichetta"], root,
                       Matrix.Translation((0, 238, zmin + 0.2)))
        lab.hide_render = True
    # le mani e le parti di partenza servono solo come sorgente
    for c in (lib_coll, hand_coll):
        lc = bpy.context.view_layer.layer_collection.children.get(c.name)
        if lc:
            lc.exclude = True
    scene["varianti"] = list(infos)

    cams = new_collection("camere")
    still = "--still" in a
    video = "--video" in a
    preview = "--preview" in a
    if still or video or "--confronto" in a:
        os.makedirs(OUT_DIR, exist_ok=True)
    for key, info in infos.items():
        views, t = views_for(info)
        t = t + Vector((info["x"], 0, 0))
        for vn, (d, dist) in views.items():
            cam = add_camera(cams, "cam_%s_%s" % (key, vn), t, d, dist, lens=50)
            if preview and vn in ("3q", "fronte"):
                setup_render(scene, samples=24, res=(960, 600))
                for k2, i2 in infos.items():
                    i2["coll"].hide_render = k2 != key
                render_still(scene, cam, os.path.join("/tmp/opencode/bozze", "prev_%s_%s.png" % (key, vn)))
            if still:
                setup_render(scene, samples=160, res=(1600, 1000))
                for k2, i2 in infos.items():
                    i2["coll"].hide_render = k2 != key
                render_still(scene, cam, os.path.join(OUT_DIR, "bozza_%s_%s.png" % (key, vn)))
        if "dettaglio" in info:
            tgt, d, dist = info["dettaglio"]
            cam = add_camera(cams, "cam_%s_dettaglio_jst" % key, tgt + Vector((info["x"], 0, 0)), d, dist, lens=50)
            if still:
                for k2, i2 in infos.items():
                    i2["coll"].hide_render = k2 != key
                render_still(scene, cam, os.path.join(OUT_DIR, "bozza_%s_dettaglio_jst.png" % key))
    # confronto
    if infos:
        xs = [i["x"] for i in infos.values()]
        mid = Vector(((min(xs) + max(xs)) / 2, 40, 0))
        span = max(xs) - min(xs) + 215.0
        mid.y = 30.0
        cam = add_camera(cams, "cam_confronto", mid, (0.0, -0.42, 1.0), span / 2 / math.tan(math.radians(19.0)),
                         lens=50)
        for i in infos.values():
            i["coll"].hide_render = False
        for ob in bpy.data.objects:
            if ob.name.startswith("etichetta_"):
                ob.hide_render = False
        if still or "--confronto" in a:
            setup_render(scene, samples=200, res=(2400, 1000))
            render_still(scene, cam, os.path.join(OUT_DIR, "bozze_confronto.png"))
        for ob in bpy.data.objects:
            if ob.name.startswith("etichetta_"):
                ob.hide_render = True
        scene.camera = cam
    if video:
        for key, info in infos.items():
            turntable(scene, cams, key, info, infos)
    if "--save" in a:
        os.makedirs(OUT_DIR, exist_ok=True)
        for i in infos.values():
            i["coll"].hide_render = False
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT_DIR, "bozze_mano.blend"), compress=True)


def turntable(scene, cams, key, info, infos, frames=120):
    t = Vector(info["target"]) + Vector((info["x"], 0, 0))
    rig = empty("giostra_" + key, cams, Matrix.Translation(t))
    d = Vector((-0.62, -0.55, 0.55)).normalized()
    cam = add_camera(cams, "cam_giostra_" + key, t, d, info["dist"] * 1.05, lens=50)
    cam.parent = rig
    cam.matrix_parent_inverse = rig.matrix_world.inverted()
    bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
    rig.rotation_euler = (0, 0, 0)
    rig.keyframe_insert("rotation_euler", index=2, frame=1)
    rig.rotation_euler = (0, 0, 2 * math.pi)
    rig.keyframe_insert("rotation_euler", index=2, frame=frames + 1)
    for fc in getattr(rig.animation_data.action, "fcurves", []):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    _linear(rig)
    for k2, i2 in infos.items():
        i2["coll"].hide_render = k2 != key
    setup_render(scene, samples=40, res=(1280, 800))
    scene.render.use_persistent_data = True
    scene.camera = cam
    scene.frame_start, scene.frame_end = 1, frames
    scene.render.fps = 30
    fdir = os.path.join("/tmp/opencode/bozze", "frames_" + key)
    os.makedirs(fdir, exist_ok=True)
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = os.path.join(fdir, "f_")
    bpy.ops.render.render(animation=True, scene=scene.name)
    out = os.path.join(OUT_DIR, "giro_%s.mp4" % key)
    os.system('ffmpeg -loglevel error -y -framerate 30 -i "%s/f_%%04d.png" -c:v libx264 -pix_fmt yuv420p '
              '-crf 20 -movflags +faststart "%s"' % (fdir, out))
    print("Video:", out)


def _linear(ob):
    ad = ob.animation_data
    if not ad or not ad.action:
        return
    act = ad.action
    curves = list(getattr(act, "fcurves", []) or [])
    for layer in getattr(act, "layers", []) or []:
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", []) or []:
                curves += list(bag.fcurves)
    for fc in curves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


if __name__ == "__main__":
    main()
