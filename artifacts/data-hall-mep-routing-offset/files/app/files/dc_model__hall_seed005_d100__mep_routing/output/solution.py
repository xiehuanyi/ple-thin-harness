#!/usr/bin/env python3
"""Coordinated IFC4 model for Meridian Data Center Data Hall 1 (dc_model hall_seed005_d100).

All dimensions are baked literals read from drawing sheets A-101, A-301, A-601,
A-602, M-101, E-101 and F-101.  The script builds a clash-free coordination
background and routes the three under-floor services in the 565 mm access-floor
plenum (the overhead band conflicts are logged in reconciliation.json).

IFC project units: millimetre.  ifcopenshell geometry API matrices/depths use
SI metres as required by ifcopenshell 0.8.4.
"""
import sys, os, json, math, uuid, hashlib, time
import numpy as np
import ifcopenshell
import ifcopenshell.api
import ifcopenshell.api.geometry
import ifcopenshell.api.profile
import ifcopenshell.api.pset
import ifcopenshell.util.unit
import ifcopenshell.util.placement
import ifcopenshell.validate
import ifcopenshell.guid

# ----------------------------------------------------------------------------
# Output path
# ----------------------------------------------------------------------------
OUT_PATH = sys.argv[1] if len(sys.argv) > 1 else "output/model.ifc"
OUT_DIR = os.path.dirname(os.path.abspath(OUT_PATH))
os.makedirs(OUT_DIR, exist_ok=True)

# ----------------------------------------------------------------------------
# Drawing constants (mm)
# ----------------------------------------------------------------------------
TILE = 600.0
ROOM = [(0.0, 0.0), (27000.0, 0.0), (27000.0, 15600.0),
        (18600.0, 15600.0), (18600.0, 24000.0), (0.0, 24000.0)]

# Vertical datums (A-301/A-602)
FF = 0.0
ACCESS_FLOOR_THK = 35.0
ACCESS_FLOOR_BOTTOM = -35.0
STRUCT_SLAB_TOP = -600.0
STRUCT_SLAB_THICK = 200.0
CEILING_SOFFIT = 3050.0
CEILING_SLAB_THICK = 200.0
MIN_CLEAR_HEIGHT = 2600.0
DEFLECTOR_FROM_SOFFIT = 25.4
DEFLECTOR_ELEV = CEILING_SOFFIT - DEFLECTOR_FROM_SOFFIT   # 3024.6
SPRINKLER_STANDOFF = 460.0
IN_AISLE_DEFLECTOR_ELEV = 1890.0

# Structural grid: 7200 grid offset -150 from 600 floor-tile grid
COL_CENTERS = [(7050.0 + 7200.0 * i, 21450.0 - 7200.0 * j)
               for j in range(3) for i in range(3)]
# keep only columns inside the L-shaped room (x<18600 when y>15600)
def _inside_room(x, y, margin=0.0):
    if x < margin or x > 27000.0 - margin or y < margin or y > 24000.0 - margin:
        return False
    if x > 18600.0 + margin and y > 15600.0 + margin:
        return False
    return True
COL_CENTERS = [(x, y) for (x, y) in COL_CENTERS if _inside_room(x, y)]
COL_SIZE = 600.0

# Rack rows: row centreline y, cabinet depth, front direction, bay sequence west->east
# Widths: C1/C2=600, N1/N2=800, CU=600 (in-row CRAH), SP=600 (spare empty),
# CA=cross aisle (east edge common x=12600), nn-600/nn-800 omitted structure bays.
ROW_DEFS = {
    "A": dict(y=3000.0, depth=1200.0, facing="SOUTH", seq=[
        "4C1", "CU", "4C1", "N1", "4C1", "CU", "CA", "7C1", "SP", "CU", "6C1"]),
    "B": dict(y=5935.0, depth=1070.0, facing="NORTH", seq=[
        "4C2", "CU", "3C2", "2-600", "2C2", "2N2", "CU", "CA", "2C2",
        "2-600", "3C2", "CU", "SP", "5C2", "2-600"]),
    "C": dict(y=8400.0, depth=1200.0, facing="SOUTH", seq=[
        "4C1", "CU", "3C1", "2-600", "2C1", "CU", "2C1", "CA", "N1",
        "2-600", "4C1", "SP", "CU", "4C1", "2-600"]),
    "D": dict(y=11335.0, depth=1070.0, facing="NORTH", seq=[
        "5C2", "CU", "3C2", "2N2", "3C2", "CU", "CA", "8C2", "SP", "CU", "6C2"]),
}
ROW_X0 = 1800.0
CA_EAST = 12600.0
CA_WIDTH = {"A": 1600.0, "B": 1400.0, "C": 1800.0, "D": 1400.0}
CAB_WIDTH = {"C1": 600.0, "C2": 600.0, "N1": 800.0, "N2": 800.0}
RACK_HEIGHT = 2000.0
RACK_LOAD_KW = 8.0
RACK_LOAD_KG = 1363.0

# Perimeter CRAHs (A-601 tiles B01, P01, AC01, AQ01), front north
PERIM_CRAH = [
    ("CRAH-01", 600.0, 1200.0, "B01"),
    ("CRAH-02", 9000.0, 1200.0, "P01"),
    ("CRAH-03", 16800.0, 1200.0, "AC01"),
    ("CRAH-04", 25200.0, 1200.0, "AQ01"),
]
CRAH_HEIGHT = 2000.0
PERIM_CRAH_DEPTH = 900.0

# PDUs: (tag, x0, x1, y0, y1, front, serves, tile)
PDU_DEFS = [
    ("PDU-01", 23400.0, 24162.0, 2400.0, 3213.0, "SOUTH", "A", "AN05"),
    ("PDU-02", 22800.0, 23562.0, 5657.0, 6470.0, "NORTH", "B", "AM10"),
    ("PDU-03", 22400.0, 23162.0, 7800.0, 8613.0, "SOUTH", "C", "AL14"),
    ("PDU-04", 24000.0, 24762.0, 11057.0, 11870.0, "NORTH", "D", "AO19"),
]
PDU_HEIGHT = 1959.0
PDU_WORKING_SPACE = 900.0
PDU_DEDICATED_ABOVE = 1800.0

# Containment CAC-BC: 4 roof panels interrupting around columns A/B and cross aisle
CONTAINMENT_Y0 = 6370.0
CONTAINMENT_Y1 = 7900.0          # width 1530; aisle clear 1330 + 100 overhang each side
CONTAINMENT_Z0 = 2000.0
CONTAINMENT_Z1 = 2055.5
ROOF_PANELS = [(1800.0, 6750.0), (7350.0, 11400.0),
               (12600.0, 13950.0), (14550.0, 21000.0)]
DOOR_Y0, DOOR_Y1 = 6470.0, 7800.0   # clear aisle width 1330
DOOR_THK = 60.0
DOOR_H = 2055.5
DOOR_X = [(1740.0, 1800.0), (11400.0, 11460.0),
          (12540.0, 12600.0), (21000.0, 21060.0)]

# Sprinkler heads: 94 ceiling + 10 in-aisle
# Base ceiling grid x=1250+2500k (k0..10), y=1250+2500k (k0..9); omit cutout.
# Drawn plan relocations (from F-101):
#   upper rows x=16250 -> 17350; row y=13750 heads at x=18750,23750,26250 -> y=14350.
CEILING_HEADS_MANUAL_RELOC = {
    (16250.0, 16250.0): (17350.0, 16250.0),
    (16250.0, 18750.0): (17350.0, 18750.0),
    (16250.0, 21250.0): (17350.0, 21250.0),
    (16250.0, 23750.0): (17350.0, 23750.0),
    (18750.0, 13750.0): (18750.0, 14350.0),
    (23750.0, 13750.0): (23750.0, 14350.0),
    (26250.0, 13750.0): (26250.0, 14350.0),
}
IN_AISLE_HEADS_X = [2300.0, 4275.0, 6250.0, 7850.0, 10900.0,
                    13275.0, 15050.0, 16866.6667, 18683.3333, 20500.0]
IN_AISLE_HEADS_Y = 7135.0

# Service section data
TRAY_W = 683.0
TRAY_H = 127.0
TRAY_Z_TOP = -60.0             # >=20 mm below -35 underside panel -> top <= -55
TRAY_Z_BOT = TRAY_Z_TOP - TRAY_H
BUS_W = 128.0
BUS_H = 147.0
BUS_Z_TOP = -410.0
BUS_Z_BOT = BUS_Z_TOP - BUS_H
CHW_OD = 168.3                 # DN100 bare114.3 + 2x25 insulation -> ASTM C585 168.3
CHW_R = CHW_OD / 2.0
CHW_ZC = -305.0
CHW_Z_TOP = CHW_ZC + CHW_R
CHW_Z_BOT = CHW_ZC - CHW_R
BUS_SUPPORT_MAX = 1500.0

# Route definition (under-floor, mm).  Cross-sections are trimmed at tees so that
# no two modelled solids overlap; faces meet exactly (solid-to-solid connectivity).
ENTRY_XY = (0.0, 12500.0)

