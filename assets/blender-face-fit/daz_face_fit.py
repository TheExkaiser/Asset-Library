bl_info = {
    "name": "DAZ Face Fit",
    "author": "",
    "version": (0, 7, 1),
    "blender": (4, 5, 0),
    "location": "View3D > Sidebar > Face Fit",
    "category": "Mesh",
}

import json
import math

import blf
import bpy
import numpy as np
from bpy_extras import view3d_utils
from bpy_extras.io_utils import ExportHelper, ImportHelper
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import intersect_line_plane

CENTER = ["glabella", "nose_bridge", "nose_tip", "nose_base",
          "lip_top", "lip_middle", "lip_bottom", "chin"]
PAIRED = ["eye_inner", "eye_outer", "brow_peak", "nostril",
          "mouth_corner", "jaw_angle", "ear_top", "ear_bottom", "tragus",
          "eye_top", "eye_bottom", "brow_inner", "brow_mid",
          "brow_outer", "lip_peak", "lip_upper_side", "lip_lower_side"]

# L = character's left side
NAMES = {
    "MODEL": CENTER + [f"{n}_{s}" for n in PAIRED for s in "LR"],
    "FRONT": CENTER + [f"{n}_{s}" for n in PAIRED for s in "LR"],
    "PROFILE": CENTER + [f"{n}_L" for n in PAIRED],
}
INFO = {
    "glabella": ("Gładzizna", "czoło, między brwiami"),
    "nose_bridge": ("Nasada nosa", "najgłębszy punkt między oczami"),
    "nose_tip": ("Czubek nosa", "najbardziej wysunięty punkt"),
    "nose_base": ("Podstawa nosa", "gdzie nos łączy się z górną wargą"),
    "lip_top": ("Górna warga", "góra czerwieni wargowej, na środku"),
    "lip_middle": ("Linia ust", "styk warg, na środku"),
    "lip_bottom": ("Dolna warga", "dół czerwieni wargowej, na środku"),
    "chin": ("Broda", "sam dół podbródka, na środku"),
    "eye_inner": ("Oko: kącik wewnętrzny", "od strony nosa"),
    "eye_outer": ("Oko: kącik zewnętrzny", "od strony skroni"),
    "brow_peak": ("Brew: szczyt łuku", "najwyższy punkt brwi"),
    "nostril": ("Skrzydełko nosa", "najszerszy punkt nozdrza"),
    "mouth_corner": ("Kącik ust", "styk warg z boku"),
    "jaw_angle": ("Kąt żuchwy", "załamanie szczęki pod uchem"),
    "ear_top": ("Ucho: góra", "najwyższy punkt małżowiny"),
    "ear_bottom": ("Ucho: dół", "dół płatka"),
    "tragus": ("Ucho: skrawek", "mała chrząstka przed kanałem"),
    "eye_top": ("Oko: góra", "środek górnej powieki"),
    "eye_bottom": ("Oko: dół", "środek dolnej powieki"),
    "brow_inner": ("Brew: początek", "koniec od strony nosa"),
    "brow_mid": ("Brew: środek", "między początkiem a szczytem"),
    "brow_outer": ("Brew: koniec", "koniec od strony skroni"),
    "lip_peak": ("Łuk Kupidyna", "szczyt górnej wargi"),
    "lip_upper_side": ("Górna warga: bok", "krawędź między łukiem a kącikiem"),
    "lip_lower_side": ("Dolna warga: bok", "krawędź między środkiem a kącikiem"),
}
TITLES = {"MODEL": "Model", "FRONT": "Front reference",
          "PROFILE": "Left reference"}


def visible_names(context, mode):
    side = context.scene.face_fit.front_side
    if mode != "FRONT" or side == "BOTH":
        return NAMES[mode]
    other = "_R" if side == "L" else "_L"
    return [n for n in NAMES[mode] if not n.endswith(other)]


