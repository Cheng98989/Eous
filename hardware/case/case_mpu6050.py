"""Case stampabile per il modulo MPU6050 del progetto Eous, da fissare vicino
alla nocca dell'indice con un velcro.

Uso: in Blender apri questo file nell'editor Scripting e premi "Esegui",
oppure da terminale:  blender --python case_mpu6050.py
Tutte le misure sono in millimetri. Modifica i parametri e riesegui.
Con EXPORT = True scrive gli STL in ./export/, già orientati per la stampa.
Per vederlo accanto al case dell'ESP32 esegui prima case.py e poi questo file.

Sistema di riferimento (vista dall'alto):
  X = lato lungo del modulo, Y = lato corto (connettore a Y-), Z = altezza
"""
import math
import os

import bmesh
import bpy
from mathutils import Matrix, Vector

# ============================== PARAMETRI ===================================
# --- Modulo ---
BOARD_W = 20.0        # lato lungo (X)
BOARD_L = 15.0        # lato corto (Y)
BOARD_H = 3.0         # dal fondo del PCB al componente più alto
PCB_T = 1.6
PIN_BELOW = 1.0       # saldature che sporgono sotto il modulo

# --- Connettore JST-PH a pannello verso l'ESP32 (VCC, GND, SDA, SCL, INT; AD0 a GND sul modulo) ---
# Ogni porta: (nome, pin, parete, posizione lungo la parete; None = centro del vano)
JST_PORTS = [("ESP32", 5, "Y-", 0.0)]
BAY_L = 9.5               # vano tra la fila di pin del modulo e l'header (0 = nessun vano)
JST_PITCH = 2.0
JST_W_EXTRA = 3.9
JST_H = 4.8
JST_D = 7.6
JST_PIN_CUT = 1.5
JST_CLR = 0.15

# --- Uscita cavi diretta (alternativa al JST): aperta in alto, sul lato dei pin (Y-) ---
CABLE_X = 0.0
CABLE_W = 0.0             # 19.5 = tutta la fila di pin; 0 = nessuna uscita

# --- Appoggi sotto il modulo (lontani dalla fila di pin a Y-) ---
PADS = [(-8.5, -2.0), (8.5, -2.0), (-8.5, 5.0), (8.5, 5.0)]
PAD_SIZE = 2.0

# --- Asole per il velcro (una per lato corto) ---
STRAP_W = 10.0
STRAP_T = 2.0
SLOT_CLR = 0.5
EAR_Y = 0.0
EAR_T = 3.0
EAR_GAP = 1.2
EAR_MARGIN = 2.5

# --- Stampa ---
WALL = 2.2
FLOOR = 1.6
LID_T = 1.6
CORNER_R = 3.0
CLR = 0.3             # gioco modulo-case per lato
LID_CLR = 0.2
PIN_GAP = 0.3
TOP_GAP = 2.6         # spazio sopra i componenti per i fili saldati e per l'header JST
PRESS_GAP = 0.1       # i bordi del coperchio arrivano a 0.1 mm dal PCB e lo tengono fermo

# --- Incastro del coperchio ---
SKIRT_T = 1.2
SKIRT_Y0 = -4.0       # i bordi laterali iniziano qui, per non toccare la fila di pin
SNAP_D = 0.4
GROOVE_D = 0.5
SNAP_LEN = 8.0

# --- Vista ed esportazione ---
NAME = "case_mpu6050"
CLEAR_SCENE = False   # False = lascia in scena il case dell'ESP32
OFFSET_X = 50.0       # posizione nella scena (non influisce sugli STL)
EXPLODE = 12.0
SHOW_BOARD = True
EXPORT = False
EXPORT_DIR = None
# ============================================================================

W_IN = BOARD_W + 2 * CLR
Y_IN0 = -(BOARD_L / 2 + CLR) - BAY_L         # parete interna lato connettore
Y_IN1 = BOARD_L / 2 + CLR
Y_OUT0, Y_OUT1 = Y_IN0 - WALL, Y_IN1 + WALL
CY = (Y_IN0 + Y_IN1) / 2
L_IN = Y_IN1 - Y_IN0
W_OUT, L_OUT = W_IN + 2 * WALL, L_IN + 2 * WALL
Z_PCB = FLOOR + PIN_BELOW + PIN_GAP
Z_TOP = Z_PCB + BOARD_H + TOP_GAP
Z_LID = Z_TOP + LID_T
SKIRT_H = Z_TOP - (Z_PCB + PCB_T + PRESS_GAP)
SKIRT_Y1 = Y_IN1 - LID_CLR - 1.0
SNAP_Y = (SKIRT_Y0 + SKIRT_Y1) / 2
Z_JST = FLOOR + JST_PIN_CUT + 0.3