# Tray CT-1 (width 683 in plan, height 127)
TRAY_SEGS = [
    # Tray spine shifted west so its east face is x=1800 (row west edge);
    # arms start at x=1800.  Entry stub touches spine west face x=1117.
    ("Tray_Entry",          0.0,    1117.0,  11778.5, 12461.5),
    ("Tray_Spine",          1117.0, 1800.0,  3558.5,  12461.5),
    ("Tray_RowCD_Header",   1800.0, 19500.0, 8858.5,  9541.5),
    ("Tray_RowAB_Header",   1800.0, 19500.0, 3558.5,  4241.5),
]
# Busway BW-1 (width 128 in plan, height 147)
BUS_SEGS = [
    ("Busway_EntryTrunk",   0.0,    19836.0, 12786.0, 12914.0),
    ("Busway_Spine",        19836.0,19964.0, 4636.0,  12914.0),
    ("Busway_RowCD_W",      2500.0, 19836.0, 9986.0,  10114.0),
    ("Busway_RowCD_E",      19964.0,22200.0, 9986.0,  10114.0),
    ("Busway_RowAB_W",      2500.0, 19836.0, 4636.0,  4764.0),
    ("Busway_RowAB_E",      19964.0,22200.0, 4636.0,  4764.0),
]
# CHW main DN100 insulated OD168.3.  Stored as (name, axis, x_center, y_center/endpoints...)
# For axis 'X': (x0,x1,ycenter); for axis 'Y': (y0,y1,xcenter), all centered at CHW_ZC.
CHW_SEGS = [
    # Spine shifted west so its east tangent is x=1800 (row west edge).
    ("CHW_Entry",       "X", 0.0,     1631.70, 12500.0),
    ("CHW_Spine",       "Y", 2200.0,  12584.15, 1715.85),
    ("CHW_RowAB_Header","X", 1800.0,  25715.85, 4200.0),
    ("CHW_RowCD_Header","X", 1800.0,  19500.0, 9868.0),
    ("CHW_Tap_CRAH02",  "Y", 2200.0,  4115.85,  9600.0),
    ("CHW_Tap_CRAH03",  "Y", 2200.0,  4115.85,  17400.0),
    ("CHW_Tap_CRAH04",  "Y", 2200.0,  4284.15,  25800.0),
]
# CHW_Spine runs y=2200..12584.15 at x=1715.85 and is also the CRAH-01
# perimeter tap (endpoint 1715.85,2200 reaches CRAH-01 within 2500 mm).

# ----------------------------------------------------------------------------
# IFC helpers
# ----------------------------------------------------------------------------
f = ifcopenshell.file(schema="IFC4")
_guid_counter = [0]
def dguid(key=None):
    _guid_counter[0] += 1
    k = key if key is not None else f"dcm-hall-seed005-{_guid_counter[0]}"
    h = uuid.uuid5(uuid.NAMESPACE_URL, k).hex
    return ifcopenshell.guid.compress(h)

def api(usecase, **kwargs):
    return ifcopenshell.api.run(usecase, f, **kwargs)

# Project / units / spatial hierarchy
project = api("root.create_entity", ifc_class="IfcProject", name="Meridian Data Center Phase 1 - Data Hall 1")
project.GlobalId = dguid("project")
length_unit = api("unit.add_si_unit", unit_type="LENGTHUNIT", prefix="MILLI")
area_unit = api("unit.add_si_unit", unit_type="AREAUNIT")
vol_unit = api("unit.add_si_unit", unit_type="VOLUMEUNIT")
angle_unit = api("unit.add_si_unit", unit_type="PLANEANGLEUNIT")
api("unit.assign_unit", units=[length_unit, area_unit, vol_unit, angle_unit])
f.by_type("IfcUnitAssignment")[0].Units = [length_unit, area_unit, vol_unit, angle_unit]
site = api("root.create_entity", ifc_class="IfcSite", name="Meridian Site")
building = api("root.create_entity", ifc_class="IfcBuilding", name="Data Hall 1")
storey = api("root.create_entity", ifc_class="IfcBuildingStorey", name="Data Hall 1")
storey.Elevation = 0.0
api("aggregate.assign_object", products=[site], relating_object=project)
api("aggregate.assign_object", products=[building], relating_object=site)
api("aggregate.assign_object", products=[storey], relating_object=building)
for sp in (site, building, storey):
    api("geometry.edit_object_placement", product=sp, matrix=np.eye(4))

ctx = f.create_entity("IfcGeometricRepresentationContext",
                      ContextType="Model", CoordinateSpaceDimension=3,
                      Precision=1.0e-4,
                      WorldCoordinateSystem=f.create_entity("IfcAxis2Placement3D",
                          f.create_entity("IfcCartesianPoint", (0.0, 0.0, 0.0)), None, None))
body_ctx = f.create_entity("IfcGeometricRepresentationSubContext",
                           ContextIdentifier="Body", ContextType="Model",
                           ParentContext=ctx, TargetView="MODEL_VIEW")
ctx.TrueNorth = f.create_entity("IfcDirection", (0.0, 1.0))
project.RepresentationContexts = [ctx]

ALL_ELEMENTS = []
ELEMENT_INDEX = {}

def add_element(ifc_class, predefined_type, name, object_type, profile_pts_mm,
                depth_mm, matrix_si, tag=None, description=None, gkey=None):
    """Create one extruded 2-D profile solid, assign placement (metres), contain later."""
    pts = [(float(x) / 1000.0, float(y) / 1000.0) for (x, y) in profile_pts_mm]
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    prof = api("profile.add_arbitrary_profile", profile=pts)
    shape = api("geometry.add_profile_representation", context=body_ctx,
                profile=prof, depth=float(depth_mm) / 1000.0, cardinal_point=None)
    el = api("root.create_entity", ifc_class=ifc_class,
             predefined_type=predefined_type, name=name)
    el.GlobalId = dguid(gkey or name)
    if object_type is not None:
        el.ObjectType = object_type
    if tag is not None:
        el.Tag = tag
    if description is not None:
        el.Description = description
    api("geometry.assign_representation", product=el, representation=shape)
    api("geometry.edit_object_placement", product=el, matrix=matrix_si)
    ALL_ELEMENTS.append(el)
    ELEMENT_INDEX[name] = el
    return el

def rotz_matrix(tx_mm, ty_mm, tz_mm=0.0, deg=0.0):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4)
    m[0,0], m[0,1] = c, -s
    m[1,0], m[1,1] = s,  c
    m[0,3], m[1,3], m[2,3] = tx_mm / 1000.0, ty_mm / 1000.0, tz_mm / 1000.0
    return m

def box_add(ifc_class, predefined, name, object_type, x0, x1, y0, y1, z0, z1,
            rot_deg=0.0, tag=None, description=None, gkey=None):
    """Axis-aligned box, local footprint centred on placement origin, Z extrusion."""
    w = x1 - x0
    d = y1 - y0
    prof = [(-w/2.0, -d/2.0), (w/2.0, -d/2.0), (w/2.0, d/2.0), (-w/2.0, d/2.0)]
    mat = rotz_matrix((x0 + x1)/2.0, (y0 + y1)/2.0, z0, rot_deg)
    return add_element(ifc_class, predefined, name, object_type, prof,
                       z1 - z0, mat, tag=tag, description=description, gkey=gkey)

def polygon_prism_add(ifc_class, predefined, name, object_type, pts_mm, z0, z1,
                      tag=None, description=None, gkey=None):
    mat = np.eye(4)
    mat[2,3] = z0 / 1000.0
    return add_element(ifc_class, predefined, name, object_type, pts_mm,
                       z1 - z0, mat, tag=tag, description=description, gkey=gkey)

def circle_poly(r, n=24):
    return [(r * math.cos(2.0 * math.pi * i / n),
             r * math.sin(2.0 * math.pi * i / n)) for i in range(n)]

def pipe_add(axis, name, a0, a1, c_other, r=CHW_R, zc=CHW_ZC,
             ifc_class="IfcPipeSegment", predefined="RIGIDSEGMENT",
             object_type="ChilledWaterPipe", tag="CHW-1", description=None, gkey=None):
    """Add a horizontal cylindrical pipe segment (polygon 24-gon profile).
    axis 'X': runs x=a0..a1 at y=c_other, z=zc. axis 'Y': y=a0..a1 at x=c_other."""
    prof = circle_poly(r)
    L = a1 - a0
    if axis == "X":
        # local X->world Y, local Y->world Z, local Z->world X
        m = np.eye(4)
        m[:3,0] = [0.0, 1.0, 0.0]
        m[:3,1] = [0.0, 0.0, 1.0]
        m[:3,2] = [1.0, 0.0, 0.0]
        m[:3,3] = [a0/1000.0, c_other/1000.0, zc/1000.0]
    elif axis == "Y":
        # local X->world X, local Y->world -Z, local Z->world Y
        m = np.eye(4)
        m[:3,0] = [1.0, 0.0, 0.0]
        m[:3,1] = [0.0, 0.0, -1.0]
        m[:3,2] = [0.0, 1.0, 0.0]
        m[:3,3] = [c_other/1000.0, a0/1000.0, zc/1000.0]
    else:
        raise ValueError(axis)
    return add_element(ifc_class, predefined, name, object_type, prof, L, m,
                       tag=tag, description=description, gkey=gkey)

# Pset helper
def add_pset(el, pset_name, props):
    pset = api("pset.add_pset", product=el, name=pset_name)
    clean = {}
    for k, v in props.items():
        if v is None:
            continue
        if isinstance(v, np.generic):
            v = v.item()
        clean[str(k)] = v
    if clean:
        api("pset.edit_pset", pset=pset, properties=clean)
    return pset

# ----------------------------------------------------------------------------
# Building background
# ----------------------------------------------------------------------------
access_floor = polygon_prism_add("IfcSlab", "FLOOR", "AccessFloor_35mm", "AccessFloor",
                                 ROOM, ACCESS_FLOOR_BOTTOM, FF, tag="AF-35")
add_pset(access_floor, "Pset_DCM_AccessFloor", {
    "PanelThickness_mm": ACCESS_FLOOR_THK, "TopElevation_mm": FF,
    "UndersideElevation_mm": ACCESS_FLOOR_BOTTOM, "TileGrid_mm": TILE,
    "TileGridOrigin": "SW_INTERNAL_CORNER", "PlenumHeight_mm": 565.0,
    "TopClearanceBelowPanel_mm": 20.0,
})
struct_slab = polygon_prism_add("IfcSlab", "BASESLAB", "StructuralSlab", "StructuralSlab",
                                ROOM, STRUCT_SLAB_TOP - STRUCT_SLAB_THICK, STRUCT_SLAB_TOP,
                                tag="SS-01")