def label(name):
    if name[-2:] in ("_L", "_R"):
        side = "lewa" if name[-1] == "L" else "prawa"
        title, hint = INFO[name[:-2]]
        return f"{title} ({side} postaci)", hint
    return INFO[name]


def draw_hint(op, area):
    if bpy.context.area != area:
        return
    names = op.names
    title, hint = label(names[op.index])
    lines = [
        (f"{TITLES[op.mode]}  {op.index + 1}/{len(names)}", 14),
        (title, 26),
        (hint, 16),
        ("LPM: postaw | S: pomiń | Backspace: cofnij | Esc: koniec", 13),
    ]
    y = 110
    for text, size in lines:
        blf.size(0, size)
        blf.color(0, 1.0, 0.85, 0.2, 1.0)
        blf.position(0, 60, y, 0)
        blf.draw(0, text)
        y -= size + 8


MODEL_KEY = "ff_model"
PHOTO_KEY = "ff_points"


def mixed_coords(obj):
    """Vertex positions with active shape keys, without modifiers or pose."""
    mesh = obj.data
    if not mesh.shape_keys:
        return [v.co.copy() for v in mesh.vertices]
    keys = mesh.shape_keys.key_blocks
    coords = [d.co.copy() for d in keys[0].data]
    for key in keys[1:]:
        if key.mute or key.value == 0.0:
            continue
        for i, (a, b) in enumerate(zip(key.data, key.relative_key.data)):
            coords[i] += (a.co - b.co) * key.value
    return coords


def other_side(name):
    if name.endswith(("_L", "_R")):
        return name[:-1] + ("R" if name[-1] == "L" else "L")
    return None


def mirror_vertex(coords, index):
    """Vertex closest to the X-mirrored position (object space)."""
    c = coords[index]
    goal = Vector((-c.x, c.y, c.z))
    return min(range(len(coords)),
               key=lambda i: (coords[i] - goal).length_squared)


def target_of(context, mode):
    s = context.scene.face_fit
    return {"MODEL": s.body, "FRONT": s.front, "PROFILE": s.profile}[mode]


def read_points(obj, mode):
    return dict(obj.get(MODEL_KEY if mode == "MODEL" else PHOTO_KEY, {}))


def write_points(obj, mode, points):
    obj[MODEL_KEY if mode == "MODEL" else PHOTO_KEY] = points


def refresh_markers(context, mode):
    obj = target_of(context, mode)
    coll = bpy.data.collections.get("FaceFit_Markers")
    if not coll:
        coll = bpy.data.collections.new("FaceFit_Markers")
        context.scene.collection.children.link(coll)
    prefix = f"FF_{mode}_"
    if not obj:
        return
    for marker in [m for m in coll.objects if m.name.startswith(prefix)]:
        bpy.data.objects.remove(marker)
    coords = mixed_coords(obj) if mode == "MODEL" else None
    for name, value in read_points(obj, mode).items():
        marker = bpy.data.objects.new(prefix + name, None)
        marker.empty_display_type = "SPHERE"
        marker.empty_display_size = 0.002
        marker.show_in_front = True
        marker.show_name = context.scene.face_fit.show_names
        if mode == "MODEL":
            marker.location = obj.matrix_world @ coords[value]
        else:
            marker.location = obj.matrix_world @ Vector((value[0], value[1], 0))
        coll.objects.link(marker)