def jst_width(n):
    return JST_PITCH * (n - 1) + JST_W_EXTRA


_OUT = {"Y+": (0.0, 1.0), "Y-": (0.0, -1.0), "X-": (-1.0, 0.0), "X+": (1.0, 0.0)}


def jst_ports():
    """Porte JST: parete, centro della faccia esterna (x, y), larghezza dell'header."""
    bay_c = (Y_IN0 - (BOARD_L / 2 + CLR)) / 2
    out = []
    for name, n, wall, pos in JST_PORTS:
        if wall in ("Y+", "Y-"):
            c = (pos or 0.0, Y_OUT1 if wall == "Y+" else Y_OUT0)
        else:
            c = ((-1 if wall == "X-" else 1) * W_OUT / 2, bay_c if pos is None else pos)
        out.append({"nome": name, "n": n, "parete": wall, "A": jst_width(n), "c": c})
    return out


def port_matrix(p):
    """Sistema di riferimento della porta: origine al centro della faccia esterna, Y verso l'esterno."""
    o = _OUT[p["parete"]]
    y = Vector((o[0], o[1], 0.0))
    z = Vector((0.0, 0.0, 1.0))
    m = Matrix((y.cross(z), y, z)).transposed().to_4x4()
    m.translation = (p["c"][0], p["c"][1], Z_JST + JST_H / 2)
    return m


def port_xy(p, u, d):
    """Punto della porta: u lungo la parete, d verso l'interno dalla faccia esterna."""
    o = _OUT[p["parete"]]
    return p["c"][0] + o[1] * u - o[0] * d, p["c"][1] - o[0] * u - o[1] * d


def port_ranges(side):
    """Intervalli in Y occupati dalle porte sui lati lunghi (side -1 = X-, 1 = X+)."""
    wall = "X-" if side < 0 else "X+"
    return [(p["c"][1] - p["A"] / 2 - JST_CLR - 0.3, p["c"][1] + p["A"] / 2 + JST_CLR + 0.3)
            for p in jst_ports() if p["parete"] == wall]




# ------------------------------- geometria ----------------------------------
def rrect(w, l, r=0.0, cx=0.0, cy=0.0, seg=8):
    hw, hl = w / 2, l / 2
    if r <= 0:
        return [(cx - hw, cy - hl), (cx + hw, cy - hl), (cx + hw, cy + hl), (cx - hw, cy + hl)]
    r = min(r, hw * 0.999, hl * 0.999)
    pts = []
    for ccx, ccy, a0 in ((cx + hw - r, cy - hl + r, -90), (cx + hw - r, cy + hl - r, 0),
                         (cx - hw + r, cy + hl - r, 90), (cx - hw + r, cy - hl + r, 180)):
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((ccx + r * math.cos(a), ccy + r * math.sin(a)))
    return pts


def circle(d, cx=0.0, cy=0.0, seg=48):
    return [(cx + d / 2 * math.cos(2 * math.pi * i / seg), cy + d / 2 * math.sin(2 * math.pi * i / seg))
            for i in range(seg)]