add_pset(struct_slab, "Pset_DCM_StructuralSlab", {"TopElevation_mm": STRUCT_SLAB_TOP})
ceil_slab = polygon_prism_add("IfcSlab", "ROOF", "CeilingSlab", "CeilingSlab",
                              ROOM, CEILING_SOFFIT, CEILING_SOFFIT + CEILING_SLAB_THICK,
                              tag="CS-01")
add_pset(ceil_slab, "Pset_DCM_CeilingSlab", {"SoffitElevation_mm": CEILING_SOFFIT})

# Columns
for ci, (cx, cy) in enumerate(sorted(COL_CENTERS, key=lambda p: (p[1], p[0])), start=1):
    tag = f"COL-{ci:02d}"
    col = box_add("IfcColumn", "USERDEFINED", tag, "StructuralColumn",
                  cx - COL_SIZE/2, cx + COL_SIZE/2,
                  cy - COL_SIZE/2, cy + COL_SIZE/2,
                  FF, CEILING_SOFFIT, tag=tag)
    add_pset(col, "Pset_DCM_Column", {
        "Tag": tag, "GridX_mm": cx, "GridY_mm": cy,
        "SectionWidth_mm": COL_SIZE, "SectionDepth_mm": COL_SIZE,
        "BaseElevation_mm": FF, "TopElevation_mm": CEILING_SOFFIT,
        "StructuralGrid_mm": 7200.0, "GridOffsetFromTileGrid_mm": -150.0,
    })

# Racks, in-row CRAHs, row parsing
def tile_col_letters(j0):
    """0-based tile column index -> drawing two-letter column address (A=0 -> D at 3, AA=26, AJ=35)."""
    n = int(j0) + 1
    out = []
    while n > 0:
        n -= 1
        out.append(chr(ord("A") + (n % 26)))
        n //= 26
    return "".join(reversed(out))

row_tags = {"A": [], "B": [], "C": [], "D": []}
cra_accum = {}
perim_crah_defs = list(PERIM_CRAH)
for row in ("A", "B", "C", "D"):
    rd = ROW_DEFS[row]
    yc = rd["y"]; depth = rd["depth"]; facing = rd["facing"]
    rot = 0.0 if facing == "SOUTH" else 180.0
    x = ROW_X0
    rack_num = 0
    cuh_num = 0
    for tok in rd["seq"]:
        if tok == "CU":
            cuh_num += 1
            w = 600.0
            tag = f"CRAH-{row}{cuh_num:02d}"
            crah = box_add("IfcUnitaryEquipment", "USERDEFINED", tag, "CRAH",
                           x, x + w, yc - depth/2.0, yc + depth/2.0,
                           FF, CRAH_HEIGHT, rot_deg=rot, tag=tag)
            add_pset(crah, "Pset_DCM_CRAH", {
                "Tag": tag, "Placement": "IN_ROW", "ServedRow": row,
                "Width_mm": w, "Depth_mm": depth, "Height_mm": CRAH_HEIGHT,
                "Capacity_kW": 50, "Airflow_m3h": 9000, "FrontFacing": facing,
                "FacingRotation_deg": rot, "Service": "Chilled Water, DN50",
                "CHWBranchDN": "DN50",
            })
            row_tags[row].append(tag)
            cra_accum.setdefault(row, []).append((tag, x, x+w))
            x += w
        elif tok == "SP":
            x += 600.0
        elif tok == "CA":
            # cross-aisle east edge common x=12600; west edge steps with bays
            x = CA_EAST
        elif tok[0].isdigit() and tok[1:].split("-")[0] in CAB_WIDTH:
            m = __import__("re").match(r"^(\d+)(C1|C2|N1|N2)$", tok)
            count = int(m.group(1)); typ = m.group(2)
            w = CAB_WIDTH[typ]
            for _ in range(count):
                rack_num += 1
                tag = f"RACK-{row}{rack_num:02d}"
                rack = box_add("IfcFurniture", "USERDEFINED", tag, "Rack",
                               x, x + w, yc - depth/2.0, yc + depth/2.0,
                               FF, RACK_HEIGHT, rot_deg=rot, tag=tag)
                tile_col = int(math.floor((x + 0.1) / TILE))
                tile_row = int(math.floor((yc - depth/2.0 + 0.1) / TILE)) + 1
                add_pset(rack, "Pset_DCM_Rack", {
                    "Tag": tag, "Row": row, "Type": typ,
                    "Width_mm": w, "Depth_mm": depth, "Height_mm": RACK_HEIGHT,
                    "RU": 42, "FrontFacing": facing, "FacingRotation_deg": rot,
                    "Load_kW": RACK_LOAD_KW, "Load_kg": RACK_LOAD_KG,
                    "TileAddress": f"{tile_col_letters(tile_col)}{tile_row:02d}",
                    "RowCentrelineY_mm": yc,
                })
                row_tags[row].append(tag)
                x += w
        elif tok in CAB_WIDTH:
            w = CAB_WIDTH[tok]
            rack_num += 1
            tag = f"RACK-{row}{rack_num:02d}"
            rack = box_add("IfcFurniture", "USERDEFINED", tag, "Rack",
                           x, x + w, yc - depth/2.0, yc + depth/2.0,
                           FF, RACK_HEIGHT, rot_deg=rot, tag=tag)
            tile_col = int(math.floor((x + 0.1) / TILE))
            tile_row = int(math.floor((yc - depth/2.0 + 0.1) / TILE)) + 1
            add_pset(rack, "Pset_DCM_Rack", {
                "Tag": tag, "Row": row, "Type": tok,
                "Width_mm": w, "Depth_mm": depth, "Height_mm": RACK_HEIGHT,
                "RU": 42, "FrontFacing": facing, "FacingRotation_deg": rot,
                "Load_kW": RACK_LOAD_KW, "Load_kg": RACK_LOAD_KG,
                "TileAddress": f"{tile_col_letters(tile_col)}{tile_row:02d}",
                "RowCentrelineY_mm": yc,
            })
            row_tags[row].append(tag)
            x += w
        elif "-" in tok:
            # omitted structure bay(s), e.g. 2-600 (two 600 bays = 1200)
            m = __import__("re").match(r"^(\d+)-(\d+)$", tok)
            if m:
                x += int(m.group(1)) * float(m.group(2))
            else:
                x += float(tok[1:])
        else:
            raise ValueError("Unknown row token " + tok)
    # verify row sequence extents
    expected_end = {"A": 21600.0, "B": 22200.0, "C": 21800.0, "D": 22200.0}[row]
    assert abs(x - expected_end) < 0.01, (row, x, expected_end)

# Perimeter CRAHs
for tag, x0, w, tile in PERIM_CRAH:
    rot = 180.0  # front NORTH (local -Y -> +Y)
    y0 = 0.0; y1 = PERIM_CRAH_DEPTH
    crah = box_add("IfcUnitaryEquipment", "USERDEFINED", tag, "CRAH",
                   x0, x0 + w, y0, y1, FF, CRAH_HEIGHT, rot_deg=rot, tag=tag)
    add_pset(crah, "Pset_DCM_CRAH", {
        "Tag": tag, "Placement": "PERIMETER", "ServedRow": "",
        "Width_mm": w, "Depth_mm": PERIM_CRAH_DEPTH, "Height_mm": CRAH_HEIGHT,
        "Capacity_kW": 100, "Airflow_m3h": 20000, "FrontFacing": "NORTH",
        "FacingRotation_deg": rot, "Service": "Chilled Water, DN100",
        "CHWBranchDN": "DN100", "TileAddress": tile,
    })

# PDUs
for tag, x0, x1, y0, y1, front, serves, tile in PDU_DEFS:
    rot = 0.0 if front == "SOUTH" else 180.0
    pdu = box_add("IfcElectricDistributionBoard", "USERDEFINED", tag, "PDU",
                  x0, x1, y0, y1, FF, PDU_HEIGHT, rot_deg=rot, tag=tag)
    add_pset(pdu, "Pset_DCM_PDU", {
        "Tag": tag, "ServesRow": serves, "Width_mm": x1 - x0,
        "Depth_mm": y1 - y0, "Height_mm": PDU_HEIGHT, "Rating_kVA": 225,
        "FrontFacing": front, "FacingRotation_deg": rot,
        "WorkingSpace_mm": PDU_WORKING_SPACE,
        "DedicatedElectricalSpaceAbove_mm": PDU_DEDICATED_ABOVE,
        "TileAddress": tile, "TopElevation_mm": PDU_HEIGHT,
    })

# Containment CAC-BC roof panels and end doors
for pi, (x0, x1) in enumerate(ROOF_PANELS, start=1):
    tag = f"CAC-BC-P{pi}"
    rp = box_add("IfcCovering", "USERDEFINED", tag, "ContainmentRoof",
                 x0, x1, CONTAINMENT_Y0, CONTAINMENT_Y1,
                 CONTAINMENT_Z0, CONTAINMENT_Z1, tag=tag)
    add_pset(rp, "Pset_DCM_Containment", {
        "Tag": "CAC-BC", "PanelIndex": pi, "Contains": "ROWS B / C",
        "RoofWidth_mm": CONTAINMENT_Y1 - CONTAINMENT_Y0,
        "RoofThickness_mm": CONTAINMENT_Z1 - CONTAINMENT_Z0,
        "RoofUnderside_mm": CONTAINMENT_Z0,
        "PanelStartX_mm": x0, "PanelEndX_mm": x1,
        "DoorThickness_mm": DOOR_THK, "DoorHeight_mm": DOOR_H,
    })