class FACEFIT_OT_load_photo(bpy.types.Operator, ImportHelper):
    bl_idname = "facefit.load_photo"
    bl_label = "Load Photo"
    bl_options = {"REGISTER", "UNDO"}

    side: bpy.props.StringProperty(options={"HIDDEN"})
    filter_glob: bpy.props.StringProperty(
        default="*.png;*.jpg;*.jpeg;*.webp;*.tif", options={"HIDDEN"})

    def execute(self, context):
        s = context.scene.face_fit
        if not s.body:
            self.report({"ERROR"}, "Pick the body mesh first")
            return {"CANCELLED"}
        box = [s.body.matrix_world @ Vector(c) for c in s.body.bound_box]
        height = max(v.z for v in box) - min(v.z for v in box)
        size = height * 0.22
        title = "Front" if self.side == "FRONT" else "Left"
        empty = bpy.data.objects.new(f"{title} Reference", None)
        empty.empty_display_type = "IMAGE"
        empty.data = bpy.data.images.load(self.filepath)
        empty.empty_display_size = size
        empty.use_empty_image_alpha = True
        empty.color[3] = 0.6
        z = max(v.z for v in box) - size * 0.3
        if self.side == "FRONT":
            empty.location = (0, size, z)
            empty.rotation_euler = (math.pi / 2, 0, 0)
            s.front = empty
        else:
            empty.location = (-size, 0, z)
            empty.rotation_euler = (math.pi / 2, 0, math.pi / 2)
            s.profile = empty
        context.scene.collection.objects.link(empty)
        return {"FINISHED"}


class FACEFIT_OT_place(bpy.types.Operator):
    bl_idname = "facefit.place"
    bl_label = "Place Landmarks"
    bl_description = "LMB: place, S: skip, Backspace: back, Esc/Enter: finish"

    bl_options = {"REGISTER", "UNDO"}

    mode: bpy.props.StringProperty()
    only: bpy.props.StringProperty(options={"SKIP_SAVE"})

    def invoke(self, context, event):
        obj = target_of(context, self.mode)
        if not obj:
            self.report({"ERROR"}, "Target object is missing")
            return {"CANCELLED"}
        if self.mode == "MODEL":
            coords = mixed_coords(obj)
            polys = [list(p.vertices) for p in obj.data.polygons]
            self.coords = coords
            self.tree = BVHTree.FromPolygons(coords, polys)
        else:
            obj.empty_image_depth = "FRONT"
        done = read_points(obj, self.mode)
        names = self.names = visible_names(context, self.mode)
        if self.only:
            self.index = names.index(self.only)
        else:
            self.index = next(
                (i for i, n in enumerate(names) if n not in done), 0)
        rv3d = context.space_data.region_3d
        turn = math.pi / 2 if self.mode == "PROFILE" else 0
        rv3d.view_rotation = Euler((math.pi / 2, 0, turn)).to_quaternion()
        rv3d.view_perspective = "ORTHO"
        self.handle = bpy.types.SpaceView3D.draw_handler_add(
            draw_hint, (self, context.area), "WINDOW", "POST_PIXEL")
        self.status(context)
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def status(self, context):
        context.area.tag_redraw()

    def finish(self, context):
        bpy.types.SpaceView3D.draw_handler_remove(self.handle, "WINDOW")
        context.area.tag_redraw()
        if self.mode != "MODEL":
            target_of(context, self.mode).empty_image_depth = "DEFAULT"
        return {"FINISHED"}

    def step(self, context, delta):
        self.index += delta
        if self.index >= len(self.names):
            return self.finish(context)
        self.index = max(self.index, 0)
        self.status(context)
        return {"RUNNING_MODAL"}

    def pick(self, context, event):
        region = next(r for r in context.area.regions if r.type == "WINDOW")
        x, y = event.mouse_x - region.x, event.mouse_y - region.y
        if not (0 <= x < region.width and 0 <= y < region.height):
            return None
        rv3d = context.space_data.region_3d
        origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, (x, y))
        ray = view3d_utils.region_2d_to_vector_3d(region, rv3d, (x, y))
        obj = target_of(context, self.mode)
        inv = obj.matrix_world.inverted()
        if self.mode == "MODEL":
            # start far back so ortho views never begin inside the mesh
            start = inv @ (origin - ray * 100)
            direction = (inv.to_3x3() @ ray).normalized()
            hit, _, face, _ = self.tree.ray_cast(start, direction)
            if hit is None:
                return None
            return min(obj.data.polygons[face].vertices,
                       key=lambda i: (self.coords[i] - hit).length_squared)
        normal = obj.matrix_world.to_3x3() @ Vector((0, 0, 1))
        hit = intersect_line_plane(
            origin, origin + ray, obj.matrix_world.translation, normal)
        if hit is None:
            return None
        local = inv @ hit
        return [local.x, local.y]

    def modal(self, context, event):
        if event.type in {"ESC", "RET"} and event.value == "PRESS":
            return self.finish(context)
        if event.type == "S" and event.value == "PRESS":
            return self.step(context, 1)
        if event.type == "BACK_SPACE" and event.value == "PRESS":
            return self.step(context, -1)
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            value = self.pick(context, event)
            if value is None:
                return {"PASS_THROUGH"}
            obj = target_of(context, self.mode)
            points = read_points(obj, self.mode)
            points[self.names[self.index]] = value
            name = self.names[self.index]
            twin = other_side(name)
            if (self.mode == "MODEL" and twin
                    and context.scene.face_fit.model_symmetry):
                points[twin] = mirror_vertex(self.coords, value)
            write_points(obj, self.mode, points)
            refresh_markers(context, self.mode)
            return (self.finish(context) if self.only
                    else self.step(context, 1))
        return {"PASS_THROUGH"}