def prism(name, pts, a0, a1, coll, xz=False):
    """Estrude un profilo chiuso. xz=False: pts=(x,y), da z=a0 a z=a1.
    xz=True: pts=(x,z), da y=a0 a y=a1."""
    bm = bmesh.new()

    def v(p, a):
        return bm.verts.new((p[0], a, p[1]) if xz else (p[0], p[1], a))

    bot = [v(p, a0) for p in pts]
    top = [v(p, a1) for p in pts]
    bm.faces.new(list(reversed(bot)))
    bm.faces.new(top)
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((bot[i], bot[j], top[j], top[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def box(name, x0, x1, y0, y1, z0, z1, coll, r=0.0):
    return prism(name, rrect(x1 - x0, y1 - y0, r, (x0 + x1) / 2, (y0 + y1) / 2), z0, z1, coll)


def _solver():
    ids = [e.identifier for e in bpy.types.BooleanModifier.bl_rna.properties["solver"].enum_items]
    return "EXACT" if "EXACT" in ids else ids[0]


def apply_modifiers(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    old = ob.data
    ob.modifiers.clear()
    ob.data = me
    bpy.data.meshes.remove(old)


def boolean(target, tools, op):
    for t in tools:
        m = target.modifiers.new("bool", "BOOLEAN")
        m.operation = op
        m.solver = _solver()
        m.object = t
        apply_modifiers(target)
        me = t.data
        bpy.data.objects.remove(t)
        bpy.data.meshes.remove(me)


def port_box(name, p, u0, u1, d0, d1, z0, z1, coll):
    xs, ys = zip(*[port_xy(p, u, d) for u in (u0, u1) for d in (d0, d1)])
    return box(name, min(xs), max(xs), min(ys), max(ys), z0, z1, coll)


def triangle_xz(face_x, outward, depth, zc, y0, y1, name, coll, overlap=0.3):
    """Prisma triangolare a 45° (dentino o scanalatura) che sporge da una faccia verticale x=face_x."""
    s = outward
    h = depth + overlap
    pts = [(face_x - s * overlap, zc - h), (face_x + s * depth, zc), (face_x - s * overlap, zc + h)]
    return prism(name, pts, y0, y1, coll, xz=True)


# --------------------------------- parti ------------------------------------
def build_base(coll):
    base = prism(NAME + "_base", rrect(W_OUT, L_OUT, CORNER_R, 0.0, CY), 0.0, Z_TOP, coll)
    adds, cuts = [], []

    sw, sl = STRAP_T + 2 * SLOT_CLR, STRAP_W + 2 * SLOT_CLR
    ext = EAR_GAP + sw + EAR_MARGIN
    for s in (-1, 1):
        x_in, x_out = s * (W_OUT / 2 - 1.0), s * (W_OUT / 2 + ext)
        adds.append(box("ear", min(x_in, x_out), max(x_in, x_out),
                        EAR_Y - sl / 2 - EAR_MARGIN, EAR_Y + sl / 2 + EAR_MARGIN, 0.0, EAR_T, coll, r=2.0))
        xs = s * (W_OUT / 2 + EAR_GAP + sw / 2)
        cuts.append(box("slot", xs - sw / 2, xs + sw / 2, EAR_Y - sl / 2, EAR_Y + sl / 2,
                        -1.0, EAR_T + 1.0, coll, r=min(sw / 2 - 0.01, 1.0)))
    boolean(base, adds, "UNION")

    cuts.append(prism("cavity", rrect(W_IN, L_IN, max(CORNER_R - WALL, 0.5), 0.0, CY), FLOOR, Z_TOP + 1.0,
                      coll))
    boolean(base, cuts, "DIFFERENCE")

    adds = [box("pad", x - PAD_SIZE / 2, x + PAD_SIZE / 2, y - PAD_SIZE / 2, y + PAD_SIZE / 2,
                FLOOR - 0.5, Z_PCB, coll) for x, y in PADS]
    if BAY_L > 0:
        y0 = -(BOARD_L / 2 + CLR)
        for x in (-9.7, 9.7):
            adds.append(box("battuta_modulo", x - 0.4, x + 0.4, y0 - 1.2, y0, FLOOR - 0.5, Z_PCB + PCB_T + 0.8,
                            coll))
    for p in jst_ports():
        a = p["A"] / 2
        adds.append(port_box("appoggio_jst", p, -a, a, WALL - 0.5, WALL + 2.5, FLOOR - 0.5, Z_JST - JST_CLR,
                             coll))
        for u in (-a + 0.5, a - 0.5):
            adds.append(port_box("battuta_jst", p, u - 0.5, u + 0.5, JST_D + JST_CLR, JST_D + JST_CLR + 1.0,
                                 FLOOR - 0.5, Z_JST + JST_H - 0.8, coll))
    boolean(base, adds, "UNION")

    cuts = []
    for p in jst_ports():
        a = p["A"] / 2 + JST_CLR
        cuts.append(port_box("sede_jst", p, -a, a, -1.0, WALL + 0.5, Z_JST - JST_CLR, Z_JST + JST_H + JST_CLR,
                             coll))
    if CABLE_W > 0:
        cuts.append(box("cable", CABLE_X - CABLE_W / 2, CABLE_X + CABLE_W / 2, Y_OUT0 - 1.0, Y_IN0 + 0.5,
                        Z_PCB + PCB_T, Z_TOP + 1.0, coll))
    zc = Z_TOP - SKIRT_H / 2
    for s in (-1, 1):
        cuts.append(triangle_xz(s * W_IN / 2, s, GROOVE_D, zc, SNAP_Y - SNAP_LEN / 2 - 1.0,
                                SNAP_Y + SNAP_LEN / 2 + 1.0, "groove", coll))
    boolean(base, cuts, "DIFFERENCE")
    return base


def build_lid(coll):
    lid = prism(NAME + "_coperchio", rrect(W_OUT, L_OUT, CORNER_R, 0.0, CY), Z_TOP, Z_LID, coll)
    xs, ys = W_IN / 2 - LID_CLR, Y_IN1 - LID_CLR
    z0, z1 = Z_TOP - SKIRT_H, Z_TOP + 0.5
    adds = []
    for s in (-1, 1):
        a, b = s * (xs - SKIRT_T), s * xs
        adds.append(box("skirt", min(a, b), max(a, b), SKIRT_Y0, SKIRT_Y1, z0, z1, coll))
        adds.append(triangle_xz(s * xs, s, SNAP_D, Z_TOP - SKIRT_H / 2, SNAP_Y - SNAP_LEN / 2,
                                SNAP_Y + SNAP_LEN / 2, "snap", coll))
    adds.append(box("skirt", -xs + 1.0, xs - 1.0, ys - SKIRT_T, ys, z0, z1, coll))
    for p in jst_ports():
        a = p["A"] / 2 - 0.6
        adds.append(port_box("ferma_jst", p, -a, a, WALL + 0.8, JST_D - 0.8, Z_JST + JST_H + JST_CLR,
                             Z_TOP + 0.5, coll))
    boolean(lid, adds, "UNION")
    return lid


def build_board(coll):
    """Sagoma semplificata del modulo, solo per controllo visivo."""
    zt = Z_PCB + PCB_T
    obs = [box("rif_mpu_pcb", -BOARD_W / 2, BOARD_W / 2, -BOARD_L / 2, BOARD_L / 2, Z_PCB, zt, coll),
           box("rif_mpu_chip", -2.0, 2.0, -2.0, 2.0, zt, Z_PCB + BOARD_H, coll),
           box("rif_mpu_pin", -BOARD_W / 2 + 0.5, BOARD_W / 2 - 0.5, -BOARD_L / 2 + 0.6, -BOARD_L / 2 + 1.9,
               Z_PCB - PIN_BELOW, zt + 0.8, coll)]
    for p in jst_ports():
        a = p["A"] / 2
        obs.append(port_box("rif_jst_" + p["nome"], p, -a, a, 0.0, JST_D, Z_JST, Z_JST + JST_H, coll))
    return obs


# --------------------------------- scena ------------------------------------
def material(name, rgba):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.diffuse_color = rgba
    if m.node_tree:
        bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf:
            bsdf.inputs[0].default_value = rgba
    return m


def setup_scene():
    sc = bpy.context.scene
    if CLEAR_SCENE:
        for ob in list(bpy.data.objects):
            bpy.data.objects.remove(ob, do_unlink=True)
        for c in list(bpy.data.collections):
            bpy.data.collections.remove(c)
        for blocks in (bpy.data.meshes, bpy.data.cameras, bpy.data.lights):
            for b in list(blocks):
                if b.users == 0:
                    blocks.remove(b)
    us = sc.unit_settings
    us.system = "METRIC"
    us.scale_length = 0.001
    us.length_unit = "MILLIMETERS"
    screen = bpy.context.screen
    if screen:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                for sp in area.spaces:
                    if sp.type == "VIEW_3D":
                        sp.clip_start, sp.clip_end = 0.1, 10000.0


def fresh_collection(name):
    coll = bpy.data.collections.get(name)
    if coll:
        for ob in list(coll.objects):
            bpy.data.objects.remove(ob, do_unlink=True)
    else:
        coll = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(coll)
    return coll


# -------------------------------- verifica ----------------------------------
def check(ob, flip=False):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    if flip:
        bmesh.ops.transform(bm, matrix=Matrix.Rotation(math.pi, 4, "X"), verts=bm.verts)
    nonman = sum(1 for e in bm.edges if not e.is_manifold)
    before = [f.normal.copy() for f in bm.faces]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    flipped = sum(1 for f, n in zip(bm.faces, before) if f.normal.dot(n) < 0)
    # isole (parti separate)
    seen, shells = set(), 0
    for v in bm.verts:
        if v.index in seen:
            continue
        shells += 1
        stack = [v]
        while stack:
            u = stack.pop()
            if u.index in seen:
                continue
            seen.add(u.index)
            stack.extend(e.other_vert(u) for e in u.link_edges)
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    zs = [v.co.z for v in bm.verts]
    zmin = min(zs)
    # facce rivolte verso il basso oltre 45° e non sul piatto: ponti/sbalzi
    over = {}
    for f in bm.faces:
        if f.normal.z < -0.72 and f.calc_center_median().z > zmin + 0.01:
            k = round(f.calc_center_median().z - zmin, 2)
            fx = [v.co.x for v in f.verts]
            fy = [v.co.y for v in f.verts]
            b = over.setdefault(k, [1e9, -1e9, 1e9, -1e9])
            b[0], b[1] = min(b[0], *fx), max(b[1], *fx)
            b[2], b[3] = min(b[2], *fy), max(b[3], *fy)
    res = {
        "nome": ob.name,
        "manifold": nonman == 0,
        "spigoli_non_manifold": nonman,
        "normali_invertite": flipped,
        "parti_separate": shells,
        "volume_mm3": round(bm.calc_volume(signed=True), 1),
        "dimensioni_mm": (round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2), round(max(zs) - zmin, 2)),
        "sotto_sbalzi_stampa": {z: (round(b[1] - b[0], 1), round(b[3] - b[2], 1)) for z, b in sorted(over.items())},
    }
    bm.free()
    return res


# -------------------------------- export ------------------------------------
def export_dir():
    if EXPORT_DIR:
        return EXPORT_DIR
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if os.path.isfile(os.path.abspath(__file__)):
            return os.path.join(here, "export")
    except NameError:
        pass
    for t in bpy.data.texts:
        if t.filepath and os.path.basename(t.filepath) == os.path.basename(globals().get("__file__", "case_mpu6050.py")):
            return os.path.join(os.path.dirname(bpy.path.abspath(t.filepath)), "export")
    return bpy.path.abspath("//export")


def export_stl(parts):
    out = export_dir()
    os.makedirs(out, exist_ok=True)
    vl = bpy.context.view_layer
    for ob, flip in parts:
        me = ob.data.copy()
        if flip:
            me.transform(Matrix.Rotation(math.pi, 4, "X"))
        xs = [v.co.x for v in me.vertices]
        ys = [v.co.y for v in me.vertices]
        zmin = min(v.co.z for v in me.vertices)
        me.transform(Matrix.Translation((-(min(xs) + max(xs)) / 2, -(min(ys) + max(ys)) / 2, -zmin)))
        tmp = bpy.data.objects.new(ob.name + "_stampa", me)
        bpy.context.scene.collection.objects.link(tmp)
        for o in vl.objects:
            o.select_set(False)
        tmp.select_set(True)
        vl.objects.active = tmp
        path = os.path.join(out, ob.name + ".stl")
        bpy.ops.wm.stl_export(filepath=path, export_selected_objects=True, global_scale=1.0,
                              ascii_format=False, apply_modifiers=True)
        bpy.data.objects.remove(tmp)
        bpy.data.meshes.remove(me)
        print("Esportato:", path)


# --------------------------------- main -------------------------------------
def main():
    setup_scene()
    coll = fresh_collection(NAME)
    base = build_base(coll)
    lid = build_lid(coll)
    base.data.materials.append(material("case_base", (0.15, 0.45, 0.85, 1.0)))
    lid.data.materials.append(material("case_coperchio", (0.95, 0.55, 0.15, 1.0)))
    base.location.x = lid.location.x = OFFSET_X
    lid.location.z = EXPLODE

    rif = fresh_collection(NAME + "_rif")
    if SHOW_BOARD:
        for ob in build_board(rif):
            ob.data.materials.append(material("rif_scheda", (0.1, 0.1, 0.1, 1.0)))
            ob.location.x = OFFSET_X

    results = [check(base), check(lid, flip=True)]
    print("Esterno (senza linguette): %.1f x %.1f x %.1f mm" % (W_OUT, L_OUT, Z_LID))
    for r in results:
        print(r)
    if EXPORT:
        export_stl([(base, False), (lid, True)])
    return results


if __name__ == "__main__":
    main()