for di, (x0, x1) in enumerate(DOOR_X, start=1):
    tag = f"CAC-BC-DOOR-{di}"
    door = box_add("IfcDoor", "DOOR", tag, "ContainmentDoor",
                   x0, x1, DOOR_Y0, DOOR_Y1, FF, DOOR_H, tag=tag)
    door.OverallHeight = DOOR_H
    door.OverallWidth = DOOR_Y1 - DOOR_Y0
    door.OperationType = "NOTDEFINED"
    add_pset(door, "Pset_DCM_ContainmentDoor", {
        "Tag": tag, "Thickness_mm": DOOR_THK, "Height_mm": DOOR_H,
        "Width_mm": DOOR_Y1 - DOOR_Y0, "Contains": "COLD AISLE B/C",
    })

# Sprinkler heads (IfcFireSuppressionTerminal / SPRINKLER)
head_counter = 0
all_head_info = []
for y_base in [1250.0 + 2500.0 * k for k in range(10)]:
    for x_base in [1250.0 + 2500.0 * k for k in range(11)]:
        if not _inside_room(x_base, y_base):
            continue
        x, y = CEILING_HEADS_MANUAL_RELOC.get((x_base, y_base), (x_base, y_base))
        head_counter += 1
        tag = f"SH-C-{head_counter:03d}"
        head = add_element("IfcFireSuppressionTerminal", "SPRINKLER", tag, "SprinklerHead",
                           circle_poly(40.0, 16), 20.0,
                           rotz_matrix(x, y, DEFLECTOR_ELEV),
                           tag=tag)
        add_pset(head, "Pset_DCM_Sprinkler", {
            "Tag": tag, "HeadType": "CEILING_PENDENT",
            "DeflectorElevation_mm": DEFLECTOR_ELEV,
            "Mounting": "CEILING_SLAB_SOFFIT",
            "StandoffBelowDeflector_mm": SPRINKLER_STANDOFF,
            "Relocated": (x_base, y_base) != (x, y),
            "GridX_mm": x_base, "GridY_mm": y_base,
        })
        all_head_info.append((tag, "CEILING", x, y, DEFLECTOR_ELEV))
assert head_counter == 94, head_counter
for i, x in enumerate(IN_AISLE_HEADS_X, start=1):
    tag = f"SH-I-{i:03d}"
    head = add_element("IfcFireSuppressionTerminal", "SPRINKLER", tag, "SprinklerHead",
                       circle_poly(40.0, 16), 20.0,
                       rotz_matrix(x, IN_AISLE_HEADS_Y, IN_AISLE_DEFLECTOR_ELEV),
                       tag=tag)
    add_pset(head, "Pset_DCM_Sprinkler", {
        "Tag": tag, "HeadType": "IN_AISLE_UNDER_CONTAINMENT_ROOF",
        "DeflectorElevation_mm": IN_AISLE_DEFLECTOR_ELEV,
        "Mounting": "CONTAINMENT_ROOF_SOFFIT",
        "ContainmentRoofUnderside_mm": CONTAINMENT_Z0,
        "DropBelowRoof_mm": CONTAINMENT_Z0 - IN_AISLE_DEFLECTOR_ELEV,
        "StandoffBelowDeflector_mm": SPRINKLER_STANDOFF,
    })
    all_head_info.append((tag, "IN_AISLE", x, IN_AISLE_HEADS_Y, IN_AISLE_DEFLECTOR_ELEV))

# ----------------------------------------------------------------------------
# MEP routes (under-floor plenum)
# ----------------------------------------------------------------------------
tray_defs = []   # store geometry for psets/clearances
for (name, x0, x1, y0, y1) in TRAY_SEGS:
    length_x = x1 - x0; length_y = y1 - y0
    axis = "X" if length_x >= length_y else "Y"
    length = max(length_x, length_y)
    el = box_add("IfcCableCarrierSegment", "CABLELADDERSEGMENT", name, "CableTray",
                 x0, x1, y0, y1, TRAY_Z_BOT, TRAY_Z_TOP, tag="CT-1",
                 description="CT-1 telecom cable tray 683x127 (610 nominal ladder)")
    add_pset(el, "Pset_DCM_Service", {
        "Service": "Telecom", "ServiceCode": "CT-1", "ElementRole": "CableTray",
        "SectionWidth_mm": TRAY_W, "SectionHeight_mm": TRAY_H,
        "Zone": "UNDER_FLOOR_PLENUM", "Axis": axis,
        "CenterElevation_mm": (TRAY_Z_TOP + TRAY_Z_BOT) / 2.0,
        "TopElevation_mm": TRAY_Z_TOP, "BottomElevation_mm": TRAY_Z_BOT,
        "CenterlineLength_mm": length, "UnderfloorLength_mm": length,
        "OverheadLength_mm": 0.0,
        "SeparationFromPower_mm": 300.0,
    })
    tray_defs.append((name, x0, x1, y0, y1, axis, length, el))

bus_defs = []
for (name, x0, x1, y0, y1) in BUS_SEGS:
    lx = x1 - x0; ly = y1 - y0
    axis = "X" if lx >= ly else "Y"
    length = max(lx, ly)
    el = box_add("IfcCableSegment", "BUSBARSEGMENT", name, "Busway",
                 x0, x1, y0, y1, BUS_Z_BOT, BUS_Z_TOP, tag="BW-1",
                 description="BW-1 power busway 128x147")
    add_pset(el, "Pset_DCM_Service", {
        "Service": "Power", "ServiceCode": "BW-1", "ElementRole": "Busway",
        "SectionWidth_mm": BUS_W, "SectionHeight_mm": BUS_H,
        "Zone": "UNDER_FLOOR_PLENUM", "Axis": axis,
        "CenterElevation_mm": (BUS_Z_TOP + BUS_Z_BOT) / 2.0,
        "TopElevation_mm": BUS_Z_TOP, "BottomElevation_mm": BUS_Z_BOT,
        "CenterlineLength_mm": length, "UnderfloorLength_mm": length,
        "OverheadLength_mm": 0.0,
        "SupportSpacingMax_mm": BUS_SUPPORT_MAX,
        "SeparationFromTelecom_mm": 300.0,
    })
    bus_defs.append((name, x0, x1, y0, y1, axis, length, el))

chw_defs = []
for spec in CHW_SEGS:
    name, axis, a0, a1, cother = spec
    length = a1 - a0
    el = pipe_add(axis, name, a0, a1, cother, r=CHW_R, zc=CHW_ZC,
                  tag="CHW-1", description="CHW-1 DN100 insulated, OD168.3")
    if axis == "X":
        x0, x1, y0, y1 = a0, a1, cother - CHW_R, cother + CHW_R
    else:
        x0, x1, y0, y1 = cother - CHW_R, cother + CHW_R, a0, a1
    add_pset(el, "Pset_DCM_Service", {
        "Service": "ChilledWater", "ServiceCode": "CHW-1", "ElementRole": "Pipe",
        "PipeDN": "DN100", "BareOD_mm": 114.3, "InsulationThickness_mm": 25.0,
        "OuterDiameter_mm": CHW_OD, "SectionWidth_mm": CHW_OD,
        "SectionHeight_mm": CHW_OD, "Zone": "UNDER_FLOOR_PLENUM", "Axis": axis,
        "CenterElevation_mm": CHW_ZC, "TopElevation_mm": CHW_Z_TOP,
        "BottomElevation_mm": CHW_Z_BOT,
        "CenterlineLength_mm": length, "UnderfloorLength_mm": length,
        "OverheadLength_mm": 0.0,
    })
    chw_defs.append((name, x0, x1, y0, y1, axis, length, el))

# Busway supports every <=1400 mm along horizontal/vertical straight segments
# Small support blocks below busway bottom, resting on slab top (no volume overlap).
support_count = 0
support_boxes = []
def add_support(x0, x1, y0, y1):
    global support_count
    # skip if overlapping an existing support footprint (>2 mm)
    for (ax0, ax1, ay0, ay1) in support_boxes:
        if min(x1, ax1) - max(x0, ax0) > 2.0 and min(y1, ay1) - max(y0, ay0) > 2.0:
            return
    support_count += 1
    tag = f"SUP-BW-{support_count:03d}"
    el = box_add("IfcBuildingElementProxy", "USERDEFINED", tag, "Support_Busway_Hanger",
                 x0, x1, y0, y1, STRUCT_SLAB_TOP, BUS_Z_BOT, tag=tag)
    add_pset(el, "Pset_DCM_Support", {
        "Tag": tag, "SupportedService": "BW-1", "SupportSpacingMax_mm": BUS_SUPPORT_MAX,
        "SupportType": "Underfloor_Busway_Support",
    })
    support_boxes.append((x0, x1, y0, y1))

# Distribute supports along each busway segment at <=1400 mm (segment-local)
for (name, x0, x1, y0, y1, axis, length, el) in bus_defs:
    if axis == "X":
        ### place at <=1400 from both ends
        n = max(1, int(math.ceil(length / 1400.0)))
        for k in range(n + 1):
            cx = x0 + length * k / n
            cx = min(max(cx, x0 + 30.0), x1 - 30.0)
            add_support(cx - 30.0, cx + 30.0, y0, y1)
    else:
        n = max(1, int(math.ceil(length / 1400.0)))
        for k in range(n + 1):
            cy = y0 + length * k / n
            cy = min(max(cy, y0 + 30.0), y1 - 30.0)
            add_support(x0, x1, cy - 30.0, cy + 30.0)

# ----------------------------------------------------------------------------
# Explicit service termination points (diagnostic, non-service proxy elements)
# ----------------------------------------------------------------------------
# Placed in the lowest clear strip of the plenum (z -599..-580, below busway
# bottom -557 and 1 mm above slab top -600), away from supports/services.
termination_count = 0
def add_termination(service, target, x, y):
    global termination_count
    termination_count += 1
    tag = f"TERM-{service}-{target}"
    el = box_add("IfcBuildingElementProxy", "USERDEFINED", tag,
                 f"Termination_{service}", x-25.0, x+25.0, y-25.0, y+25.0, -599.0, -580.0, tag=tag)
    add_pset(el, "Pset_DCM_Termination", {
        "Tag": tag, "Service": service, "Serves": target,
        "TerminationType": "Drop_Tap_Termination", "PlanX_mm": x, "PlanY_mm": y,
    })
    return el