class FACEFIT_OT_clear(bpy.types.Operator):
    bl_idname = "facefit.clear"
    bl_label = "Usuń punkty"
    bl_options = {"REGISTER", "UNDO"}

    mode: bpy.props.StringProperty()
    only: bpy.props.StringProperty(options={"SKIP_SAVE"})

    def execute(self, context):
        obj = target_of(context, self.mode)
        if not obj:
            return {"CANCELLED"}
        points = read_points(obj, self.mode)
        if self.only:
            points.pop(self.only, None)
            if (self.mode == "MODEL"
                    and context.scene.face_fit.model_symmetry):
                points.pop(other_side(self.only), None)
        else:
            points = {}
        write_points(obj, self.mode, points)
        refresh_markers(context, self.mode)
        return {"FINISHED"}


KEY_NAME = "FaceFit"


def smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


GROUPS = ("eye", "brow", "lip", "mouth", "nostril", "nose", "ear", "jaw")


def align_front(src, target, names):
    """Scale and position come from the eyes only, so the rest moves freely."""
    a = target[:, 0] + 1j * target[:, 2]
    b = src[:, 0] + 1j * src[:, 2]
    eyes = [[i for i, n in enumerate(names)
             if n.startswith("eye_") and n.endswith(side)]
            for side in ("_L", "_R")]
    mid = [i for i, n in enumerate(names) if not other_side(n)]
    if eyes[0] and eyes[1]:
        al, ar = (a[e].mean() for e in eyes)
        bl, br = (b[e].mean() for e in eyes)
        out = (bl - br) / (al - ar) * (a - (al + ar) / 2) + (bl + br) / 2
    elif (eyes[0] or eyes[1]) and mid:
        e = eyes[0] or eyes[1]
        ae, be = a[e].mean(), b[e].mean()
        ax, bx = a[mid].real.mean(), b[mid].real.mean()
        k = abs((be.real - bx) / (ae.real - ax))
        out = k * (a - (ax + 1j * ae.imag)) + (bx + 1j * be.imag)
    else:
        return align(src, target, names, 0)
    return out.real - src[:, 0], out.imag - src[:, 2]


def align_profile(src, target, names, front_dz):
    """Match heights to the front result, anchor depth at the ear or eye."""
    goal = src[:, 2] + np.array([front_dz.get(n, 0.0) for n in names])
    k = np.polyfit(target[:, 2], goal, 1)[0]
    ref = ([i for i, n in enumerate(names) if n.startswith("tragus")]
           or [i for i, n in enumerate(names) if n.startswith("eye_")]
           or list(range(len(names))))
    y = k * target[:, 1]
    y += (src[ref, 1] - y[ref]).mean()
    z = k * target[:, 2]
    z += (goal - z).mean()
    return y - src[:, 1], z - src[:, 2]


