import bpy, math, os
from mathutils import Vector, Matrix

# Clear scene
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

def mat(name, color, metallic=0.0, roughness=0.35, emission=None, emission_strength=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if emission:
        # Blender 4.x naming
        for key in ("Emission Color", "Emission"):
            if key in bsdf.inputs:
                bsdf.inputs[key].default_value = (*emission, 1)
                break
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = emission_strength
    return m

def gradient_mat(name):
    """Green -> purple -> red gradient along X, for HB shadow layer."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.25
    tex = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.15
    ramp.color_ramp.elements[0].color = (0.05, 0.9, 0.35, 1)   # bullish green
    ramp.color_ramp.elements[1].position = 0.85
    ramp.color_ramp.elements[1].color = (1.0, 0.12, 0.18, 1)   # bearish red
    mid = ramp.color_ramp.elements.new(0.5)
    mid.color = (0.45, 0.15, 0.95, 1)                            # purple
    # map object X roughly -1.2..1.2 to 0..1
    math_node = nt.nodes.new("ShaderNodeMath")
    math_node.operation = 'MULTIPLY_ADD'
    math_node.inputs[1].default_value = 0.42
    math_node.inputs[2].default_value = 0.5
    nt.links.new(tex.outputs["Object"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["X"], math_node.inputs[0])
    nt.links.new(math_node.outputs["Value"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    for key in ("Emission Color", "Emission"):
        if key in bsdf.inputs:
            nt.links.new(ramp.outputs["Color"], bsdf.inputs[key])
            break
    if "Emission Strength" in bsdf.inputs:
        bsdf.inputs["Emission Strength"].default_value = 0.55
    return m

PURPLE = mat("PurpleDisc", (0.30, 0.05, 0.80), metallic=0.35, roughness=0.22,
             emission=(0.25, 0.05, 0.7), emission_strength=0.25)
WHITE = mat("HBWhite", (0.96, 0.97, 1.0), metallic=0.15, roughness=0.18,
            emission=(0.9, 0.92, 1.0), emission_strength=0.18)
GREEN = mat("BullGreen", (0.05, 0.85, 0.32), metallic=0.2, roughness=0.25,
            emission=(0.02, 0.7, 0.25), emission_strength=0.5)
RED = mat("BearRed", (1.0, 0.14, 0.2), metallic=0.2, roughness=0.25,
          emission=(0.85, 0.05, 0.1), emission_strength=0.5)
TEAL = mat("TargetTeal", (0.1, 0.85, 0.65), metallic=0.4, roughness=0.2,
           emission=(0.05, 0.7, 0.55), emission_strength=0.6)
DARK = mat("Backdrop", (0.015, 0.012, 0.045), roughness=0.9)
GRAD = gradient_mat("HBShadowGradient")

def add_cube(name, loc, scale, material, bevel=0.03):
    bpy.ops.mesh.primitive_cube_add(location=loc)
    o = bpy.context.object
    o.name = name
    o.dimensions = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        mod = o.modifiers.new("bev", 'BEVEL')
        mod.width = bevel
        mod.segments = 3
    o.data.materials.append(material)
    return o

# Backdrop plane (dark)
bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 0, -3.4))
bg = bpy.context.object
bg.name = "Backdrop"
bg.data.materials.append(DARK)

# Purple disc: cylinder facing camera (axis = Z)
# Globe ball (true sphere: round silhouette through the whole Y-axis spin)
bpy.ops.mesh.primitive_uv_sphere_add(radius=2.0, segments=48, ring_count=32, location=(0, 0, 0))
disc = bpy.context.object
disc.name = "PurpleGlobe"
disc.data.materials.append(PURPLE)
bpy.ops.object.shade_smooth()
# Globe graticule: meridian rings (YZ plane, rotated around Y) + latitude rings
import math as _m
for i in range(6):
    bpy.ops.mesh.primitive_torus_add(major_radius=2.02, minor_radius=0.018,
        major_segments=64, minor_segments=6, location=(0,0,0),
        rotation=(0, _m.radians(30*i), 0))
    # torus default lies in XY; rotate X 90 -> XZ? we want ring containing Y axis:
    ring=bpy.context.object; ring.name=f"Meridian{i}"
    ring.rotation_euler=(0, _m.radians(30*i), 0)  # XY torus rotated about Y = meridian plane
    ring.data.materials.append(TEAL)
for j,yy in enumerate((-1.2,-0.6,0.0,0.6,1.2)):
    rr=_m.sqrt(max(0.1,2.02**2-yy**2))
    bpy.ops.mesh.primitive_torus_add(major_radius=rr, minor_radius=0.015,
        major_segments=64, minor_segments=6, location=(0,yy,0),
        rotation=(_m.radians(90),0,0))
    ring=bpy.context.object; ring.name=f"Latitude{j}"
    ring.data.materials.append(TEAL)

# Target rings (torus in XY plane facing camera)
for i, (r, tube, m) in enumerate([(2.55, 0.045, TEAL), (2.35, 0.03, PURPLE)]):
    bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=tube,
                                     major_segments=128, minor_segments=16,
                                     location=(0, 0, 0.28))
    ring = bpy.context.object
    ring.name = f"TargetRing{i}"
    ring.data.materials.append(m)
    bpy.ops.object.shade_smooth()

# Crosshair lines: long enough to touch/overlap the HB letters.
# Horizontal + vertical bars crossing over the disc, in front of HB (z higher),
# spanning past the letters, with a gap only at very center is NOT used:
# user asked lines touch/overlap HB, so bars run across the letters.
# Slight transparency feel via emissive teal; thin bars.
add_cube("CrosshairH", (0, 0, 2.25), (6.0, 0.07, 0.07), TEAL, bevel=0.02)
add_cube("CrosshairV", (0, 0, 2.25), (0.07, 6.0, 0.07), TEAL, bevel=0.02)
# tick caps at ring ends
for x, y in [(2.55, 0), (-2.55, 0), (0, 2.55), (0, -2.55)]:
    add_cube("CrossTick", (x, y, 2.25), (0.16, 0.16, 0.1), TEAL, bevel=0.03)

def add_text(body, loc, size, material, extrude=0.22, name="Text"):
    bpy.ops.object.text_add(location=loc)
    o = bpy.context.object
    o.name = name
    o.data.body = body
    o.data.align_x = 'CENTER'
    o.data.align_y = 'CENTER'
    o.data.size = size
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    if os.path.exists(font_path):
        o.data.font = bpy.data.fonts.load(font_path)
    o.data.extrude = extrude
    o.data.bevel_depth = 0.035
    o.data.bevel_resolution = 3
    o.data.materials.append(material)
    return o

# HB shadow layer: gradient copy offset down-left behind white HB,
# so green->purple->red candle gradient shows inside the HB shadow.
add_text("HB", (-0.17, -0.19, 1.62), 2.15, GRAD, extrude=0.14, name="HBShadowGradient")
# Main HB letters
add_text("HB", (0, 0, 1.78), 2.15, WHITE, extrude=0.30, name="HB")
_hb_back=add_text("HB", (0, 0, -1.78), 2.15, WHITE, extrude=0.30, name="HBBack")
_hb_back.rotation_euler=(0, math.pi, 0)

def candle(name, x, y, material, body_h=1.05):
    # body
    add_cube(name + "Body", (x, y, 1.1), (0.52, body_h, 0.42), material, bevel=0.06)
    # wicks top/bottom
    add_cube(name + "WickTop", (x, y + body_h/2 + 0.22, 0.45), (0.09, 0.5, 0.2), material, bevel=0.03)
    add_cube(name + "WickBot", (x, y - body_h/2 - 0.22, 0.45), (0.09, 0.5, 0.2), material, bevel=0.03)

# Layout per user: red bearish bottom-left, green bullish top-right
candle("BearRed", -2.05, -1.75, RED)
candle("BullGreen", 2.05, 1.75, GREEN)

# Camera: slight angle for 3D depth, looking at origin
# Slight perspective angle, but look-at matrix keeps logo dead center, image-up = +Y
cam_loc = Vector((0, 0.35, 11.4))
bpy.ops.object.camera_add(location=cam_loc)
cam = bpy.context.object
forward = (Vector((0, 0, 0)) - cam_loc).normalized()
right = forward.cross(Vector((0, 1, 0))).normalized()
up = right.cross(forward).normalized()
rot = Matrix((right, up, -forward)).transposed()
cam.rotation_euler = rot.to_euler()
cam.data.shift_x = 0
cam.data.shift_y = 0
cam.data.lens = 55
scene.camera = cam

# Studio lighting: key, fill, rim (area lights)
def area_light(name, loc, energy, size, color):
    ld = bpy.data.lights.new(name, 'AREA')
    ld.energy = energy
    ld.shape = 'DISK'
    ld.size = size
    ld.color = color
    o = bpy.data.objects.new(name, ld)
    scene.collection.objects.link(o)
    o.location = loc
    d = Vector((0, 0, 0)) - Vector(loc)
    o.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
    return o

area_light("Key", (5, 6, 8), 650, 6, (1.0, 0.97, 0.92))
area_light("Fill", (-6, -2, 7), 350, 8, (0.75, 0.8, 1.0))
area_light("RimPurple", (0, 7, 3), 600, 5, (0.6, 0.3, 1.0))
area_light("RimLow", (0, -7, 4), 250, 6, (0.2, 0.9, 0.7))

# World: very dark blue-purple
world = bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.008, 0.006, 0.03, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 0.6


# --- Spin animation ---
import math
# Parent all logo objects (not backdrop/camera/lights) to an empty at origin
bpy.ops.object.empty_add(type='PLAIN_AXES', location=(0,0,0))
spin=bpy.context.object; spin.name="HubalSpin"
for o in list(bpy.data.objects):
    if o is spin or o.type in ('CAMERA','LIGHT') or o.name=="Backdrop" or o.name.startswith(('BullGreen','BearRed','Crosshair','CrossTick')):
        continue
    o.parent=spin
scene.frame_start=1; scene.frame_end=48
scene.render.fps=24
spin.rotation_euler=(0,0,0)
spin.keyframe_insert(data_path="rotation_euler", frame=1)
spin.rotation_euler=(0, math.radians(360*47/48), 0)
spin.keyframe_insert(data_path="rotation_euler", frame=48)
# linear interpolation for smooth loop
for fc in spin.animation_data.action.fcurves:
    for kp in fc.keyframe_points:
        kp.interpolation='LINEAR'

# --- Candle chart motion: green rises/travels right, red falls/travels left, wicks stretch ---
candle_objs={o.name:o for o in bpy.data.objects}
base={n:tuple(o.location) for n,o in candle_objs.items() if n.startswith(('BullGreen','BearRed'))}
for frame in range(1,49,4):
    t=(frame-1)/48*2*math.pi
    for name,loc in base.items():
        o=candle_objs[name]
        if name.startswith('BullGreen'):
            dy=0.45*math.sin(t); dx=0.18*math.sin(t*0.5)
        else:
            dy=-0.45*math.sin(t); dx=-0.18*math.sin(t*0.5)
        o.location=(loc[0]+dx, loc[1]+dy, loc[2])
        o.keyframe_insert(data_path="location", frame=frame)
        if 'Wick' in name:
            o.scale=(1, 1+0.35*abs(math.sin(t)), 1)
            o.keyframe_insert(data_path="scale", frame=frame)
# ensure loop closure frame 48 near frame1 handled by rotation; candle sin completes cycle
for o in candle_objs.values():
    if o.animation_data and o.animation_data.action:
        for fc in o.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation='BEZIER'

scene.render.engine='CYCLES'
scene.cycles.samples=8
scene.cycles.use_adaptive_sampling=True
scene.cycles.adaptive_threshold=0.08
scene.cycles.adaptive_min_samples=4
scene.cycles.use_denoising=True
scene.cycles.device='CPU'
scene.cycles.max_bounces=2
scene.cycles.diffuse_bounces=1
scene.cycles.glossy_bounces=1
scene.render.resolution_x=512; scene.render.resolution_y=512
scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG'
import os
os.makedirs('/tmp/hubal_frames_globe', exist_ok=True)
scene.render.filepath='/tmp/hubal_frames_globe/frame_'
try: scene.view_settings.view_transform='Standard'
except Exception: pass
bpy.ops.render.render(animation=True)
print("SPIN RENDERED")