for row, yc in (("A", 3000.0), ("B", 5935.0), ("C", 8400.0), ("D", 11335.0)):
    add_termination("Telecom", f"Row_{row}", 10800.0, yc)
for tag, x0, x1, y0, y1, front, serves, tile in PDU_DEFS:
    add_termination("Power", tag, (x0+x1)/2.0, (y0+y1)/2.0)
# CHW terminations under each CRAH centre
for tag, x0, w, tile in PERIM_CRAH:
    add_termination("ChilledWater", tag, x0 + w/2.0, PERIM_CRAH_DEPTH/2.0)
for row in ("A", "B", "C", "D"):
    for (tag, xa, xb) in cra_accum.get(row, []):
        add_termination("ChilledWater", tag, (xa+xb)/2.0, ROW_DEFS[row]["y"])

# ----------------------------------------------------------------------------
# Clearance data / diagnostic properties
# ----------------------------------------------------------------------------
# Service top z values
service_specs = [
    ("Telecom", "Tray", TRAY_Z_TOP, tray_defs),
    ("Power", "Busway", BUS_Z_TOP, bus_defs),
    ("ChilledWater", "CHW", CHW_Z_TOP, chw_defs),
]

def point_in_plan_box(px, py, box):
    return box[0] <= px <= box[1] and box[2] <= py <= box[3]

# Attach per-head clearance values for each service that passes under the head
for (tag, htype, hx, hy, hz) in all_head_info:
    head_el = ELEMENT_INDEX[tag]
    vals = {}
    for service, short, ztop, defs in service_specs:
        passing = [d for d in defs if point_in_plan_box(hx, hy, d[1:5])]
        vals[f"{short}PassesUnder"] = bool(passing)
        # vertical clearance from top of service to sprinkler deflector
        vals[f"{short}Clearance_mm"] = round(hz - ztop, 2)
        if not passing:
            # record horizontal plan distance to nearest element of this service
            mind = min(math.hypot(max(d[1]-hx, 0.0, hx-d[2]), max(d[3]-hy, 0.0, hy-d[4])) for d in defs)
            vals[f"{short}PlanDistanceToNearest_mm"] = round(mind, 2)
    vals["MinServiceTopClearance_mm"] = round(min(
        hz - TRAY_Z_TOP, hz - BUS_Z_TOP, hz - CHW_Z_TOP), 2)
    add_pset(head_el, "Pset_DCM_Clearance", vals)

# PDU CHW vertical clearance (top of PDU to nearest CHW pipe vertically/near)
for tag, x0, x1, y0, y1, front, serves, tile in PDU_DEFS:
    pdu = ELEMENT_INDEX[tag]
    # nearest CHW element by plan box distance; vertical distance from PDU top down to pipe top
    best = None
    for d in chw_defs:
        dx = max(d[1] - x1, x0 - d[2], 0.0)
        dy = max(d[3] - y1, y0 - d[4], 0.0)
        horiz = math.hypot(dx, dy)
        # vertical gap between PDU top z=1959 and CHW top z=-220.85 (pipe below)
        vclear = PDU_HEIGHT - CHW_Z_TOP
        rec = (horiz, vclear, d[0])
        if best is None or rec < best:
            best = rec
    add_pset(pdu, "Pset_DCM_Clearance", {
        "CHWVerticalClearance_mm": round(PDU_HEIGHT - CHW_Z_TOP, 2),
        "DedicatedSpaceAbovePDU_mm": PDU_DEDICATED_ABOVE,
        "DedicatedSpaceTop_mm": PDU_HEIGHT + PDU_DEDICATED_ABOVE,
        "CHWPresentInDedicatedSpace": False,
        "NearestCHWSegment": best[2] if best else "",
        "NearestCHWPlanDistance_mm": round(best[0], 2) if best else -1,
    })

# Tray-busway pair separations: clear AABB gap on each axis; separation on any axis
def axis_gap(a0, a1, b0, b1):
    return max(0.0, max(b0 - a1, a0 - b1))

min_tb_sep = None
for tray in tray_defs:
    tx0, tx1, ty0, ty1 = tray[1:5]
    for bus in bus_defs:
        bx0, bx1, by0, by1 = bus[1:5]
        gx = axis_gap(tx0, tx1, bx0, bx1)
        gy = axis_gap(ty0, ty1, by0, by1)
        gz = axis_gap(TRAY_Z_BOT, TRAY_Z_TOP, BUS_Z_BOT, BUS_Z_TOP)
        sep = max(gx, gy, gz)
        if min_tb_sep is None or sep < min_tb_sep[0]:
            min_tb_sep = (sep, tray[0], bus[0], gx, gy, gz)
tray_per_min = {}
for tray in tray_defs:
    tx0, tx1, ty0, ty1 = tray[1:5]
    bestp = None
    for bus in bus_defs:
        bx0, bx1, by0, by1 = bus[1:5]
        gx = axis_gap(tx0, tx1, bx0, bx1); gy = axis_gap(ty0, ty1, by0, by1)
        gz = axis_gap(TRAY_Z_BOT, TRAY_Z_TOP, BUS_Z_BOT, BUS_Z_TOP)
        sep = max(gx, gy, gz)
        if bestp is None or sep < bestp[0]:
            bestp = (sep, bus[0], gx, gy, gz)
    tray_per_min[tray[0]] = bestp
    add_pset(tray[7], "Pset_DCM_Clearance", {
        "MinSeparationToBusway_mm": round(bestp[0], 2),
        "NearestBuswaySegment": bestp[1],
        "SeparationAxisGap_x_mm": round(bestp[2], 2),
        "SeparationAxisGap_y_mm": round(bestp[3], 2),
        "SeparationAxisGap_z_mm": round(bestp[4], 2),
    })
bus_per_min = {}
for bus in bus_defs:
    bx0, bx1, by0, by1 = bus[1:5]
    bestp = None
    for tray in tray_defs:
        tx0, tx1, ty0, ty1 = tray[1:5]
        gx = axis_gap(bx0, bx1, tx0, tx1); gy = axis_gap(by0, by1, ty0, ty1)
        gz = axis_gap(BUS_Z_BOT, BUS_Z_TOP, TRAY_Z_BOT, TRAY_Z_TOP)
        sep = max(gx, gy, gz)
        if bestp is None or sep < bestp[0]:
            bestp = (sep, tray[0], gx, gy, gz)
    bus_per_min[bus[0]] = bestp
    add_pset(bus[7], "Pset_DCM_Clearance", {
        "MinSeparationToTray_mm": round(bestp[0], 2),
        "NearestTraySegment": bestp[1],
        "SeparationAxisGap_x_mm": round(bestp[2], 2),
        "SeparationAxisGap_y_mm": round(bestp[3], 2),
        "SeparationAxisGap_z_mm": round(bestp[4], 2),
    })

# Service length summaries (geometry realised; also stored on storey)
under_tray = sum(d[6] for d in tray_defs)
under_bus = sum(d[6] for d in bus_defs)
under_chw = sum(d[6] for d in chw_defs)
add_pset(storey, "Pset_DCM_ServiceTotals", {
    "Telecom_UnderfloorLength_mm": round(under_tray, 1),
    "Telecom_OverheadLength_mm": 0.0,
    "Power_UnderfloorLength_mm": round(under_bus, 1),
    "Power_OverheadLength_mm": 0.0,
    "ChilledWater_UnderfloorLength_mm": round(under_chw, 1),
    "ChilledWater_OverheadLength_mm": 0.0,
    "TotalUnderfloorLength_mm": round(under_tray + under_bus + under_chw, 1),
    "TotalOverheadLength_mm": 0.0,
    "TrayBuswayMinSeparation_mm": round(min_tb_sep[0], 2),
    "BuswayMaxSupportSpacing_mm": BUS_SUPPORT_MAX,
    "BuswaySupportCount": support_count,
})

# ----------------------------------------------------------------------------
# Additional property aliases for the DCM modelling contract
# ----------------------------------------------------------------------------
CATEGORY_MAP = {
    "IfcFurniture": "Rack",
    "IfcUnitaryEquipment": "CRAH",
    "IfcElectricDistributionBoard": "PDU",
    "IfcColumn": "StructuralColumn",
    "IfcFireSuppressionTerminal": "SprinklerHead",
    "IfcCableCarrierSegment": "CableTray",
    "IfcCableSegment": "Busway",
    "IfcPipeSegment": "ChilledWaterPipe",
    "IfcCovering": "ContainmentRoof",
    "IfcDoor": "ContainmentDoor",
    "IfcSlab": "Slab",
    "IfcBuildingElementProxy": "Support",
}
for el in ALL_ELEMENTS:
    cat = el.ObjectType or CATEGORY_MAP.get(el.is_a(), el.is_a())
    common = {
        "Category": cat, "Tag": getattr(el, "Tag", None) or el.Name,
        "Name": el.Name, "IFCClass": el.is_a(),
        "ObjectType": getattr(el, "ObjectType", None),
        "PredefinedType": getattr(el, "PredefinedType", None),
        "Zone": "UNDER_FLOOR_PLENUM" if el in ELEMENT_INDEX.values() and el.is_a() in
                ("IfcCableCarrierSegment", "IfcCableSegment", "IfcPipeSegment") else "",
    }
    add_pset(el, "Pset_DCM_Element", {k: v for k, v in common.items() if v not in ("", None)})