def align(src, target, names, axis):
    """2D similarity fit (axis, Z); every facial feature has equal weight."""
    def group(n):
        for g in GROUPS:
            if n.startswith(g):
                return g + (n[-2:] if g == "eye" else "")
        return n

    use = [i for i, n in enumerate(names)
           if not n.startswith(("ear", "jaw"))]
    groups = [group(names[i]) for i in use]
    w = np.array([1.0 / groups.count(g) for g in groups])
    a = target[:, axis] + 1j * target[:, 2]
    b = src[:, axis] + 1j * src[:, 2]
    am = np.average(a[use], weights=w)
    bm = np.average(b[use], weights=w)
    k = (np.sum(w * np.conj(a[use] - am) * (b[use] - bm))
         / np.sum(w * np.abs(a[use] - am) ** 2))
    out = k * (a - am) + bm
    return out.real - src[:, axis], out.imag - src[:, 2]


def rbf(ctrl, value, pts):
    """Linear-kernel RBF with affine term, evaluated at pts."""
    def basis(x):
        r = np.linalg.norm(x[:, None] - ctrl[None], axis=2)
        return np.hstack([r, np.ones((len(x), 1)), x])

    n, top = len(ctrl), basis(ctrl)
    tail = top[:, n:]
    mat = np.block([[top[:, :n], tail], [tail.T, np.zeros((4, 4))]])
    weights = np.linalg.lstsq(
        mat, np.concatenate([value, np.zeros(4)]), rcond=None)[0]
    parts = np.array_split(pts, len(pts) // 2000 + 1)
    return np.concatenate([basis(part) @ weights for part in parts])


def snap_photo(photo, target, src, d_axis, d_z, axis):
    """Move the reference so it overlays the model the way it was aligned."""
    a = target[:, axis] + 1j * target[:, 2]
    o = src[:, axis] + d_axis + 1j * (src[:, 2] + d_z)
    ac = a - a.mean()
    k = np.vdot(ac, o - o.mean()) / np.vdot(ac, ac)
    t = o.mean() - k * a.mean()
    move = [0.0, 0.0, float(t.imag)]
    move[axis] = float(t.real)
    size = float(abs(k))
    scale = Matrix.Diagonal((size if axis == 0 else 1.0,
                             size if axis == 1 else 1.0, size, 1.0))
    angle = float(np.angle(k)) * (-1 if axis == 0 else 1)
    turn = Matrix.Rotation(angle, 4, "Y" if axis == 0 else "X")
    photo.matrix_world = (Matrix.Translation(move) @ turn @ scale
                          @ photo.matrix_world)


class FACEFIT_OT_fit(bpy.types.Operator):
    bl_idname = "facefit.fit"
    bl_label = "Dopasuj twarz"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        st = context.scene.face_fit
        body = st.body
        if not body or body.mode != "OBJECT":
            self.report({"ERROR"}, "Potrzebna postać w Object Mode")
            return {"CANCELLED"}
        keys = body.data.shape_keys
        if keys:
            for key in [k for k in keys.key_blocks
                        if k.name.startswith(KEY_NAME)]:
                body.shape_key_remove(key)

        world = np.array(body.matrix_world)
        co = np.array(mixed_coords(body))
        co = co @ world[:3, :3].T + world[:3, 3]
        mirror_x = 2 * world[0, 3]
        model = read_points(body, "MODEL")

        # per axis: landmark name -> list of wanted moves
        moves = [{}, {}, {}]
        goal = {}
        weight_z = {}
        used = set()
        for mode, photo, axis in (("FRONT", st.front, 0),
                                  ("PROFILE", st.profile, 1)):
            if not photo:
                continue
            pts = read_points(photo, mode)
            names = [n for n in visible_names(context, mode)
                     if n in pts and n in model]
            if len(names) < 5:
                continue
            src = co[[model[n] for n in names]]
            target = np.array([photo.matrix_world @ Vector((*pts[n], 0))
                               for n in names])
            if mode == "FRONT":
                d_axis, d_z = align_front(src, target, names)
            elif "FRONT" in used:
                d_axis, d_z = align_profile(src, target, names, front_dz)
            else:
                d_axis, d_z = align(src, target, names, axis)
            if mode == "FRONT":
                front_dz = dict(zip(names, d_z))
                goal = {n: (p[0] + dx, p[2] + dz)
                        for n, p, dx, dz in zip(names, src, d_axis, d_z)}
            snap_photo(photo, target, src, d_axis, d_z, axis)
            used.add(mode)
            z_w = 1.0 if mode == "FRONT" else st.profile_z
            for n, da, dz in zip(names, d_axis, d_z):
                moves[axis][n] = da
                moves[2][n] = moves[2].get(n, 0) + dz * z_w
                weight_z[n] = weight_z.get(n, 0) + z_w
        if not used:
            self.report({"ERROR"}, "Min. 5 wspólnych punktów na referencji")
            return {"CANCELLED"}
        moves[2] = {n: v / weight_z[n] for n, v in moves[2].items()
                    if weight_z[n] > 0}

        # carry one-sided data over to the other side
        for axis in range(3):
            d = moves[axis]
            for n, v in list(d.items()):
                twin = other_side(n)
                if not twin:
                    if axis == 0 and st.symmetry:
                        d[n] = 0.0
                    continue
                flipped = -v if axis == 0 else v
                if twin not in d:
                    d[twin] = flipped
                elif st.symmetry:
                    d[n] = (v + (-d[twin] if axis == 0 else d[twin])) / 2
                    d[twin] = -d[n] if axis == 0 else d[n]

        def position(n):
            if n in model:
                return co[model[n]]
            p = co[model[other_side(n)]].copy()
            p[0] = mirror_x - p[0]
            return p

        # head region
        face = np.array([co[i] for i in model.values()])
        chin_z = face[:, 2].min()
        h = (face[:, 2].max() - chin_z) * 0.8
        center = face.mean(axis=0)
        center[1] += 0.3 * h
        dist = np.linalg.norm(co - center, axis=1)
        mask = (smooth((2.2 * h - dist) / (0.6 * h))
                * smooth((co[:, 2] - chin_z + 0.7 * h) / (0.6 * h)))
        ring = np.where((dist > 1.6 * h) & (dist < 2.2 * h))[0]
        ring = ring[::max(1, len(ring) // 120)]
        active = np.where(mask > 0)[0]

        delta = np.zeros_like(co)
        for axis, d in enumerate(moves):
            if not d:
                continue
            ctrl = np.vstack([np.array([position(n) for n in d]), co[ring]])
            value = np.concatenate(
                [np.array(list(d.values())), np.zeros(len(ring))])
            delta[active, axis] = rbf(ctrl, value, co[active])
        delta *= mask[:, None] * st.strength
        local = delta @ np.linalg.inv(world[:3, :3]).T

        if not body.data.shape_keys:
            body.shape_key_add(name="Basis", from_mix=False)
        key = body.shape_key_add(name=KEY_NAME, from_mix=False)
        base = body.data.shape_keys.reference_key.data
        for i, d in enumerate(local):
            key.data[i].co = base[i].co + Vector(d)
        key.value = 1.0
        refresh_markers(context, "MODEL")

        context.view_layer.update()
        for mode in ("FRONT", "PROFILE"):
            if mode in used:
                refresh_markers(context, mode)

        # how far each model landmark still is from the front reference
        to_mm = 1000 * context.scene.unit_settings.scale_length
        err = {}
        for n, (x, z) in goal.items():
            new = co[model[n]] + delta[model[n]]
            err[n] = float(np.hypot(new[0] - x, new[2] - z)) * to_mm
        text = f"Użyto: {', '.join(sorted(used))}."
        if err:
            worst = sorted(err, key=err.get, reverse=True)[:3]
            text += (f" Błąd frontu śr. {np.mean(list(err.values())):.1f} mm;"
                     " najgorsze: " + ", ".join(
                         f"{label(n)[0]} {err[n]:.1f}" for n in worst))
        seen = {}
        for n, i in model.items():
            seen.setdefault(i, []).append(label(n)[0])
        same = [" = ".join(v) for v in seen.values() if len(v) > 1]
        text += (f" | Symetria: {'wł' if st.symmetry else 'wył'},"
                 f" siła {st.strength:.2f}, strony: {st.front_side}."
                 f" Wspólny wierzchołek: {'; '.join(same) or 'brak'}")
        print(text)
        self.report({"WARNING"}, text)
        return {"FINISHED"}


class FACEFIT_OT_save_preset(bpy.types.Operator, ExportHelper):
    bl_idname = "facefit.save_preset"
    bl_label = "Save Model Preset"
    filename_ext = ".json"

    def execute(self, context):
        body = context.scene.face_fit.body
        if not body:
            return {"CANCELLED"}
        data = {"vertex_count": len(body.data.vertices),
                "points": read_points(body, "MODEL")}
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        return {"FINISHED"}


class FACEFIT_OT_load_preset(bpy.types.Operator, ImportHelper):
    bl_idname = "facefit.load_preset"
    bl_label = "Load Model Preset"
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, context):
        body = context.scene.face_fit.body
        if not body:
            return {"CANCELLED"}
        with open(self.filepath, encoding="utf-8") as f:
            data = json.load(f)
        if data["vertex_count"] != len(body.data.vertices):
            self.report({"ERROR"}, "Preset is for a different topology")
            return {"CANCELLED"}
        write_points(body, "MODEL", data["points"])
        refresh_markers(context, "MODEL")
        return {"FINISHED"}


def update_names(self, context):
    for mode in NAMES:
        refresh_markers(context, mode)


class FaceFitSettings(bpy.types.PropertyGroup):
    tab: bpy.props.EnumProperty(items=[
        ("MODEL", "Model", ""), ("FRONT", "Front ref", ""),
        ("PROFILE", "Left ref", "")])
    symmetry: bpy.props.BoolProperty(name="Symetria", default=True)
    strength: bpy.props.FloatProperty(
        name="Siła", default=1.0, min=0.0, max=2.0)
    profile_z: bpy.props.FloatProperty(
        name="Wysokości z profilu", default=0.3, min=0.0, max=1.0)
    model_symmetry: bpy.props.BoolProperty(
        name="Symetria punktów modelu", default=True)
    front_side: bpy.props.EnumProperty(name="Strony", items=[
        ("BOTH", "Obie", ""), ("L", "Tylko lewa", "Lewa strona postaci"),
        ("R", "Tylko prawa", "Prawa strona postaci")])
    show_names: bpy.props.BoolProperty(
        name="Nazwy przy punktach", update=update_names)
    body: bpy.props.PointerProperty(
        name="Body", type=bpy.types.Object,
        poll=lambda self, o: o.type == "MESH")
    front: bpy.props.PointerProperty(name="Front", type=bpy.types.Object)
    profile: bpy.props.PointerProperty(name="Profile", type=bpy.types.Object)


HELP = [
    ("1. Przygotowanie", [
        "Postać w pozie domyślnej, twarzą w -Y.",
        "Wskaż ją w polu Postać.",
        "Wczytaj Front reference (opcjonalnie Left: nos w lewo)."]),
    ("2. Punkty", [
        "Zakładka Model: punkty na siatce. Potem te same na referencjach.",
        "Stawiaj brakujące: kolejne punkty, opis w rogu widoku.",
        "LPM postaw, S pomiń, Backspace cofnij, Esc koniec.",
        "Klik w nazwę na liście: popraw jeden punkt.",
        "X usuwa punkt, kosz usuwa całą zakładkę.",
        "L / R to strony postaci, nie ekranu."]),
    ("3. Preset", [
        "Zapisz punkty modelu, by użyć ich ponownie."]),
    ("4. Dopasowanie", [
        "Tryb Object, min. 5 par na referencji.",
        "Front daje szerokość, Left głębokość.",
        "Tylko lewa / prawa: strona zostanie odbita.",
        "Wynik: shape key FaceFit."]),
]


class FACEFIT_OT_help(bpy.types.Operator):
    bl_idname = "facefit.help"
    bl_label = "Jak używać"

    def invoke(self, context, event):
        return context.window_manager.invoke_popup(self, width=420)

    def execute(self, context):
        return {"FINISHED"}

    def draw(self, context):
        for title, lines in HELP:
            box = self.layout.box()
            box.label(text=title)
            col = box.column(align=True)
            for line in lines:
                col.label(text=line)


class FACEFIT_PT_panel(bpy.types.Panel):
    bl_label = "DAZ Face Fit"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Face Fit"

    def draw_header_preset(self, context):
        self.layout.operator(
            "facefit.help", text="", icon="QUESTION", emboss=False)

    def draw(self, context):
        layout = self.layout
        s = context.scene.face_fit
        layout.label(text="1. Wskaż postać i wczytaj zdjęcia")
        layout.prop(s, "body", text="Postać")
        row = layout.row()
        row.operator("facefit.load_photo", text="Front reference").side = "FRONT"
        row.operator("facefit.load_photo", text="Left reference").side = "PROFILE"

        layout.label(text="2. Punkty: Model, Front, potem Left")
        layout.row().prop(s, "tab", expand=True)
        mode = s.tab
        obj = target_of(context, mode)
        if not obj:
            layout.label(text="Najpierw krok 1", icon="INFO")
            return
        points = read_points(obj, mode)
        names = visible_names(context, mode)
        if mode == "FRONT":
            layout.row().prop(s, "front_side", expand=True)
        if mode == "MODEL":
            layout.prop(s, "model_symmetry")
        row = layout.row()
        row.operator(
            "facefit.place",
            text=f"Stawiaj brakujące "
                 f"({len(set(points) & set(names))}/{len(names)})"
        ).mode = mode
        row.operator("facefit.clear", text="", icon="TRASH").mode = mode
        layout.prop(s, "show_names")
        col = layout.column(align=True)
        for name in names:
            row = col.row(align=True)
            op = row.operator(
                "facefit.place", text=label(name)[0],
                icon="CHECKMARK" if name in points else "RADIOBUT_OFF")
            op.mode, op.only = mode, name
            if name in points:
                op = row.operator("facefit.clear", text="", icon="X")
                op.mode, op.only = mode, name

        layout.label(text="3. Zapisz punkty modelu (raz)")
        row = layout.row()
        row.operator("facefit.save_preset", text="Zapisz preset")
        row.operator("facefit.load_preset", text="Wczytaj preset")

        layout.label(text="4. Dopasowanie (po punktach)")
        layout.prop(s, "symmetry")
        layout.prop(s, "strength")
        layout.prop(s, "profile_z")
        layout.operator("facefit.fit")


CLASSES = (FaceFitSettings, FACEFIT_OT_load_photo, FACEFIT_OT_place,
           FACEFIT_OT_clear,
           FACEFIT_OT_help,
           FACEFIT_OT_fit,
           FACEFIT_OT_save_preset, FACEFIT_OT_load_preset, FACEFIT_PT_panel)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.face_fit = bpy.props.PointerProperty(type=FaceFitSettings)


def unregister():
    del bpy.types.Scene.face_fit
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