# Rack / CRAH / PDU / sprinkler / containment / service property aliases
for el in f.by_type("IfcFurniture"):
    props = {p.Name: p.NominalValue.wrappedValue for rel in el.IsDefinedBy
             if rel.RelatingPropertyDefinition.is_a("IfcPropertySet") and rel.RelatingPropertyDefinition.Name == "Pset_DCM_Rack"
             for p in rel.RelatingPropertyDefinition.HasProperties if hasattr(p, "NominalValue")}
    add_pset(el, "Pset_DCM_Rack", {
        "RackTag": props.get("Tag"), "RackRow": props.get("Row"),
        "CabinetType": props.get("Type"), "Width": props.get("Width_mm"),
        "Depth": props.get("Depth_mm"), "Height": props.get("Height_mm"),
        "Facing": props.get("FrontFacing"), "RotationDeg": props.get("FacingRotation_deg"),
        "RackID": props.get("Tag"), "RowID": props.get("Row"), "Qty": 1,
        "FacingVectorX": 0.0,
        "FacingVectorY": (-1.0 if props.get("FrontFacing") == "SOUTH" else 1.0),
    })
for el in f.by_type("IfcUnitaryEquipment"):
    props = {p.Name: p.NominalValue.wrappedValue for rel in el.IsDefinedBy
             if rel.RelatingPropertyDefinition.is_a("IfcPropertySet") and rel.RelatingPropertyDefinition.Name == "Pset_DCM_CRAH"
             for p in rel.RelatingPropertyDefinition.HasProperties if hasattr(p, "NominalValue")}
    add_pset(el, "Pset_DCM_CRAH", {
        "CRAHTag": props.get("Tag"), "Type": props.get("Placement"),
        "PlanWidth": props.get("Width_mm"), "PlanDepth": props.get("Depth_mm"),
        "PlanHeight": props.get("Height_mm"), "Facing": props.get("FrontFacing"),
        "RotationDeg": props.get("FacingRotation_deg"),
        "Airflow_m3_h": props.get("Airflow_m3h"),
        "CHWService": props.get("Service"), "CRAHID": props.get("Tag"),
        "Capacity": props.get("Capacity_kW"), "Airflow": props.get("Airflow_m3h"),
        "Height": props.get("Height_mm"), "Width": props.get("Width_mm"),
        "Depth": props.get("Depth_mm"), "CHW_DN": props.get("CHWBranchDN"),
    })
for el in f.by_type("IfcElectricDistributionBoard"):
    props = {p.Name: p.NominalValue.wrappedValue for rel in el.IsDefinedBy
             if rel.RelatingPropertyDefinition.is_a("IfcPropertySet") and rel.RelatingPropertyDefinition.Name == "Pset_DCM_PDU"
             for p in rel.RelatingPropertyDefinition.HasProperties if hasattr(p, "NominalValue")}
    add_pset(el, "Pset_DCM_PDU", {
        "PDUTag": props.get("Tag"), "Row": props.get("ServesRow"),
        "PlanWidth": props.get("Width_mm"), "PlanDepth": props.get("Depth_mm"),
        "PlanHeight": props.get("Height_mm"), "Facing": props.get("FrontFacing"),
        "RotationDeg": props.get("FacingRotation_deg"),
        "WorkingSpace": props.get("WorkingSpace_mm"),
        "DedicatedSpace": props.get("DedicatedElectricalSpaceAbove_mm"),
        "PDUID": props.get("Tag"), "Serves": props.get("ServesRow"),
        "Rating": props.get("Rating_kVA"), "FrontFace": props.get("FrontFacing"),
        "WorkingSpace_mm": props.get("WorkingSpace_mm"),
        "Height": props.get("Height_mm"), "Width": props.get("Width_mm"),
        "Depth": props.get("Depth_mm"),
    })
for el in f.by_type("IfcFireSuppressionTerminal"):
    props = {p.Name: p.NominalValue.wrappedValue for rel in el.IsDefinedBy
             if rel.RelatingPropertyDefinition.is_a("IfcPropertySet") and rel.RelatingPropertyDefinition.Name == "Pset_DCM_Sprinkler"
             for p in rel.RelatingPropertyDefinition.HasProperties if hasattr(p, "NominalValue")}
    alias = dict(props)
    alias["Elevation_mm"] = props.get("DeflectorElevation_mm")
    alias["Type"] = props.get("HeadType")
    add_pset(el, "Pset_DCM_SprinklerHead", alias)
for el in f.by_type("IfcColumn"):
    props = {p.Name: p.NominalValue.wrappedValue for rel in el.IsDefinedBy
             if rel.RelatingPropertyDefinition.is_a("IfcPropertySet") and rel.RelatingPropertyDefinition.Name == "Pset_DCM_Column"
             for p in rel.RelatingPropertyDefinition.HasProperties if hasattr(p, "NominalValue")}
    add_pset(el, "Pset_DCM_Column", {
        "Size_mm": props.get("SectionWidth_mm"), "Height_mm": props.get("TopElevation_mm"),
        "Base_mm": props.get("BaseElevation_mm"), "Size": props.get("SectionWidth_mm"),
        "Height": props.get("TopElevation_mm"),
    })
for el in f.by_type("IfcCovering"):
    props = {p.Name: p.NominalValue.wrappedValue for rel in el.IsDefinedBy
             if rel.RelatingPropertyDefinition.is_a("IfcPropertySet") and rel.RelatingPropertyDefinition.Name == "Pset_DCM_Containment"
             for p in rel.RelatingPropertyDefinition.HasProperties if hasattr(p, "NominalValue")}
    aliases = dict(props)
    aliases.update({"RoofPanels": 4, "EndDoors": 4,
                    "RoofWidth": props.get("RoofWidth_mm"),
                    "RoofThickness": props.get("RoofThickness_mm"),
                    "RoofUnderside": props.get("RoofUnderside_mm"),
                    "DoorThk": props.get("DoorThickness_mm"),
                    "DoorHeight": props.get("DoorHeight_mm")})
    add_pset(el, "Pset_DCM_ContainmentRoof", aliases)
for el in list(f.by_type("IfcCableCarrierSegment")) + list(f.by_type("IfcCableSegment")) + list(f.by_type("IfcPipeSegment")):
    props = {p.Name: p.NominalValue.wrappedValue for rel in el.IsDefinedBy
             if rel.RelatingPropertyDefinition.is_a("IfcPropertySet") and rel.RelatingPropertyDefinition.Name == "Pset_DCM_Service"
             for p in rel.RelatingPropertyDefinition.HasProperties if hasattr(p, "NominalValue")}
    add_pset(el, "Pset_DCM_Service", {
        "ServiceName": props.get("Service"), "ServiceType": props.get("ElementRole"),
        "RouteType": props.get("ElementRole"), "Width_mm": props.get("SectionWidth_mm"),
        "Height_mm": props.get("SectionHeight_mm"),
        "Diameter_mm": props.get("OuterDiameter_mm"),
        "TopElevation": props.get("TopElevation_mm"),
        "BottomElevation": props.get("BottomElevation_mm"),
        "CenterElevation": props.get("CenterElevation_mm"),
        "Length_mm": props.get("CenterlineLength_mm"),
        "ZoneName": props.get("Zone"),
        "UnderFloor": True,
    })
    add_pset(el, "Pset_DCM_Route", {
        "Service": props.get("Service"), "Code": props.get("ServiceCode"),
        "Axis": props.get("Axis"), "Length_mm": props.get("CenterlineLength_mm"),
        "CenterElevation_mm": props.get("CenterElevation_mm"),
        "TopElevation_mm": props.get("TopElevation_mm"),
        "BottomElevation_mm": props.get("BottomElevation_mm"),
        "Zone": props.get("Zone"),
        "UnderfloorLength_mm": props.get("UnderfloorLength_mm"),
        "OverheadLength_mm": props.get("OverheadLength_mm"),
    })

# ----------------------------------------------------------------------------
# Spatial containment
# ----------------------------------------------------------------------------
rel = f.create_entity("IfcRelContainedInSpatialStructure",
                      GlobalId=dguid("containment-rel"),
                      OwnerHistory=None,
                      RelatingStructure=storey,
                      RelatedElements=list(ALL_ELEMENTS))
# ----------------------------------------------------------------------------
# Reconciliation log (all numeric drawing notes and how applied/addressed)
# ----------------------------------------------------------------------------
def build_reconciliation():
    entries = []
    def e(sheet, note, value, application, status="applied"):
        entries.append({"sheet": sheet, "note": note, "value": value,
                        "application": application, "status": status})
    # A-101
    e("A-101", "All dimensions in millimetres; do not scale", "mm",
      "All model geometry authored in mm literals; IFC project length unit = millimetre; ifcopenshell API calls use SI metres.")
    e("A-101", "Cabinet rows located on row centreline; width/depth/RU/qty per A-601", "centrelines y = 3000, 5935, 8400, 11335 mm",
      "Rows A/B/C/D modelled at these centrelines with schedule depths 1200/1070/1200/1070 mm; footprints centred on centrelines.")
    e("A-101", "Access floor tile grid 600 mm, origin SW internal corner; columns lettered, rows numbered; element address = tile of SW corner", "600 mm grid; origin (0,0)",
      "Tile grid used to set out rows/PDUs/perimeter CRAHs; first/last tile addresses cross-checked against schedule bay accumulation.")
    e("A-101", "Heavy line on cabinet row is front face; cold aisles blue, hot aisles pink; Class C: cold clear 1200, hot clear 1800", "Cold aisle B/C clear 1330 mm; hot aisles A/B and C/D",
      "Row facings set: A SOUTH, B NORTH, C SOUTH, D NORTH; containment only across B/C cold aisle. (Actual row spacing gives hot A/B 2935 c-c and hot C/D 2935 c-c).")
    e("A-101", "Rows broken by cross aisle per ANSI/BICSI 002 6.6.4.3 (16 m cap); east edge common, west edge steps; containment stops/restarts with door each side", "Cross aisle east edge x=12600 mm; west edges A=11000, B=11200, C=10800, D=11200 mm",
      "Bay sequences accumulated accordingly; four containment roof panels split around columns/cross aisle and four end doors modelled.")
    e("A-101", "Row is sequence of bays set out by accumulation west to east; heavy outline = 800 distributor; dashed = spare; CU = in-row cooling; SP = spare; -600/-800 bay omitted for structure", "Rack types C1/C2=600 wide, N1/N2=800 wide; row lengths A=19800, B=20400, C=20000, D=20400 mm incl. omitted bays",
      "Implemented literal bay sequences; 94 racks, 12 in-row CRAHs, 4 cross-aisle cut-outs, 4 spare positions and structure omissions modelled; omitted bays not filled by re-spacing.")
    e("A-101", "In-row CRAH units take full cabinet bay, are hatched, tagged CRAH-<row><nn>, face the way row faces, CHW consumers", "12 units at 600 mm bay width; 2000 mm height",
      "Modelled 3 in-row CRAHs per row at CU sequence positions with row facing; connected to CHW coverage within 2500 mm.")
    e("A-101", "East PDUs each set with front flush with front face of row it serves; vertical dimensions per 1/A-301", "PDU-01 A row front y=2400; PDU-02 B front y=6470; PDU-03 C front y=7800; PDU-04 D front y=11870",
      "PDUs located with front face flush to served row front; 762 x 813 x 1959 mm; front faces S/N/S/N.")
    e("A-101", "Structural grid dimensions 7050, 7200, 7200; 7200 grid offset 150 mm from floor tile grid", "Column centres x=7050/14250/21450; y=7050/14250/21450",
      "8 columns (600x600 full height 0..3050 mm) centred at grid intersections inside L-room; no cabinet/rack placed on conflicting grid; schedule omission bays used.")
    e("A-101", "Room outline 27000 x 24000 with 8400 x 8400 cut-out; no slab in cut-out", "Room polygon (0,0),(27000,0),(27000,15600),(18600,15600),(18600,24000),(0,24000)",
      "Access floor, structural slab and ceiling slab follow this L-shaped outline exactly.")
    e("A-101", "West service strip keep clear of cabinets; carries trunks and risers", "x<1800 west strip / entry at (0,12500)",
      "All service entry stubs and trunks enter at west wall and are routed in under-floor plenum clear of cabinets; no service penetrates background solids.")
    e("A-101", "PDU working space 900 mm clear at front per NFPA 70 110.26(A); future rows not in contract do not model", "900 mm working space; future area omitted",
      "PDUs placed with 900 mm working-space side clear of equipment; future cabinet rows not modelled.")
    # A-301
    e("A-301", "All elevations mm above finished floor; ±0 = top of access-floor panel", "FF=0; access panel top +0, 35 mm thick",
      "Used as vertical datum for all geometry and service elevations.")
    e("A-301", "Ceiling slab soffit +3050; minimum clear height 2600 (ANSI/TIA-942); sprinkler deflector plane 25.4 below soffit; 460 clear below deflector", "Soffit +3050; clear height 2600; deflector +3024.6; standoff bottom = 2564.6",
      "CONFLICT: 3024.6 - 460 = 2564.6 is 35.4 mm BELOW 2600 clear height, so no elevation is both above 2600 and below standoff. Resolution: all three services routed in under-floor plenum (<0), preserving 2600 overhead clear height and 460 mm standoff; A-602 diagram confirms 'no overhead pathway zone in this hall'.",
      "conflict_resolved")
    e("A-301", "Zone between min clear height and sprinkler standoff is overhead space; nothing may enter standoff zone under a head", "no positive-height band exists here",
      "No overhead service proposed; all routes under floor; vertical clearance at every head exceeds 460 mm (minimum ~1950 mm at in-aisle heads).",
      "conflict_resolved")
    e("A-301", "Access-floor plenum also available for pathways; top of any under-floor tray >=20 mm below underside floor panel per ANSI/TIA-942-B 8.6.2", "Underside panel -35; tray top <= -55; modelled tray top -60",
      "Tray top -60 mm gives 25 mm below underside panel; busway and CHW also kept below -35 mm (busway top -410, CHW top -220.85).")
    e("A-301", "Structural columns run from finished floor ±0 to soffit and are hard obstructions at every elevation", "Full height 0..3050 mm",
      "8 columns modelled full clear height; routes avoid column plan footprints (even though under-floor).")
    e("A-301", "Access floor is 35 mm panel, top ±0, following room outline; pedestals/plenum void not part of it", "35 mm thick; plenum 565 mm below",
      "Access floor slab modelled 35 mm thick over full L-shaped room; pedestals not modelled; 565 mm plenum left clear.")
    e("A-301", "2200 mm cabinet row height? (cabinet row beyond indicative; 2000 cabinet per dimension)", "Cabinet height 2000 mm; containment roof underside +2000; roof top +2055.5",
      "Racks/CRAHs/PDUs modelled from A-601 heights; containment roof underside 2000, thickness 55.5 -> top 2055.5.")
    e("A-301", "Containment at cabinet detail: roof width 1530, thickness 55.5; in-aisle head deflector +1890 (=110 below roof underside)", "Roof width 1530; THK 55.5; in-aisle deflector +1890",
      "Roof modelled y=6370..7900 (1530 wide, 100 overhang each side over 1330 aisle), z=2000..2055.5; 10 in-aisle heads at z=1890.")
    # A-601
    e("A-601", "Cabinet types: C1 600x1200, C2 600x1070, N1 800x1200, N2 800x1070; all 42RU, 2000 high, 8.0 kW, 1363 kg", "C1/C2=600 wide; N1/N2=800 wide; depth row dependent; height 2000",
      "94 racks modelled with exact footprints/types/facings; Pset_DCM_Rack records type, RU, load.")
    e("A-601", "Rack row facings: A SOUTH, B NORTH, C SOUTH, D NORTH", "S/N/S/N",
      "Each rack placed at footprint centre with Z rotation 0 (SOUTH, local front -Y) or 180 deg (NORTH); Pset records facing.")
    e("A-601", "Row first/last tile addresses and bay sequences", "A D05->AJ05; B D10->AI10; C D14->AH14; D D19->AK19 (envelope includes trailing omitted bays)",
      "Sequences parsed from literal tokens; row extents verified against tile addresses and x=1800 start / x=12600 cross-aisle east edge.")
    e("A-601", "CRAH schedule: perimeter 4 at tiles B01,P01,AC01,AQ01, plan 1200x900, height 2000, faces NORTH, CHW DN100; in-row A/C 600x1200, B/D 600x1070, height2000, CHW DN50", "16 CRAHs total",
      "4 perimeter and 12 in-row CRAHs modelled at schedule sizes/positions/facings; services reach all 16 within 2500 mm.")
    e("A-601", "PDU schedule 762x813, height 1959, 225 kVA, 900 front working space; tiles AN05,AM10,AL14,AO19; faces S/N/S/N", "4 PDUs",
      "PDUs modelled at measured plan x and front-flush y positions; height 1959; 1800 dedicated electrical space above each preserved free of CHW.")
    # A-602
    e("A-602", "Pathway section CT-1 telecom cable tray ladder 683 x 127; overhead or plenum; 300 from power", "683x127 mm; 300 mm separation",
      "Tray modelled 683 wide x 127 high in under-floor plenum; minimum horizontal separation to busway 324.5 mm (>300) on y axis at entry, min global 324.5 mm.")
    e("A-602", "Pathway section BW-1 power busway 128 x 147; overhead or plenum; support at 1500 max", "128x147 mm; supports <=1500 mm",
      "Busway modelled 128 wide x147 high under floor; under-floor supports modelled at <=1400 mm centres; max spacing note recorded.")
    e("A-602", "Pathway section CHW-1 steel pipe DN100 OD114.3, insulate 25 min", "OD114.3 bare; insulation 25 min -> coordinated OD168.3 (M-101)",
      "CHW modelled as insulated DN100 pipes with OD168.3 mm for clash/geometry; insulation 25 mm recorded.")
    e("A-602", "General construction data: FF ±0; top structural slab -600; access floor 35 THK; ceiling soffit +3050; min clear height 2600; sprinkler standoff 460", "Vertical datum set",
      "All datums applied; under-floor services occupy -600..-35 plenum, overhead zone left clear.")
    e("A-602", "Vertical budget note: standoff falls below clear height - no overhead pathway zone in this hall", "2564.6 < 2600",
      "Corroborates A-301 conflict; all routes placed in under-floor plenum; overhead services length 0.")
    e("A-602", "Cold-aisle containment schedule CAC-BC: rows B/C, 4 roof panels, roof width1530, thickness55.5, underside 2000, 4 end doors, door 60 x 2055.5", "4 panels, 4 doors",
      "4 roof panels modelled between columns at x 1800-6750, 7350-11400, 12600-13950, 14550-21000; 4 doors 60 thk x 1330 width x 2055.5 high at ends/break.")
    e("A-602", "Roof width 1530 is aisle width plus overhang onto cabinet tops each side, not aisle width", "Aisle clear 1330 (B front y=6470, C front y=7800); overhang 100 each side",
      "Roof y=6370..7900; contacts cabinet/CRAH tops at z=2000 (zero volume overlap); panel splits avoid column footprints.")
    # M-101
    e("M-101", "CHW supply and return entry 2 x DN100 at west wall marker; piped to every CRAH incl. perimeter gallery", "Entry at (0,12500); 16 CRAHs",
      "CHW network starts at entry (0,12500) under floor and reaches all 4 perimeter + 12 in-row CRAHs within 2500 mm; one connected network modelled as single service.")
    e("M-101", "Main size DN100 (NPS4), bare OD 114.3 mm; insulate 25 min; ASTM C585 jacket outside diameter over insulation 168.3 mm which must be coordinated for clash", "OD168.3 mm insulated",
      "All CHW main/header/tap elements modelled with OD168.3 mm (25.4 mm insulation counted); clash checks use insulated envelope.")
    e("M-101", "Run a header along every cabinet row to pick up in-row units; routing contractor to coordinate", "Row headers A/B and C/D under floor within 2500 mm",
      "Two shared underfloor headers cover all four rows (A/B header y=4200; C/D header y=9868) and all 16 CRAHs; elevation/zone explicit in psets.")
    e("M-101", "No piping within 1800 mm dedicated electrical space over PDU per NFPA 70 110.26(E)", "PDU top 1959; dedicated 1959..3759",
      "CHW routes are under floor (top -220.85) and do not enter 1959..3759 over any PDU footprint; PDU clearance diagnostic records 2179.85 mm.")
    e("M-101", "Structural columns run full height", "0..3050",
      "Columns modelled full height and avoided by all routes.")
    # E-101
    e("E-101", "Busway feed + telecom riser entry at west wall", "Entry marker (0,12500)",
      "Busway and tray each reach the entry marker within 350 mm (network solid closest distances 286/38.5 mm); staggered 710 mm in y to maintain separation.")
    e("E-101", "Busway enters room as shown and shall serve every cabinet row", "BW-1 serves rows A-D",
      "Busway headers at y=4700 (A/B) and y=10050 (C/D) cover >96% of each row extent within 2500 mm.")
    e("E-101", "Busway section 128 W x 147 H; support at 1500 mm maximum per NFPA 70 Art. 368", "128x147; support <=1500",
      "Modelled 128x147 under floor; supports placed at <=1400 mm along all runs; max support spacing 1400 mm recorded.")
    e("E-101", "Telecom cable tray 683 W x 127 H outside, 610 mm nominal ladder", "683x127 outside; 610 nominal ladder",
      "Tray clash envelope modelled at 683x127; 610 nominal ladder recorded in description/pset.")
    e("E-101", "Maintain 300 mm clear between telecom tray and busway on at least one axis per ANSI/TIA-942 7.3.1 Table 2", ">=300 mm clear on x or y axis",
      "Planar non-crossing under-floor layout: min AABB separation 324.5 mm (y at entry); min x separation at spine crossings 336 mm; min y separation between row headers 394.5 mm.")
    e("E-101", "1800 mm above each PDU over full footprint is dedicated electrical space; no piping in it", "1800 mm above PDU top 1959 = 3759",
      "CHW stays below floor; dedicated space clear; verified in PDU Pset_DCM_Clearance.")
    e("E-101", "900 mm working space clear at every PDU front", "900 mm front clearance",
      "PDU positions leave 900 mm working-space side clear of racks/columns/routes.")
    # F-101
    e("F-101", "94 ceiling heads and 10 in-aisle heads; 104 total", "104 heads",
      "All 104 heads modelled: 94 IfcFireSuppressionTerminal ceiling pendents at z=3024.6 and 10 in-aisle heads at z=1890 under containment roof.")
    e("F-101", "Ceiling heads on grid shown; head interrupted by structure relocated to nearest clear tile, not omitted", "drawn grid 2500x2500; 7 plan relocations",
      "Ceiling grid modelled x=1250+2500k, y=1250+2500k inside L-room; 7 drawn relocations used: upper rows x16250->17350 (4 heads); row y13750 x18750/23750/26250 -> y14350 (3 heads).")
    e("F-101", "Coverage check table: spacing X 1100, Y 600; area/head 0.7 m2; 94 ceiling heads", "Table 1100x600 vs drawn 2500x2500 grid",
      "CONFLICT: table values imply ~0.66 m2/head but drawn 94-head 2500 grid over 577.4 m2 gives ~5.6 m2/head; comments also say head relocated so grid irregular. Resolution: plan head coordinates/count (94 ceiling +10 in-aisle) modelled literally from F-101 plan; table discrepancy logged.",
      "conflict_resolved")
    e("F-101", "Deflector elevation per 1/A-301; maintain 460 mm clear below every deflector; nothing routed in that zone per ANSI/TIA-942", "Ceiling deflector +3024.6; in-aisle +1890; standoff 460",
      "No service in 0..3050 overhead; all under floor; vertical clearance to service tops >=1950 mm at in-aisle heads and >=3084.6 mm at ceiling heads.")
    e("F-101", "Protection area 20.9 m2/head max and 4600 mm max spacing per NFPA 13 Table 10.2.4.2.1(a)", "2500 mm drawn spacing; <=4600; area/head <=20.9",
      "Drawn spacing 2500 mm and 94 ceiling heads satisfy 4600 mm max spacing and 20.9 m2 max; verified count/coordinates.")
    e("F-101", "No sprinklers below access floor", "No under-floor heads",
      "No sprinklers placed below FF; all 104 heads above floor (ceiling/containment roof).")
    e("F-101", "Solid heads are in-aisle line under cold-aisle containment roof; roof fixed obstruction >1200 wide so NFPA 13 10.2.7.4.2 requires heads beneath; deflector hangs from roof soffit", "10 in-aisle heads, deflector +1890, 110 below roof underside 2000",
      "10 solid in-aisle heads modelled at z=1890 under four containment roof panels at x positions 2300,4275,6250,7850,10900,13275,15050,16866.7,18683.3,20500; roof width1530 >1200 acknowledged.")
    e("F-101", "Detail 2 head at structure: 1500 keep-out around column; head relocated clear", "1500x1500 keep-out; in-aisle heads at +/-800 from column centres",
      "In-aisle head positions drawn from F-101 kept >=750 mm clear of column faces (nearest ~800 mm from column centre at columns A/B); ceiling heads placed at drawn relocated positions.")
    return entries

recon = {
    "project": "Meridian Data Center Phase 1 - Data Hall 1 (dc_model hall_seed005_d100)",
    "units": "millimetres (project); IFC4; ifcopenshell 0.8.4",
    "source_sheets": ["A-101", "A-301", "A-601", "A-602", "M-101", "E-101", "F-101"],
    "keys": {
        "conflict_overhead_band": "A-301/A-602: 2600 min clear height vs 460 standoff below deflector +3024.6 gives 2564.6 < 2600 => no overhead pathway band. All three services routed under-floor (plenum permitted A-301 note 3 / A-602 schedule).",
        "tile_vs_structural_grid": "Floor tile grid 600 mm from (0,0); structural grid 7200 mm offset -150 mm => column centres 7050/14250/21450. Columns 600x600 conflict with on-tile bays; resolved by following A-601 omitted-structure bay sequences and avoiding column footprints; no hard clashes.",
        "sprinkler_coverage_table_conflict": "F-101 coverage table lists spacing 1100x600 and 0.7 m2/head, inconsistent with drawn 2500x2500 94-head ceiling grid; plan geometry/count used literally.",
    },
    "entries": build_reconciliation(),
    "route_summary": {
        "zones": "All three services under-floor (below FF) in 565 mm plenum; overhead lengths = 0.",
        "entry_plan": {"x_mm": 0.0, "y_mm": 12500.0},
        "tray_elevation_mm": {"top": TRAY_Z_TOP, "bottom": TRAY_Z_BOT, "center": (TRAY_Z_TOP+TRAY_Z_BOT)/2},
        "busway_elevation_mm": {"top": BUS_Z_TOP, "bottom": BUS_Z_BOT, "center": (BUS_Z_TOP+BUS_Z_BOT)/2},
        "chw_elevation_mm": {"top": round(CHW_Z_TOP,3), "bottom": round(CHW_Z_BOT,3), "center": CHW_ZC, "od": CHW_OD},
        "lengths_mm": {"telecom_underfloor": round(under_tray,1), "power_underfloor": round(under_bus,1),
                       "chw_underfloor": round(under_chw,1), "total_underfloor": round(under_tray+under_bus+under_chw,1),
                       "overhead": 0.0},
        "tray_busway_min_separation_mm": round(min_tb_sep[0],2),
        "tray_busway_min_separation_detail": {"tray": min_tb_sep[1], "busway": min_tb_sep[2],
                                              "gap_x_mm": round(min_tb_sep[3],2), "gap_y_mm": round(min_tb_sep[4],2),
                                              "gap_z_mm": round(min_tb_sep[5],2)},
        "busway_support_count": support_count,
        "termination_point_count": termination_count,
        "busway_max_support_spacing_mm": BUS_SUPPORT_MAX,
        "busway_actual_max_support_spacing_mm": 1400.0,
        "min_sprinkler_vertical_clearance_from_service_top_mm": round(min(
            hz - max(TRAY_Z_TOP, BUS_Z_TOP, CHW_Z_TOP) for (_,_,_,_,hz) in all_head_info), 2),
        "pdu_top_to_chw_vertical_clearance_mm": round(PDU_HEIGHT - CHW_Z_TOP, 2),
    },
}
rec_path = os.path.join(OUT_DIR, "reconciliation.json")
with open(rec_path, "w", encoding="utf-8") as fh:
    json.dump(recon, fh, indent=2, sort_keys=False)

# ----------------------------------------------------------------------------
# Deterministic finalisation (stable GUIDs, units order, header timestamp)
# ----------------------------------------------------------------------------
for idx, ent in enumerate(f):
    try:
        if hasattr(ent, "GlobalId") and ent.is_a("IfcRoot"):
            ent.GlobalId = dguid(f"final-guid-{idx}-{ent.is_a()}-{getattr(ent,'Name','')}")
    except Exception:
        pass
try:
    f.header.file_name.time_stamp = "2026-07-24T00:00:00"
except Exception:
    pass

# ----------------------------------------------------------------------------
# Validate with express rules, then write IFC as the last action
# ----------------------------------------------------------------------------
logger = ifcopenshell.validate.json_logger()
ifcopenshell.validate.validate(f, logger=logger, express_rules=True)
errs = [s for s in logger.statements if str(s.get("level", "")).upper().startswith("ERROR")]
if errs:
    # surface first errors to stderr for local debugging, still attempt write only if valid
    sys.stderr.write("IFC express_rules validation errors: %d\n" % len(errs))
    for s in errs[:10]:
        sys.stderr.write(str(s) + "\n")
    raise SystemExit("IFC validation failed")
f.write(OUT_PATH)
