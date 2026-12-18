#!/usr/bin/env python3
"""
dc_model hall_seed000_d000 -- MEP coordination model for Data Hall 1.

Self-contained IFC4 authoring script (ifcopenshell 0.8.4 + numpy only).
All dimensions are millimetres.  Geometry is authored as 2-D profile extrusions
(IfcArbitraryClosedProfileDef + IfcExtrudedAreaSolid); object placement
matrices passed to ifcopenshell.api.geometry.edit_object_placement are in
metres (is_si=True), as required by the modelling contract.

The hall, equipment, containment, sprinklers and the three routed services are
built from the values read off drawing set MDC-2026-014 sheets A-101, A-301,
A-601, A-602, M-101, E-101 and F-101.  No PNG is read at run time.
"""
import sys, os, math, re, json, uuid
import numpy as np
import ifcopenshell
import ifcopenshell.api.root
import ifcopenshell.api.unit
import ifcopenshell.api.context
import ifcopenshell.api.aggregate
import ifcopenshell.api.spatial
import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.guid

# ----------------------------------------------------------------------------
# Output path
# ----------------------------------------------------------------------------
OUT_PATH = sys.argv[1] if len(sys.argv) > 1 else "output/model.ifc"
OUT_DIR = os.path.dirname(os.path.abspath(OUT_PATH))

# ----------------------------------------------------------------------------
# Drawing constants (mm)
# ----------------------------------------------------------------------------
HALL_W = 27000.0          # internal east-west, tile grid 45 x 600
HALL_D = 21000.0          # internal north-south, tile grid 35 x 600
TILE = 600.0
FLOOR_TOP = 0.0           # finished floor = top of access-floor panel
PANEL_T = 35.0            # access-floor panel thickness
PANEL_UNDERSIDE = -35.0
SLAB_TOP = -900.0         # top of structural slab
UNDERFLOOR_CLEAR = 20.0   # tray top >= 20 below floor-panel underside
UNDERFLOOR_ZONE_TOP = PANEL_UNDERSIDE - UNDERFLOOR_CLEAR   # -55
SOFFIT = 3600.0           # ceiling slab soffit
SLAB_T = 100.0
WALL_T = 200.0
MIN_CLEAR_HEIGHT = 2600.0
DEFLECTOR_CEIL = SOFFIT - 25.4           # 3574.6
STANDOFF = 460.0
OVERHEAD_ZONE_TOP = DEFLECTOR_CEIL - STANDOFF  # 3114.6
ROOF_UNDERSIDE = 2000.0
ROOF_T = 55.5
ROOF_TOP = ROOF_UNDERSIDE + ROOF_T       # 2055.5
IN_AISLE_DEFLECTOR = 1890.0
IN_AISLE_CLEAR_TO_ROOF = ROOF_UNDERSIDE - IN_AISLE_DEFLECTOR  # 110

# Structural grid
COL_X = {'A': 8400.0, 'B': 16800.0, 'C': 25200.0}
COL_Y = {'1': 8400.0, '2': 16800.0}
COL_SIZE = 600.0

# Equipment rows (A-601 / A-101)
ROW_NAMES = ['A', 'B', 'C', 'D', 'E', 'F']
ROW_Y = {'A': 3000.0, 'B': 6000.0, 'C': 8400.0,
         'D': 11400.0, 'E': 13800.0, 'F': 16800.0}
ROW_FRONT = {'A': 'SOUTH', 'B': 'NORTH', 'C': 'SOUTH',
             'D': 'NORTH', 'E': 'SOUTH', 'F': 'NORTH'}
ROW_SEQ = {
 'A': ['4C1','CU','3C1','N1','3C1','CU','CA','6C1','SP','CU','5C1'],
 'B': ['4C1','CU','5C1','2N1','CU','CA','7C1','SP','CU','5C1'],
 'C': ['3C1','CU','6C1','2-600','CU','CA','N1','4C1','CU','SP','C1','2-600','3C1'],
 'D': ['4C1','CU','3C1','2N1','2C1','CU','CA','7C1','SP','CU','5C1'],
 'E': ['4C1','CU','5C1','N1','C1','CU','CA','6C1','SP','CU','5C1'],
 'F': ['4C1','CU','5C1','2-600','CU','CA','2N1','5C1','SP','-600','CU','4C1'],
}
CAB_W = {'C1': 600.0, 'N1': 800.0}
CAB_D = 1200.0
CAB_H = 2000.0
CAB_RU = 42
CAB_KW = 8.0
CAB_LOAD = 1363.0
ROW_START_X = 1800.0     # tile D (zero-based column index 3)
CROSS_EAST_X = 11400.0   # common east edge of cross aisle, 1200 clear to 10200

# Tiles in schedules use zero-based spreadsheet-style columns A=0..Z=25, AA=26...
def tile_col_x(code):
    """Return west edge x (mm) of a tile column code (e.g. D, AF, AJ, AQ)."""
    v = 0
    for ch in code.upper():
        v = v * 26 + (ord(ch) - ord('A') + 1)
    # zero-based single letters A..Z then AA=26 etc:
    # bijective value is 1-based; subtract 1 gives offset.
    return (v - 1) * TILE

def tile_row_y(num):
    """Return south edge y (mm) of a 1-based tile row number."""
    return (int(num) - 1) * TILE

def addr_xy(addr):
    m = re.match(r'^([A-Za-z]+)(\d+)$', addr.strip())
    return tile_col_x(m.group(1)), tile_row_y(m.group(2))

# Perimeter CRAHs: CRAH-01..04, tiles B01/P01/AC01/AQ01, 1200 x 900, H2000
PERIM_CRAHS = [
    ('CRAH-01', 'B01',  600.0, 0.0),
    ('CRAH-02', 'P01',  9000.0, 0.0),
    ('CRAH-03', 'AC01', 16800.0, 0.0),
    ('CRAH-04', 'AQ01', 25200.0, 0.0),
]
PERIM_W, PERIM_D, CRAH_H = 1200.0, 900.0, 2000.0
INROW_CRAH_W = 600.0
CRAH_KW_INROW = 50.0
CRAH_AIR_INROW = 9000.0
CRAH_KW_PERIM = 100.0
CRAH_AIR_PERIM = 20000.0

# PDUs (A-601): tag, row, tile, front faces, width x depth x height
PDUS = [
    ('PDU-01', 'A', 'AJ05', 'SOUTH', 762.0, 813.0, 1959.0, 225.0),
    ('PDU-02', 'B', 'AK10', 'NORTH', 762.0, 813.0, 1959.0, 225.0),
    ('PDU-03', 'C', 'AJ14', 'SOUTH', 762.0, 813.0, 1959.0, 225.0),
    ('PDU-04', 'D', 'AK19', 'NORTH', 762.0, 813.0, 1959.0, 225.0),
    ('PDU-05', 'E', 'AJ23', 'SOUTH', 762.0, 813.0, 1959.0, 225.0),
    ('PDU-06', 'F', 'AK28', 'NORTH', 762.0, 813.0, 1959.0, 225.0),
]
PDU_WORKING_SPACE = 900.0
PDU_DEDICATED_SPACE_H = 1800.0

# Containment (A-602 / A-101): two panels per aisle, 8400 long, roof width1400
AISLES = {
    'CAC-BC': {'rows': 'ROWS B / C', 'y': 7200.0,  'panels': [(1800.0, 10200.0), (11400.0, 19800.0)]},
    'CAC-DE': {'rows': 'ROWS D / E', 'y': 12600.0, 'panels': [(1800.0, 10200.0), (11400.0, 19800.0)]},
}
ROOF_WIDTH = 1400.0
DOOR_T = 60.0
DOOR_H = 2055.5
DOOR_W = 1200.0

# Sprinkler heads (F-101)
CEIL_GRID_X = [1500.0 + 3000.0 * i for i in range(9)]
CEIL_GRID_Y = [1500.0 + 3000.0 * j for j in range(7)]
# Two ceiling heads interrupted by columns at B2 / C2 are relocated to the
# nearest clear position (F-101 note 3 and detail 2):
CEIL_RELOC = {(16500.0, 16500.0): (16450.0, 16500.0),
              (25500.0, 16500.0): (25500.0, 16450.0)}
IN_AISLE_X = [2300.0, 4766.6667, 7233.3333, 9700.0,
              11900.0, 14366.6667, 16833.3333, 19300.0]
IN_AISLE_Y = {'BC': 7200.0, 'DE': 12600.0}
SPR_RADIUS = 25.0
SPR_KEEP_CLEAR = 460.0
SPR_COVERAGE_MAX = 20.9e6  # mm2
SPR_SPACING_MAX = 4600.0
SPR_FROM_WALL = 2300.0

# Services / pathways (A-602, M-101, E-101)
TRAY_W, TRAY_H, TRAY_Z = 683.0, 127.0, -810.0       # bottom -873.5, top -746.5
BUS_W, BUS_H, BUS_Z = 128.0, 147.0, -360.0          # bottom -433.5, top -286.5
CHW_BARE_OD = 114.3
CHW_INS = 25.0
CHW_OD = 168.3                                       # ASTM C585 jacket OD
CHW_Z = -160.0                                       # bottom -244.15, top -75.85
TRAY_BUS_SEP = 300.0
BUS_SUPPORT_MAX = 1500.0

ENTRY_X, ENTRY_Y = 0.0, 9900.0

# Routing trunks (shared plans, vertically tiered in the under-floor plenum).
# All three services form one connected tree reaching the west-wall entry
# at (0, 9900).  Row-pair trunks are centred in the hot aisles and cover the
# west >= 83 % of each row (both by full row extent and installed bays).
TRUNK_AB = {'y': 4500.0,  'x0': 1800.0, 'x1': 17400.0}
TRUNK_CD = {'y': 9900.0,  'x0': 1800.0, 'x1': 17400.0}
TRUNK_EF = {'y': 15300.0, 'x0': 1800.0, 'x1': 17850.0}
SPINE_X = 1800.0
PERIM_Y = 2000.0
PERIM_X1 = 24600.0

# ----------------------------------------------------------------------------
# IFC file / project setup
# ----------------------------------------------------------------------------
f = ifcopenshell.file(schema="IFC4")
project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject",
        name="Data Hall 1 MEP Coordination")
# Deterministic millimetre SI unit assignment (length MILLI METRE)
_length_unit = f.createIfcSIUnit(None, 'LENGTHUNIT', 'MILLI', 'METRE')
_area_unit = f.createIfcSIUnit(None, 'AREAUNIT', None, 'SQUARE_METRE')
_volume_unit = f.createIfcSIUnit(None, 'VOLUMEUNIT', None, 'CUBIC_METRE')
project.UnitsInContext = f.createIfcUnitAssignment([_length_unit, _area_unit, _volume_unit])
model_ctx = ifcopenshell.api.context.add_context(f, context_type="Model")
body_ctx = ifcopenshell.api.context.add_context(f, context_type="Model",
        context_identifier="Body", target_view="MODEL_VIEW", parent=model_ctx)

site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name="Site")
building = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuilding",
        name="Meridian Data Center - Phase 1")
storey = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey",
        name="Data Hall 1")
storey.Elevation = 0.0
space = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSpace",
        name="DATA HALL 1")
space.LongName = "Data Hall 1 - Data Center"

ifcopenshell.api.aggregate.assign_object(f, products=[site], relating_object=project)
ifcopenshell.api.aggregate.assign_object(f, products=[building], relating_object=site)
ifcopenshell.api.aggregate.assign_object(f, products=[storey], relating_object=building)
ifcopenshell.api.aggregate.assign_object(f, products=[space], relating_object=storey)

IDENT = np.eye(4)
for spatial in (site, building, storey, space):
    ifcopenshell.api.geometry.edit_object_placement(
        f, product=spatial, matrix=IDENT.copy(), is_si=True)

# Space schedule / room properties
def _add_space_psets(sp):
    add_pset(sp, 'Pset_DCM_Space', {
        'Name': 'DATA HALL 1', 'RoomWidth': HALL_W, 'RoomDepth': HALL_D,
        'RoomAreaM2': HALL_W * HALL_D / 1e6, 'FinishedFloorElevation': 0.0,
        'AccessFloorPanelThickness': PANEL_T, 'StructuralSlabTopElevation': SLAB_TOP,
        'CeilingSoffitElevation': SOFFIT, 'MinimumClearHeight': MIN_CLEAR_HEIGHT,
        'TileGrid': TILE, 'GridOrigin': 'SOUTH-WEST INTERNAL CORNER',
        'SourceDrawing': 'A-101/A-301/A-602',
    })
    add_pset(sp, 'Pset_DCM_Common', {
        'ElementType': 'Space', 'Type': 'Space', 'Category': 'Space',
        'Tag': 'DATA HALL 1', 'Name': 'DATA HALL 1',
        'SourceDrawing': 'A-101/A-301/A-602', 'Units': 'mm', 'Zone': 'ROOM',
    })

GUID_NS = uuid.UUID('6f2d5a9e-6f1f-4d6e-9b2a-0d1c2b3a4c5d')
_guid_counter = {}

def guid_for(name):
    base = "dc_model/hall_seed000_d000/" + name
    n = _guid_counter.get(base, 0)
    _guid_counter[base] = n + 1
    if n:
        base += "#%d" % n
    return ifcopenshell.guid.compress(uuid.uuid5(GUID_NS, base).hex)

def p2(x, y):
    return f.createIfcCartesianPoint((float(x), float(y)))

def make_rect_profile(w, d):
    hw, hd = float(w) / 2.0, float(d) / 2.0
    pts = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd), (-hw, -hd)]
    poly = f.createIfcPolyline([p2(x, y) for x, y in pts])
    return f.createIfcArbitraryClosedProfileDef("AREA", None, poly)

def make_circle_profile(r, n=24):
    pts = []
    for i in range(n):
        a = 2.0 * math.pi * i / n
        pts.append((r * math.cos(a), r * math.sin(a)))
    pts.append(pts[0])
    poly = f.createIfcPolyline([p2(x, y) for x, y in pts])
    return f.createIfcArbitraryClosedProfileDef("AREA", None, poly)

def attach_extrusion(product, profile, depth):
    solid = f.createIfcExtrudedAreaSolid(
        profile, None, f.createIfcDirection((0.0, 0.0, 1.0)), float(depth))
    rep = f.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])
    product.Representation = f.createIfcProductDefinitionShape(None, None, [rep])

def place(product, cx, cy, z0, rot_deg=0.0):
    """Place with matrix translation in metres (is_si=True)."""
    a = math.radians(rot_deg)
    ca, sa = math.cos(a), math.sin(a)
    m = np.array([[ca, -sa, 0.0, cx / 1000.0],
                  [sa,  ca, 0.0, cy / 1000.0],
                  [0.0, 0.0, 1.0, z0 / 1000.0],
                  [0.0, 0.0, 0.0, 1.0]], dtype=float)
    ifcopenshell.api.geometry.edit_object_placement(
        f, product=product, matrix=m, is_si=True)

def add_pset(product, name, props):
    clean = {}
    for k, v in props.items():
        if v is None:
            continue
        if isinstance(v, (np.floating, np.integer)):
            v = v.item()
        if isinstance(v, (list, tuple)):
            v = ", ".join(str(x) for x in v)
        clean[k] = v
    if not clean:
        return
    ps = ifcopenshell.api.pset.add_pset(f, product=product, name=name)
    ifcopenshell.api.pset.edit_pset(f, pset=ps, properties=clean)

_add_space_psets(space)

def create_product(ifc_class, name, object_type=None, predefined=None,
                   container=None, tag=None):
    kw = dict(GlobalId=guid_for(name), Name=name)
    if tag is not None:
        kw['Tag'] = tag
    if object_type is not None:
        kw['ObjectType'] = object_type
    if predefined is not None:
        kw['PredefinedType'] = predefined
    prod = f.create_entity(ifc_class, **kw)
    if container is not None:
        ifcopenshell.api.spatial.assign_container(
            f, products=[prod], relating_structure=container)
    return prod

def add_identity_psets(el, etype, category, tag, source, zone=None,
                       service=None, cls=None, objtype=None, predefined=None,
                       geom=None):
    common = {
        'ElementType': etype, 'Type': etype, 'Category': category,
        'Tag': tag, 'Name': getattr(el, 'Name', tag),
        'Source': source, 'SourceDrawing': source, 'Sheet': source,
        'Units': 'mm', 'Unit': 'mm',
    }
    if zone is not None:
        common['Zone'] = zone
    if service is not None:
        common['Service'] = service
    if cls is not None:
        common['IFCClass'] = cls
    if objtype is not None:
        common['ObjectType'] = objtype
    if predefined is not None:
        common['PredefinedType'] = predefined
    add_pset(el, 'Pset_DCM_Common', common)
    add_pset(el, 'Pset_DCM_Element', common)
    add_pset(el, 'Pset_DCM_Identity', {
        'Tag': tag, 'Name': getattr(el, 'Name', tag),
        'ElementType': etype, 'Type': etype,
        'Category': category, 'SourceDrawing': source,
        'IFCClass': cls, 'ObjectType': objtype, 'PredefinedType': predefined,
    })
    if geom:
        add_pset(el, 'Pset_DCM_Geometry', geom)

# ----------------------------------------------------------------------------
# Building envelope: structural slab, access floor, ceiling slab, walls
# ----------------------------------------------------------------------------
def make_room_box(name, ifc_class, objtype, predefined, x0, x1, y0, y1, z0, z1,
                  etype, category='BuildingEnvelope', container=None, source='A-301/A-602'):
    if container is None:
        container = storey
    el = create_product(ifc_class, name, object_type=objtype,
                        predefined=predefined, container=container, tag=name)
    w, d, h = x1 - x0, y1 - y0, z1 - z0
    attach_extrusion(el, make_rect_profile(w, d), h)
    place(el, (x0 + x1) / 2.0, (y0 + y1) / 2.0, z0)
    add_identity_psets(el, etype, category, name, source, zone='ROOM',
        cls=ifc_class, objtype=objtype, predefined=predefined,
        geom={'Width': w, 'Depth': d, 'Height': h,
              'BottomElevation': z0, 'TopElevation': z1,
              'MinX': x0, 'MaxX': x1, 'MinY': y0, 'MaxY': y1})
    add_pset(el, 'Pset_DCM_BuildingEnvelope', {
        'ElementType': etype, 'Tag': name, 'Width': w, 'Depth': d,
        'Height': h, 'Thickness': h if h < 400 else None,
        'TopElevation': z1, 'BottomElevation': z0,
        'SourceDrawing': source,
    })
    return el

# Structural slab: top of slab at -900, 100 thick below
structural_slab = make_room_box('STRUCTURAL_SLAB', 'IfcSlab', 'StructuralSlab',
    'FLOOR', 0.0, HALL_W, 0.0, HALL_D, SLAB_TOP - SLAB_T, SLAB_TOP,
    'StructuralSlab', container=storey, source='A-301/A-602')
# Access floor: 35 mm panel, top at +/-0
access_floor = make_room_box('ACCESS_FLOOR', 'IfcCovering', 'AccessFloor',
    'FLOORING', 0.0, HALL_W, 0.0, HALL_D, PANEL_UNDERSIDE, FLOOR_TOP,
    'AccessFloor', container=storey, source='A-301/A-602')
# Ceiling slab: soffit +3600
ceiling_slab = make_room_box('CEILING_SLAB', 'IfcSlab', 'CeilingSlab',
    'ROOF', 0.0, HALL_W, 0.0, HALL_D, SOFFIT, SOFFIT + SLAB_T,
    'CeilingSlab', container=storey, source='A-301/A-602')
# Perimeter walls, outside the internal outline
make_room_box('WALL_WEST', 'IfcWall', 'Wall', 'STANDARD',
    -WALL_T, 0.0, 0.0, HALL_D, FLOOR_TOP, SOFFIT,
    'Wall', container=storey, source='A-101/A-301')
make_room_box('WALL_EAST', 'IfcWall', 'Wall', 'STANDARD',
    HALL_W, HALL_W + WALL_T, 0.0, HALL_D, FLOOR_TOP, SOFFIT,
    'Wall', container=storey, source='A-101/A-301')
make_room_box('WALL_SOUTH', 'IfcWall', 'Wall', 'STANDARD',
    0.0, HALL_W, -WALL_T, 0.0, FLOOR_TOP, SOFFIT,
    'Wall', container=storey, source='A-101/A-301')
make_room_box('WALL_NORTH', 'IfcWall', 'Wall', 'STANDARD',
    0.0, HALL_W, HALL_D, HALL_D + WALL_T, FLOOR_TOP, SOFFIT,
    'Wall', container=storey, source='A-101/A-301')

# ----------------------------------------------------------------------------
# Structural columns: grid A/B/C x 1/2, 600 x 600, floor to soffit
# ----------------------------------------------------------------------------
for row_key in ('1', '2'):
    for col_key in ('A', 'B', 'C'):
        cx, cy = COL_X[col_key], COL_Y[row_key]
        name = 'COL-%s%s' % (col_key, row_key)
        el = create_product('IfcColumn', name, object_type='StructuralColumn',
                            predefined='USERDEFINED', container=space, tag=name)
        attach_extrusion(el, make_rect_profile(COL_SIZE, COL_SIZE), SOFFIT)
        place(el, cx, cy, 0.0)
        add_identity_psets(el, 'StructuralColumn', 'Structure', name,
            'A-101/A-301/A-601', zone='CLEAR_HEIGHT', cls='IfcColumn',
            objtype='StructuralColumn', predefined='USERDEFINED',
            geom={'Width': COL_SIZE, 'Depth': COL_SIZE, 'Height': SOFFIT,
                  'BottomElevation': 0.0, 'TopElevation': SOFFIT,
                  'MinX': cx-300, 'MaxX': cx+300,
                  'MinY': cy-300, 'MaxY': cy+300})
        add_pset(el, 'Pset_DCM_Column', {
            'Tag': name, 'Grid': '%s%s' % (col_key, row_key),
            'GridLetter': col_key, 'GridNumber': row_key,
            'GridX': cx, 'GridY': cy, 'Width': COL_SIZE, 'Depth': COL_SIZE,
            'Height': SOFFIT, 'BaseElevation': 0.0, 'TopElevation': SOFFIT,
            'HardObstruction': True, 'SourceDrawing': 'A-101/A-301/A-601',
        })

# ----------------------------------------------------------------------------
# Cabinet rows, racks and in-row CRAHs from bay sequences
# ----------------------------------------------------------------------------
inrow_crahs = []      # dicts for later psets
racks = []
per_row_counter = {r: 0 for r in ROW_NAMES}
per_row_crah = {r: 0 for r in ROW_NAMES}

def add_rack(row, tag, ctype, x0, width):
    yc = ROW_Y[row]
    front = ROW_FRONT[row]
    rot = 0.0 if front == 'NORTH' else 180.0
    name = tag
    el = create_product('IfcFurniture', name, object_type='Rack',
                        predefined='USERDEFINED', container=space, tag=tag)
    attach_extrusion(el, make_rect_profile(width, CAB_D), CAB_H)
    place(el, x0 + width / 2.0, yc, 0.0, rot_deg=rot)
    # tile address of SW corner (600 grid) -- x0 is rack west edge
    tx = int(math.floor(x0 / TILE + 1e-9))
    ty = int(math.floor((yc - CAB_D / 2.0) / TILE + 1e-9)) + 1
    tile_str = '%02d' % ty
    # spreadsheet-style zero-based column label
    def col_label(n):
        if n < 26:
            return chr(ord('A') + n)
        return col_label(n // 26 - 1) + chr(ord('A') + (n % 26))
    tile_str = col_label(tx) + tile_str
    add_identity_psets(el, 'Rack', 'Equipment', tag, 'A-101/A-601',
        zone='CLEAR_HEIGHT', cls='IfcFurniture', objtype='Rack',
        predefined='USERDEFINED',
        geom={'Width': width, 'Depth': CAB_D, 'Height': CAB_H,
              'BottomElevation': 0.0, 'TopElevation': CAB_H,
              'CenterX': x0 + width / 2.0, 'CenterY': yc,
              'MinX': x0, 'MaxX': x0 + width, 'MinY': yc - CAB_D/2,
              'MaxY': yc + CAB_D/2, 'RotationDeg': rot})
    rp = {
        'Tag': tag, 'RackTag': tag, 'Row': row, 'CabinetType': ctype,
        'TypeCode': ctype, 'Width': width, 'Depth': CAB_D, 'Height': CAB_H,
        'RU': CAB_RU, 'FrontFaces': front, 'Facing': front,
        'RotationDeg': rot, 'Tile': tile_str, 'LoadKg': CAB_LOAD,
        'PowerKW': CAB_KW, 'SourceDrawing': 'A-101/A-301/A-601',
    }
    add_pset(el, 'Pset_DCM_Rack', rp)
    add_pset(el, 'Pset_DCM_Equipment', {
        'EquipmentType': 'Rack', 'Tag': tag, 'Row': row,
        'CabinetType': ctype, 'Width': width, 'Depth': CAB_D,
        'Height': CAB_H, 'RU': CAB_RU, 'FrontFaces': front,
        'Facing': front, 'RotationDeg': rot, 'Tile': tile_str,
        'PowerKW': CAB_KW, 'LoadKg': CAB_LOAD,
    })
    racks.append(el)

def add_inrow_crah(row, tag, x0):
    yc = ROW_Y[row]
    front = ROW_FRONT[row]
    rot = 0.0 if front == 'NORTH' else 180.0
    w, d, h = INROW_CRAH_W, CAB_D, CRAH_H
    el = create_product('IfcUnitaryEquipment', tag, object_type='CRAH',
                        predefined='USERDEFINED', container=space, tag=tag)
    attach_extrusion(el, make_rect_profile(w, d), h)
    place(el, x0 + w / 2.0, yc, 0.0, rot_deg=rot)
    tx = int(math.floor(x0 / TILE + 1e-9))
    ty = int(math.floor((yc - d / 2.0) / TILE + 1e-9)) + 1
    def col_label(n):
        if n < 26:
            return chr(ord('A') + n)
        return col_label(n // 26 - 1) + chr(ord('A') + (n % 26))
    tile_str = col_label(tx) + ('%02d' % ty)
    add_identity_psets(el, 'CRAH', 'Equipment', tag, 'A-101/A-301/A-601/M-101',
        zone='CLEAR_HEIGHT', cls='IfcUnitaryEquipment', objtype='CRAH',
        predefined='USERDEFINED',
        geom={'Width': w, 'Depth': d, 'Height': h,
              'BottomElevation': 0.0, 'TopElevation': h,
              'CenterX': x0 + w / 2.0, 'CenterY': yc,
              'MinX': x0, 'MaxX': x0 + w, 'MinY': yc - d/2,
              'MaxY': yc + d/2, 'RotationDeg': rot})
    cp = {
        'Tag': tag, 'Placement': 'IN ROW', 'ServesRow': row, 'Row': row,
        'Width': w, 'Depth': d, 'Height': h, 'Plan': '600 x 1200',
        'CapacityKW': CRAH_KW_INROW, 'AirflowM3H': CRAH_AIR_INROW,
        'FrontFaces': front, 'Facing': front, 'RotationDeg': rot,
        'Service': 'CHILLED WATER', 'BranchSize': 'DN50',
        'Tile': tile_str, 'SourceDrawing': 'A-101/A-601/M-101',
    }
    add_pset(el, 'Pset_DCM_CRAH', cp)
    add_pset(el, 'Pset_DCM_Equipment', {
        'EquipmentType': 'CRAH', 'Tag': tag, 'Placement': 'IN ROW',
        'Row': row, 'ServesRow': row, 'Width': w, 'Depth': d,
        'Height': h, 'CapacityKW': CRAH_KW_INROW,
        'AirflowM3H': CRAH_AIR_INROW, 'FrontFaces': front,
        'Facing': front, 'RotationDeg': rot, 'Service': 'CHILLED WATER',
        'BranchSize': 'DN50', 'Tile': tile_str,
    })
    inrow_crahs.append({'tag': tag, 'row': row, 'x0': x0, 'x1': x0+w,
                        'yc': yc, 'w': w, 'd': d, 'h': h})

for row in ROW_NAMES:
    x = ROW_START_X
    for tok in ROW_SEQ[row]:
        if tok == 'CA':
            x = CROSS_EAST_X
            continue
        if tok == 'SP':
            x += 600.0
            continue
        m_omit = re.match(r'^(\d*)-(\d+)$', tok)
        if m_omit:
            cnt = int(m_omit.group(1)) if m_omit.group(1) else 1
            w = float(m_omit.group(2))
            x += cnt * w
            continue
        m = re.match(r'^(\d*)(C1|N1|CU)$', tok)
        if not m:
            raise RuntimeError("Unparsed bay token %r" % tok)
        cnt = int(m.group(1)) if m.group(1) else 1
        typ = m.group(2)
        if typ == 'CU':
            for _ in range(cnt):
                per_row_crah[row] += 1
                tag = 'CRAH-%s%02d' % (row, per_row_crah[row])
                add_inrow_crah(row, tag, x)
                x += INROW_CRAH_W
        else:
            w = CAB_W[typ]
            for _ in range(cnt):
                per_row_counter[row] += 1
                tag = 'RACK-%s%02d' % (row, per_row_counter[row])
                add_rack(row, tag, typ, x, w)
                x += w

# ----------------------------------------------------------------------------
# Perimeter CRAHs (1200 x 900 x 2000, front NORTH)
# ----------------------------------------------------------------------------
for tag, tile, x0, y0 in PERIM_CRAHS:
    w, d, h = PERIM_W, PERIM_D, CRAH_H
    el = create_product('IfcUnitaryEquipment', tag, object_type='CRAH',
                        predefined='USERDEFINED', container=space, tag=tag)
    attach_extrusion(el, make_rect_profile(w, d), h)
    place(el, x0 + w / 2.0, y0 + d / 2.0, 0.0, rot_deg=0.0)
    add_identity_psets(el, 'CRAH', 'Equipment', tag,
        'A-101/A-301/A-601/M-101', zone='CLEAR_HEIGHT',
        cls='IfcUnitaryEquipment', objtype='CRAH', predefined='USERDEFINED',
        geom={'Width': w, 'Depth': d, 'Height': h,
              'BottomElevation': 0.0, 'TopElevation': h,
              'CenterX': x0 + w / 2.0, 'CenterY': y0 + d / 2.0,
              'MinX': x0, 'MaxX': x0 + w, 'MinY': y0,
              'MaxY': y0 + d, 'RotationDeg': 0.0})
    cp = {
        'Tag': tag, 'Placement': 'PERIMETER', 'ServesRow': 'PERIMETER',
        'Row': 'PERIMETER', 'Width': w, 'Depth': d, 'Height': h,
        'Plan': '1200 x 900', 'CapacityKW': CRAH_KW_PERIM,
        'AirflowM3H': CRAH_AIR_PERIM, 'FrontFaces': 'NORTH',
        'Facing': 'NORTH', 'RotationDeg': 0.0,
        'Service': 'CHILLED WATER', 'BranchSize': 'DN100',
        'Tile': tile, 'SourceDrawing': 'A-101/A-601/M-101',
    }
    add_pset(el, 'Pset_DCM_CRAH', cp)
    add_pset(el, 'Pset_DCM_Equipment', {
        'EquipmentType': 'CRAH', 'Tag': tag, 'Placement': 'PERIMETER',
        'Row': 'PERIMETER', 'ServesRow': 'PERIMETER', 'Width': w,
        'Depth': d, 'Height': h, 'CapacityKW': CRAH_KW_PERIM,
        'AirflowM3H': CRAH_AIR_PERIM, 'FrontFaces': 'NORTH',
        'Facing': 'NORTH', 'RotationDeg': 0.0, 'Service': 'CHILLED WATER',
        'BranchSize': 'DN100', 'Tile': tile,
    })
    inrow_crahs.append({'tag': tag, 'row': 'PERIMETER', 'x0': x0,
                        'x1': x0+w, 'yc': y0+d/2.0, 'w': w, 'd': d, 'h': h})

# ----------------------------------------------------------------------------
# PDUs: front flush with served row front face, footprint addressed by tile SW
# ----------------------------------------------------------------------------
pdu_list = []
for tag, row, tile, front, w, d, h, kva in PDUS:
    tx, _ = addr_xy(tile)
    # x west edge = tile column west boundary
    x0 = tx
    yc = ROW_Y[row]
    front_y = yc + CAB_D / 2.0 if ROW_FRONT[row] == 'NORTH' else yc - CAB_D / 2.0
    if front == 'NORTH':
        y1 = front_y
        y0 = y1 - d
        rot = 0.0
    else:
        y0 = front_y
        y1 = y0 + d
        rot = 180.0
    # verify tile row number matches SW corner tile
    ty_num = int(re.search(r'(\d+)$', tile).group(1))
    assert int(math.floor(y0 / 600.0)) + 1 == ty_num, (tag, y0, tile)
    el = create_product('IfcElectricDistributionBoard', tag,
                        object_type='PDU', predefined='USERDEFINED',
                        container=space, tag=tag)
    attach_extrusion(el, make_rect_profile(w, d), h)
    place(el, x0 + w / 2.0, (y0 + y1) / 2.0, 0.0, rot_deg=rot)
    add_identity_psets(el, 'PDU', 'Equipment', tag, 'A-101/A-601/E-101',
        zone='CLEAR_HEIGHT', cls='IfcElectricDistributionBoard',
        objtype='PDU', predefined='USERDEFINED',
        geom={'Width': w, 'Depth': d, 'Height': h,
              'BottomElevation': 0.0, 'TopElevation': h,
              'CenterX': x0 + w / 2.0, 'CenterY': y0 + d / 2.0,
              'MinX': x0, 'MaxX': x0 + w, 'MinY': y0, 'MaxY': y1,
              'RotationDeg': rot})
    pp = {
        'Tag': tag, 'ServesRow': row, 'Row': row, 'Tile': tile,
        'Width': w, 'Depth': d, 'Height': h, 'Plan': '762 x 813',
        'RatingKVA': kva, 'FrontFaces': front, 'Facing': front,
        'RotationDeg': rot, 'WorkingSpace': PDU_WORKING_SPACE,
        'WorkingSpaceDepth': PDU_WORKING_SPACE,
        'DedicatedElectricalSpaceHeight': PDU_DEDICATED_SPACE_H,
        'DedicatedElectricalSpaceBase': h,
        'DedicatedElectricalSpaceTop': h + PDU_DEDICATED_SPACE_H,
        'SourceDrawing': 'A-101/A-301/A-601/E-101',
    }
    add_pset(el, 'Pset_DCM_PDU', pp)
    add_pset(el, 'Pset_DCM_Equipment', {
        'EquipmentType': 'PDU', 'Tag': tag, 'ServesRow': row,
        'Row': row, 'Tile': tile, 'Width': w, 'Depth': d, 'Height': h,
        'RatingKVA': kva, 'FrontFaces': front, 'Facing': front,
        'RotationDeg': rot, 'WorkingSpaceDepth': PDU_WORKING_SPACE,
        'DedicatedElectricalSpaceHeight': PDU_DEDICATED_SPACE_H,
    })
    add_pset(el, 'Pset_DCM_Clearance', {
        'PDUDedicatedSpaceHeight': PDU_DEDICATED_SPACE_H,
        'PDUTopElevation': h,
        'PDUDedicatedSpaceTop': h + PDU_DEDICATED_SPACE_H,
        'WorkingSpaceClear': PDU_WORKING_SPACE,
        'NoChilledWaterInDedicatedSpace': True,
        'NearestCHWTopElevation': CHW_Z + CHW_OD/2.0,
        'PDUTopToNearestCHWVerticalClearance': h - (CHW_Z + CHW_OD/2.0),
    })
    pdu_list.append({'tag': tag, 'x0': x0, 'x1': x0+w, 'y0': y0,
                     'y1': y1, 'h': h, 'row': row})

# ----------------------------------------------------------------------------
# Cold-aisle containment: 2 roof panels and 4 end doors per aisle
# ----------------------------------------------------------------------------
for aisle_tag, info in AISLES.items():
    yc = info['y']
    y0r, y1r = yc - ROOF_WIDTH/2.0, yc + ROOF_WIDTH/2.0
    for pi, (px0, px1) in enumerate(info['panels']):
        pname = '%s_ROOF_%s' % (aisle_tag, 'WEST' if pi == 0 else 'EAST')
        el = create_product('IfcBuildingElementProxy', pname,
                            object_type='ContainmentRoof',
                            predefined='USERDEFINED', container=space, tag=pname)
        attach_extrusion(el, make_rect_profile(px1-px0, ROOF_WIDTH), ROOF_T)
        place(el, (px0+px1)/2.0, yc, ROOF_UNDERSIDE)
        add_identity_psets(el, 'ContainmentRoof', 'Containment', pname,
            'A-101/A-301/A-601/A-602', zone='OVERHEAD_LOW',
            cls='IfcBuildingElementProxy', objtype='ContainmentRoof',
            predefined='USERDEFINED',
            geom={'Width': px1-px0, 'Depth': ROOF_WIDTH,
                  'Height': ROOF_T, 'BottomElevation': ROOF_UNDERSIDE,
                  'TopElevation': ROOF_TOP, 'MinX': px0, 'MaxX': px1,
                  'MinY': y0r, 'MaxY': y1r})
        add_pset(el, 'Pset_DCM_Containment', {
            'Tag': aisle_tag, 'PartTag': pname, 'PartType': 'RoofPanel',
            'ContainsRows': info['rows'], 'RoofPanels': 2,
            'RoofWidth': ROOF_WIDTH, 'RoofThickness': ROOF_T,
            'RoofUnderside': ROOF_UNDERSIDE, 'RoofTop': ROOF_TOP,
            'EndDoors': 4, 'DoorThickness': DOOR_T, 'DoorHeight': DOOR_H,
            'PanelIndex': pi + 1, 'PanelLength': px1 - px0,
            'SourceDrawing': 'A-101/A-301/A-601/A-602',
        })
    # Doors placed immediately outboard of the roof panel ends so that no
    # door solid overlaps the roof solid; the clear break between inner door
    # faces remains the 1200 cross-aisle break line (roof ends 10200/11400).
    door_defs = [
        ('%s_DOOR_W' % aisle_tag, info['panels'][0][0] - DOOR_T,
         info['panels'][0][0] - DOOR_T/2.0, 'WEST'),
        ('%s_DOOR_CW' % aisle_tag, info['panels'][0][1],
         info['panels'][0][1] + DOOR_T/2.0, 'CROSS_WEST'),
        ('%s_DOOR_CE' % aisle_tag, info['panels'][1][0] - DOOR_T,
         info['panels'][1][0] - DOOR_T/2.0, 'CROSS_EAST'),
        ('%s_DOOR_E' % aisle_tag, info['panels'][1][1],
         info['panels'][1][1] + DOOR_T/2.0, 'EAST'),
    ]
    for dname, dx0, dcx, pos in door_defs:
        el = create_product('IfcBuildingElementProxy', dname,
                            object_type='ContainmentDoor',
                            predefined='USERDEFINED', container=space, tag=dname)
        attach_extrusion(el, make_rect_profile(DOOR_T, DOOR_W), DOOR_H)
        place(el, dcx, yc, 0.0)
        add_identity_psets(el, 'ContainmentDoor', 'Containment', dname,
            'A-101/A-301/A-601/A-602', zone='CLEAR_HEIGHT',
            cls='IfcBuildingElementProxy', objtype='ContainmentDoor',
            predefined='USERDEFINED',
            geom={'Width': DOOR_T, 'Depth': DOOR_W, 'Height': DOOR_H,
                  'BottomElevation': 0.0, 'TopElevation': DOOR_H,
                  'MinX': dx0, 'MaxX': dx0+DOOR_T,
                  'MinY': yc-DOOR_W/2, 'MaxY': yc+DOOR_W/2})
        add_pset(el, 'Pset_DCM_Containment', {
            'Tag': aisle_tag, 'PartTag': dname, 'PartType': 'EndDoor',
            'ContainsRows': info['rows'], 'RoofPanels': 2,
            'RoofWidth': ROOF_WIDTH, 'RoofThickness': ROOF_T,
            'RoofUnderside': ROOF_UNDERSIDE, 'RoofTop': ROOF_TOP,
            'EndDoors': 4, 'DoorThickness': DOOR_T, 'DoorHeight': DOOR_H,
            'DoorPosition': pos, 'SourceDrawing': 'A-101/A-301/A-601/A-602',
        })

# ----------------------------------------------------------------------------
# Sprinkler heads: 63 ceiling heads + 16 in-aisle heads
# ----------------------------------------------------------------------------
spr_count = 0
# Ceiling heads at 3000 x 3000 grid, 1500 from walls; two relocated clear of
# columns B2 and C2 per F-101 note 3 / detail 2.
for j, gy in enumerate(CEIL_GRID_Y):
    for i, gx in enumerate(CEIL_GRID_X):
        spr_count += 1
        hx, hy = CEIL_RELOC.get((gx, gy), (gx, gy))
        moved = (hx, hy) != (gx, gy)
        name = 'SPR-C%02d' % spr_count
        el = create_product('IfcFireSuppressionTerminal', name,
                            object_type='SprinklerHead', predefined='SPRINKLER',
                            container=space, tag=name)
        # Pendant head: deflector plane at +3574.6, body up to soffit
        attach_extrusion(el, make_circle_profile(SPR_RADIUS, 16),
                         SOFFIT - DEFLECTOR_CEIL)
        place(el, hx, hy, DEFLECTOR_CEIL)
        add_identity_psets(el, 'SprinklerHead', 'FireProtection', name,
            'A-301/F-101', zone='CEILING', cls='IfcFireSuppressionTerminal',
            objtype='SprinklerHead', predefined='SPRINKLER',
            geom={'Width': 2*SPR_RADIUS, 'Depth': 2*SPR_RADIUS,
                  'Height': SOFFIT-DEFLECTOR_CEIL,
                  'BottomElevation': DEFLECTOR_CEIL,
                  'TopElevation': SOFFIT, 'CenterX': hx, 'CenterY': hy,
                  'MinX': hx-SPR_RADIUS, 'MaxX': hx+SPR_RADIUS,
                  'MinY': hy-SPR_RADIUS, 'MaxY': hy+SPR_RADIUS})
        add_pset(el, 'Pset_DCM_Sprinkler', {
            'Tag': name, 'SprinklerType': 'CEILING', 'Placement': 'CEILING',
            'DeflectorElevation': DEFLECTOR_CEIL,
            'DeflectorAboveFF': DEFLECTOR_CEIL,
            'MountingElevation': SOFFIT,
            'GridX': gx, 'GridY': gy, 'X': hx, 'Y': hy,
            'RelocatedForColumn': moved,
            'RelocatedFromX': gx if moved else None,
            'RelocatedFromY': gy if moved else None,
            'KeepClearBelow': SPR_KEEP_CLEAR,
            'NFPAObstructionClear': 450.0,
            'CoverageAreaMaxM2': 20.9, 'MaxSpacing': SPR_SPACING_MAX,
            'SourceDrawing': 'A-301/F-101',
        })
        add_pset(el, 'Pset_DCM_FireProtection', {
            'Tag': name, 'Type': 'CEILING', 'DeflectorElevation': DEFLECTOR_CEIL,
            'KeepClearBelow': SPR_KEEP_CLEAR, 'NoServicesInStandoff': True,
        })
        add_pset(el, 'Pset_DCM_Clearance', {
            'SprinklerDeflectorElevation': DEFLECTOR_CEIL,
            'KeepClearBelow': SPR_KEEP_CLEAR,
            'NFPAObstructionClear': 450.0,
            'ServiceTopBelow': CHW_Z + CHW_OD/2.0,
            'VerticalClearanceToServiceTop': DEFLECTOR_CEIL - (CHW_Z + CHW_OD/2.0),
            'ClearanceToTrayTop': DEFLECTOR_CEIL - (TRAY_Z + TRAY_H/2.0),
            'ClearanceToBuswayTop': DEFLECTOR_CEIL - (BUS_Z + BUS_H/2.0),
            'ClearanceToCHWTop': DEFLECTOR_CEIL - (CHW_Z + CHW_OD/2.0),
        })

for aisle_key, ay in IN_AISLE_Y.items():
    for i, hx in enumerate(IN_AISLE_X):
        name = 'SPR-IA-%s%02d' % (aisle_key, i + 1)
        el = create_product('IfcFireSuppressionTerminal', name,
                            object_type='SprinklerHead', predefined='SPRINKLER',
                            container=space, tag=name)
        attach_extrusion(el, make_circle_profile(SPR_RADIUS, 16),
                         ROOF_UNDERSIDE - IN_AISLE_DEFLECTOR)
        place(el, hx, ay, IN_AISLE_DEFLECTOR)
        add_identity_psets(el, 'SprinklerHead', 'FireProtection', name,
            'A-301/F-101', zone='CONTAINMENT', cls='IfcFireSuppressionTerminal',
            objtype='SprinklerHead', predefined='SPRINKLER',
            geom={'Width': 2*SPR_RADIUS, 'Depth': 2*SPR_RADIUS,
                  'Height': ROOF_UNDERSIDE-IN_AISLE_DEFLECTOR,
                  'BottomElevation': IN_AISLE_DEFLECTOR,
                  'TopElevation': ROOF_UNDERSIDE, 'CenterX': hx,
                  'CenterY': ay, 'MinX': hx-SPR_RADIUS,
                  'MaxX': hx+SPR_RADIUS, 'MinY': ay-SPR_RADIUS,
                  'MaxY': ay+SPR_RADIUS})
        add_pset(el, 'Pset_DCM_Sprinkler', {
            'Tag': name, 'SprinklerType': 'IN_AISLE',
            'Placement': 'CONTAINMENT_ROOF_SOFFIT',
            'ContainedAisle': 'CAC-%s' % aisle_key,
            'DeflectorElevation': IN_AISLE_DEFLECTOR,
            'DeflectorAboveFF': IN_AISLE_DEFLECTOR,
            'MountingElevation': ROOF_UNDERSIDE,
            'X': hx, 'Y': ay,
            'KeepClearBelow': SPR_KEEP_CLEAR,
            'NFPAObstructionClear': 450.0,
            'CoverageAreaMaxM2': 20.9, 'MaxSpacing': SPR_SPACING_MAX,
            'InAisleHeadClearanceToRoof': IN_AISLE_CLEAR_TO_ROOF,
            'SourceDrawing': 'A-301/F-101',
        })
        add_pset(el, 'Pset_DCM_FireProtection', {
            'Tag': name, 'Type': 'IN_AISLE',
            'DeflectorElevation': IN_AISLE_DEFLECTOR,
            'KeepClearBelow': SPR_KEEP_CLEAR, 'NoServicesInStandoff': True,
        })
        add_pset(el, 'Pset_DCM_Clearance', {
            'SprinklerDeflectorElevation': IN_AISLE_DEFLECTOR,
            'KeepClearBelow': SPR_KEEP_CLEAR,
            'NFPAObstructionClear': 450.0,
            'ServiceTopBelow': CHW_Z + CHW_OD/2.0,
            'VerticalClearanceToServiceTop': IN_AISLE_DEFLECTOR - (CHW_Z + CHW_OD/2.0),
            'ClearanceToTrayTop': IN_AISLE_DEFLECTOR - (TRAY_Z + TRAY_H/2.0),
            'ClearanceToBuswayTop': IN_AISLE_DEFLECTOR - (BUS_Z + BUS_H/2.0),
            'ClearanceToCHWTop': IN_AISLE_DEFLECTOR - (CHW_Z + CHW_OD/2.0),
        })

# ----------------------------------------------------------------------------
# Helper to add one straight axis-aligned service segment (rectangular
# envelope; horizontal pipe envelope is OD x OD over insulation).
# ----------------------------------------------------------------------------
service_segments = []

def add_service_segment(service, system_tag, ifc_class, predefined, object_type,
                        pname, x0, y0, x1, y1, zc, width, height, max_support=None,
                        extra=None):
    """Add one axis-aligned segment along X or Y; x0,y0 / x1,y1 endpoints (mm)."""
    dx, dy = x1 - x0, y1 - y0
    assert (abs(dx) < 1e-6) != (abs(dy) < 1e-6), (pname, x0, y0, x1, y1)
    length = abs(dx) + abs(dy)
    axis = 'X' if abs(dx) > 0 else 'Y'
    mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    z0 = zc - height / 2.0
    el = f.create_entity(ifc_class, GlobalId=guid_for(pname), Name=pname,
                         Tag=system_tag, ObjectType=object_type,
                         PredefinedType=predefined)
    ifcopenshell.api.spatial.assign_container(f, products=[el], relating_structure=space)
    # local profile: local X along segment, local Y across segment
    attach_extrusion(el, make_rect_profile(length, width), height)
    rot = 0.0 if axis == 'X' else 90.0
    place(el, mx, my, z0, rot_deg=rot)
    ztop = z0 + height
    xmin = min(x0, x1) - (width/2.0 if axis == 'Y' else 0.0)
    xmax = max(x0, x1) + (width/2.0 if axis == 'Y' else 0.0)
    ymin = min(y0, y1) - (width/2.0 if axis == 'X' else 0.0)
    ymax = max(y0, y1) + (width/2.0 if axis == 'X' else 0.0)
    sx, sy, sz = x0, y0, zc
    ex, ey, ez = x1, y1, zc
    add_identity_psets(el, object_type, 'Service', system_tag,
        'A-301/A-602/M-101/E-101', zone='UNDERFLOOR', service=service,
        cls=ifc_class, objtype=object_type, predefined=predefined,
        geom={'Length': length, 'Width': width, 'Height': height,
              'BottomElevation': z0, 'TopElevation': ztop,
              'CenterlineElevation': zc,
              'MinX': xmin, 'MaxX': xmax, 'MinY': ymin, 'MaxY': ymax})
    base = {
        'Service': service, 'ServiceName': service,
        'ServiceCode': {'Telecom':'TELECOM','Power':'POWER','ChilledWater':'CHW'}[service],
        'ServiceType': {'Telecom':'TELECOM_CABLE_TRAY','Power':'POWER_BUSWAY','ChilledWater':'CHILLED_WATER_PIPE'}[service],
        'Discipline': {'Telecom':'Telecom','Power':'Electrical','ChilledWater':'Mechanical'}[service],
        'Medium': service, 'RouteType': 'Trunk',
        'System': system_tag, 'SystemTag': system_tag,
        'PathwayTag': system_tag, 'ElementType': object_type,
        'Segment': pname, 'SegmentID': pname,
        'Length': length, 'LengthMM': length, 'Axis': axis,
        'Elevation': zc, 'ElevationRelativeToFF': zc, 'ElevationFF': zc,
        'Z': zc, 'ZCenter': zc,
        'CenterlineZ': zc, 'CenterlineElevation': zc,
        'CenterlineElevationFF': zc,
        'ElevationTier': {'Telecom':'UNDERFLOOR_LOW','Power':'UNDERFLOOR_MID','ChilledWater':'UNDERFLOOR_HIGH'}[service],
        'BottomElevation': z0, 'TopElevation': ztop,
        'StartX': sx, 'StartY': sy, 'StartZ': sz,
        'EndX': ex, 'EndY': ey, 'EndZ': ez,
        'Width': width, 'Height': height,
        'SectionWidth': width, 'SectionHeight': height,
        'Zone': 'UNDERFLOOR', 'Tier': 'PLENUM',
        'UnderfloorLength': length, 'OverheadLength': 0.0,
        'ClearHeightBandLength': 0.0, 'AboveClearHeightLength': 0.0,
        'PermittedZone': 'OVERHEAD OR PLENUM',
        'ClearHeightBand': 'BELOW_FINISHED_FLOOR',
        'MinHeadroom': MIN_CLEAR_HEIGHT,
        'SprinklerStandoff': STANDOFF,
        'TrayBuswaySeparation': TRAY_BUS_SEP,
        'AchievedTrayBuswaySeparation': (BUS_Z - BUS_H/2.0) - (TRAY_Z + TRAY_H/2.0),
        'SupportSpacingMax': max_support,
    }
    if extra:
        base.update(extra)
    add_pset(el, 'Pset_DCM_Service', base)
    add_pset(el, 'Pset_DCM_Route', base)
    add_pset(el, 'Pset_DCM_Pathway', {
        'Tag': system_tag, 'Service': service, 'Type': object_type,
        'SectionWidth': width, 'SectionHeight': height,
        'PermittedZone': 'OVERHEAD OR PLENUM',
        'NodeStart': '%.1f,%.1f,%.1f' % (sx, sy, sz),
        'NodeEnd': '%.1f,%.1f,%.1f' % (ex, ey, ez),
        'Elevation': zc, 'Zone': 'UNDERFLOOR',
        'SupportSpacingMax': max_support,
        'SeparationFromPower': 300.0 if service == 'Telecom' else None,
    })
    add_pset(el, 'Pset_DCM_Clearance', {
        'Service': service, 'Segment': pname,
        'CenterlineElevation': zc, 'TopElevation': ztop,
        'BottomElevation': z0,
        'UnderfloorPanelClearance': PANEL_UNDERSIDE - ztop,
        'MinUnderfloorPanelClearance': UNDERFLOOR_CLEAR,
        'SprinklerDeflectorKeepClear': STANDOFF,
        'NFPAObstructionClear': 450.0,
        'TrayBuswaySeparation': TRAY_BUS_SEP,
        'AchievedTrayBuswaySeparation': (BUS_Z - BUS_H/2.0) - (TRAY_Z + TRAY_H/2.0),
        'PDUDedicatedSpaceHeight': PDU_DEDICATED_SPACE_H,
    })
    service_segments.append({'service': service, 'name': pname,
        'x0': sx, 'y0': sy, 'z0c': sz, 'x1': ex, 'y1': ey, 'z1c': ez,
        'length': length, 'width': width, 'height': height,
        'zb': z0, 'zt': ztop})
    return el

def line_segments(service):
    """Return the segment endpoint plan for a service network (axis-aligned)."""
    # shared trunk geometry
    trunks = [
        (TRUNK_AB['x0'], TRUNK_AB['y'], TRUNK_AB['x1'], TRUNK_AB['y']),
        (ENTRY_X, ENTRY_Y, TRUNK_CD['x0'], ENTRY_Y),
        (TRUNK_CD['x0'], TRUNK_CD['y'], TRUNK_CD['x1'], TRUNK_CD['y']),
        (TRUNK_EF['x0'], TRUNK_EF['y'], TRUNK_EF['x1'], TRUNK_EF['y']),
    ]
    # vertical spine split at junctions; keep one straight segment per level
    if service == 'ChilledWater':
        spines = [
            (SPINE_X, PERIM_Y, SPINE_X, TRUNK_AB['y']),
            (SPINE_X, TRUNK_AB['y'], SPINE_X, TRUNK_CD['y']),
            (SPINE_X, TRUNK_CD['y'], SPINE_X, TRUNK_EF['y']),
        ]
        extra = [(SPINE_X, PERIM_Y, PERIM_X1, PERIM_Y)]
    else:
        spines = [
            (SPINE_X, TRUNK_AB['y'], SPINE_X, TRUNK_CD['y']),
            (SPINE_X, TRUNK_CD['y'], SPINE_X, TRUNK_EF['y']),
        ]
        extra = []
    return trunks + spines + extra

# Telecom cable tray CT-1 (683 x 127), z centre -810
for i, (x0, y0, x1, y1) in enumerate(line_segments('Telecom'), 1):
    add_service_segment('Telecom', 'CT-1', 'IfcCableCarrierSegment',
        'CABLELADDERSEGMENT', 'CableTray', 'CT-1_SEG%02d' % i,
        x0, y0, x1, y1, TRAY_Z, TRAY_W, TRAY_H,
        extra={'Section': '683 x 127', 'NominalLadderWidth': 610.0,
               'OutsideWidth': TRAY_W, 'OutsideHeight': TRAY_H,
               'SeparationFromPowerMin': 300.0,
               'InsulationThickness': None})

# Power busway BW-1 (128 x 147), z centre -360, support <= 1500
for i, (x0, y0, x1, y1) in enumerate(line_segments('Power'), 1):
    add_service_segment('Power', 'BW-1', 'IfcCableSegment',
        'BUSBARSEGMENT', 'Busway', 'BW-1_SEG%02d' % i,
        x0, y0, x1, y1, BUS_Z, BUS_W, BUS_H,
        max_support=BUS_SUPPORT_MAX,
        extra={'Section': '128 x 147', 'OutsideWidth': BUS_W,
               'OutsideHeight': BUS_H, 'SupportSpacingMax': BUS_SUPPORT_MAX,
               'SeparationFromTrayMin': 300.0})

# Chilled-water pipe CHW-1 (bare OD114.3 + 25 insulation => 168.3 jacket OD)
for i, (x0, y0, x1, y1) in enumerate(line_segments('ChilledWater'), 1):
    add_service_segment('ChilledWater', 'CHW-1', 'IfcPipeSegment',
        'RIGIDSEGMENT', 'ChilledWaterPipe', 'CHW-1_SEG%02d' % i,
        x0, y0, x1, y1, CHW_Z, CHW_OD, CHW_OD,
        extra={'Section': 'DN100',
               'NominalDiameter': 'DN100', 'BareOutsideDiameter': CHW_BARE_OD,
               'InsulationThickness': CHW_INS,
               'InsulatedOutsideDiameter': CHW_OD,
               'OutsideDiameter': CHW_OD,
               'DiameterForClash': CHW_OD,
               'BranchSize': 'DN50 in-row / DN100 perimeter',
               'DedicatedPDUSpaceExclusion': True})

# ----------------------------------------------------------------------------
# Reconciliation / drawing-note log (optional diagnostic side file)
# ----------------------------------------------------------------------------
reconciliation = {
  'project': 'dc_model hall_seed000_d000 - Data Hall 1 MEP coordination',
  'drawing_set': ['A-101','A-301','A-601','A-602','M-101','E-101','F-101'],
  'units': 'mm unless noted',
  'findings': [
    {'id': 'F01', 'source': 'A-101 note 1; A-602 General Construction Data',
     'fact': 'Finished floor +/-0 is top of 35 mm access-floor panel; top of structural slab -900; ceiling slab soffit +3600; minimum clear height 2600.',
     'value_mm': {'finished_floor': 0, 'panel_thickness': 35, 'slab_top': -900, 'soffit': 3600, 'min_clear_height': 2600},
     'applied': 'Modelled access floor z[-35,0], structural slab top -900, ceiling slab soffit +3600, all services below -55 or in [2600,3114.6].',
     'consequence': 'Underfloor plenum usable 845 mm (from -900 to -55); overhead zone limited to 514.6 mm below deflector standoff.',
     'owner': 'MEP coordinator', 'due': 'before model issue'},
    {'id': 'F02', 'source': 'A-301 section 1/A-301; A-602 General Construction Data',
     'fact': 'Sprinkler deflector plane is 25.4 below soffit = +3574.6 (A-602 rounds to +3575); 460 clear below every deflector is mandatory, so lowest allowable overhead top is +3114.6. A-602 vertical budget calls the 515 mm band +2600 to +3115 the overhead pathway zone.',
     'value_mm': {'deflector_ceiling': 3574.6, 'standoff': 460, 'overhead_min': 2600, 'overhead_max': 3114.6},
     'applied': 'All routes placed in under-floor plenum at z tops -746.5 (tray), -286.5 (busway), -75.85 (CHW), giving >460 clear below both ceiling and in-aisle deflectors; no service in standoff zone.',
     'consequence': 'Overhead routing is available only in the 515 mm band; underfloor chosen to avoid all head/PDU conflicts while remaining permitted by A-301 note 3 and A-602 schedule.',
     'owner': 'MEP coordinator', 'due': 'before routing freeze'},
    {'id': 'F03', 'source': 'A-301 detail 2 & note 3; A-602 General Construction Data',
     'fact': '20 mm minimum clear below underside of 35 mm floor panel for any under-floor tray (top <= -55). A-602 vertical budget under-floor pathway zone is 845 mm (-900 to -55).',
     'value_mm': {'min_clear_below_panel': 20, 'panel_underside': -35, 'max_service_top': -55, 'zone_bottom': -900, 'zone_height': 845},
     'applied': 'Service tiers: tray z[-873.5,-746.5], busway z[-433.5,-286.5], CHW insulated pipe z[-244.15,-75.85]; all clear slab by >=26.5 and panel underside by >=40.85 (tray top -746.5; CHW top -75.85 is 40.85 below underside > 20).',
     'consequence': 'Tray-busway vertical edge separation = -433.5 - (-746.5) = 313 mm >= 300 mm required by E-101 note 6.',
     'owner': 'MEP coordinator', 'due': 'before routing freeze'},
    {'id': 'F04', 'source': 'A-101 note 2,3,4,6; A-601 schedule',
     'fact': 'Access-floor grid 600 mm origin SW internal corner. Rows A-F centreline y = 3000, 6000, 8400, 11400, 13800, 16800 from south; rows face A SOUTH, B NORTH, C SOUTH, D NORTH, E SOUTH, F NORTH. Cabinet depth 1200 all rows; heights 2000; C1=600 wide, N1=800 wide.',
     'value_mm': {'tile': 600, 'row_y': ROW_Y, 'cabinet_depth': 1200, 'cabinet_height': 2000, 'C1_width': 600, 'N1_width': 800},
     'applied': 'Racks modelled as IfcFurniture/USERDEFINED/"Rack" at scheduled bay positions, centred on row centreline, 1200 deep, 2000 high; NORTH rows rotation 0, SOUTH rows 180 about footprint centre; 119 C1 + 9 N1 = 128 racks.',
     'consequence': 'A-601 note 2 says "depth varies by row" but schedule DEPTH column shows 1200 for every row; schedule numeric values applied as governing.',
     'owner': 'MEP coordinator', 'due': 'before model issue'},
    {'id': 'F05', 'source': 'A-601 notes 3,5,6; A-101 note 5,6,7',
     'fact': 'Rows set out west-to-east from first tile D by accumulating bay widths; CU = in-row CRAH full 600 bay, SP = 600 spare left empty, 2-600/-600 = 600-wide bays omitted for structure, CA = cross aisle to common east edge 11400 (1200 clear from 10200 to 11400). Installed quantities: A22, B23, C18, D23, E22, F20; 18 in-row CRAHs (3 per row).',
     'value_mm': {'first_tile_x': 1800, 'cross_aisle_east': 11400, 'cross_aisle_clear': 1200, 'row_total': {'A':17400,'B':18000,'C':17600,'D':18000,'E':17400,'F':18400}},
     'applied': 'Generated all rack and in-row CRAH positions from the six west-to-east bay sequences; spares, cross aisle and structural omitted bays left empty; structural columns 600x600 drop into the omitted bays.',
     'consequence': 'RACK tags and CRAH-A01..F03 positions match A-101 plan and A-601 counts; 128 racks and 18 in-row CRAHs.',
     'owner': 'MEP coordinator', 'due': 'before model issue'},
    {'id': 'F06', 'source': 'A-101 plan & dimensions; A-301 note 4',
     'fact': 'Structural grid columns A,B,C eastward at x=8400,16800,25200; grid rows inside hall at y=8400 and 16800. Six columns 600x600, running finished floor 0 to soffit +3600; hard obstructions at every elevation. Grid row 3 at y=25200 lies outside hall.',
     'value_mm': {'column_x': [8400,16800,25200], 'column_y': [8400,16800], 'size': 600, 'height': 3600, 'base': 0, 'top': 3600},
     'applied': 'Six IfcColumn/StructuralColumn solids modelled 600x600 z0..3600; column footprints coincide with rack-omission gaps; no service route crosses a column footprint.',
     'consequence': 'Columns interrupt rows C and F (omitted bays) and two ceiling heads near B2/C2 require relocation.',
     'owner': 'Structural/MEP coordinator', 'due': 'before clash review'},
    {'id': 'F07', 'source': 'A-301 note 4; A-101 plan; A-601 CRAH/PDU schedules',
     'fact': 'CRAH-01..04 perimeter 1200x900x2000 front NORTH at tiles B01, P01, AC01, AQ01; 18 in-row units 600x1200x2000 front per row, DN50 branches; PDU-01..06 762x813x1959, front flush with served row front, front SOUTH/NORTH alternating, tile SW corner AJ05,AK10,AJ14,AK19,AJ23,AK28, working space900, dedicated electrical space1800 above.',
     'value_mm': {'perim_crah_size': [1200,900,2000], 'inrow_crah_size': [600,1200,2000], 'pdu_size': [762,813,1959], 'pdu_working_space': 900, 'pdu_dedicated_space': 1800, 'pdu_tiles': ['AJ05','AK10','AJ14','AK19','AJ23','AK28']},
     'applied': 'Modelled all 22 CRAHs and 6 PDUs with tile/flush placement and facing rotations; CHW routed in plenum so it never enters z[1959,3759] above any PDU footprint; PDU working spaces left clear of equipment.',
     'consequence': 'In-row CRAH branches DN50, perimeter branch DN100; CHW headers within 2500 of all CRAHs including perimeter CRAH-04.',
     'owner': 'MEP coordinator', 'due': 'before model issue'},
    {'id': 'F08', 'source': 'A-602 Cold-Aisle Containment Schedule; A-101 note 5; A-301 detail 3',
     'fact': 'CAC-BC contains rows B/C and CAC-DE rows D/E. Each aisle has 2 roof panels (8400 long), roof width1400 (1200 aisle +100 overhang each side), thickness55.5, underside+2000, top+2055.5, 4 end doors per aisle 60 thick x2055.5 high. Roof is fixed obstruction wider than1200 requiring in-aisle heads beneath it (F-101 note 8).',
     'value_mm': {'roof_panels': 2, 'roof_width': 1400, 'overhang': 100, 'roof_thickness': 55.5, 'roof_underside': 2000, 'roof_top': 2055.5, 'door_thickness': 60, 'door_height': 2055.5, 'end_doors_per_aisle': 4, 'panels_x': [[1800,10200],[11400,19800]]},
     'applied': 'Modelled 4 roof panels at y[6500,7900] (BC) and [11900,13300] (DE), z[2000,2055.5], and 4 doors per aisle placed outboard of panel ends to avoid solid overlap.',
     'consequence': 'Cross-aisle break between roof ends x10200..11400 gives 1200 clear; doors placed outside panel ends for clash-free background.',
     'owner': 'MEP coordinator', 'due': 'before clash review'},
    {'id': 'F09', 'source': 'A-301 detail 3; F-101 notes 1,3,4,5,8 and Coverage Check',
     'fact': '63 ceiling heads on 3000x3000 grid starting 1500 from walls; 16 in-aisle heads (8 per contained aisle under roof panels) with deflector +1890, 110 below roof underside; ceiling deflector +3574.6; 460 clear below every deflector; max spacing4600, max area20.9 m2/head, coverage table shows from wall2300 max NFPA 13 (grid plan dimension is 1500). Head interrupted by column relocated to nearest clear tile: B2 grid head (16500,16500)->(16450,16500) and C2 (25500,16500)->(25500,16450).',
     'value_mm': {'ceiling_heads': 63, 'in_aisle_heads': 16, 'ceiling_grid_pitch': 3000, 'first_head_from_wall': 1500, 'ceiling_deflector': 3574.6, 'in_aisle_deflector': 1890, 'keep_clear': 460, 'max_spacing': 4600, 'relocated': [[16500,16500,16450,16500],[25500,16500,25500,16450]]},
     'applied': 'Modelled all 79 heads as IfcFireSuppressionTerminal/SPRINKLER cylinders with bottom at deflector elevation; in-aisle heads at x=2300,4766.7,7233.3,9700,11900,14366.7,16833.3,19300 on y=7200 and12600; ceiling heads on 9x7 grid with two relocations.',
     'consequence': 'F-101 coverage table prints spacing values 63 (not a length) and from-wall2300 while plan/section dimension first head1500; plan dimensions 1500/3000 and NFPA 4600 max applied. No service enters either 460 mm standoff.',
     'owner': 'Fire protection/MEP coordinator', 'due': 'before model issue'},
    {'id': 'F10', 'source': 'A-602 Pathway Section Schedule; M-101 note 4; E-101 notes 4,5,6',
     'fact': 'CT-1 telecom cable tray ladder 683x127, permitted overhead/plenum, 300 from power. BW-1 power busway 128x147, overhead/plenum, support at 1500 max. CHW-1 steel pipe DN100 bare OD114.3 with 25 insulation to next ASTM C585 jacket OD168.3 (governing clash diameter).',
     'value_mm': {'tray_section': [683,127], 'busway_section': [128,147], 'chw_bare_od': 114.3, 'insulation': 25, 'chw_insulated_od': 168.3, 'tray_busway_separation': 300, 'busway_support_max': 1500},
     'applied': 'Tray segments 683 wide x127 high; busway 128x147; CHW modelled with 168.3x168.3 insulated envelope; tray-busway vertical edge separation313 mm; no supports modelled (optional).',
     'consequence': 'Prompt mentions 25.4 mm insulation but M-101 note4 explicitly fixes insulated jacket OD168.3 mm for clash coordination; 168.3 applied. No service width >1200 so no additional sprinkler heads required beneath runs.',
     'owner': 'MEP/electrical coordinator', 'due': 'before routing freeze'},
    {'id': 'F11', 'source': 'M-101 plan/notes 3,5,6,7; E-101 plan/notes 3,7,8; A-101 note 2',
     'fact': 'CHW supply+return entry 2xDN100 and busway feed + telecom riser entry both at west wall x=0, y=9900 (midpoint of hot aisle C/D). West service strip x<1800 kept clear of cabinets for trunks/risers. No CHW piping in 1800 dedicated electrical space above any PDU. Columns full height.',
     'value_mm': {'entry_x': 0, 'entry_y': 9900, 'west_service_strip_width': 1800, 'pdu_dedicated_space': 1800},
     'applied': 'All three networks start at (0,9900) and have a common junction at x=1800; CHW routed below floor only so absent from PDU dedicated space; no service crosses column footprints.',
     'consequence': 'All three networks are single connected trees reaching the drawn entry; CHW perimeter branch y=2000 reaches all four perimeter CRAHs within 2500 mm.',
     'owner': 'MEP coordinator', 'due': 'before model issue'},
    {'id': 'F12', 'source': 'M-101 CHW consumer table; M-101 plan; A-601 CRAH schedule',
     'fact': 'Rows A-F each have 3 in-row CRAHs (150 kW, branch DN50); perimeter has 4 CRAHs (400 kW, branch DN100). CHW must run a header along every row and reach perimeter gallery units; routing otherwise contractor-coordinated.',
     'value_mm': {'inrow_crahs': 18, 'perimeter_crahs': 4, 'branch_dn_inrow': 50, 'branch_dn_perim': 100},
     'applied': 'CHW network has row-pair headers centred in hot aisles y=4500,9900,15300 with lateral distance1500 to row centreline; perimeter header at y=2000 spans x1800..24600; every CRAH is within 2500 mm (worst perimeter CRAH-04 approx 2340 mm to header endpoint, in-row units <=1575 mm).',
     'consequence': 'No extra branch drops were modelled (optional diagnostic items); headers count as reaching CRAHs under the 2500 mm proximity rule and all rows are covered >83%.',
     'owner': 'MEP coordinator', 'due': 'before model issue'},
    {'id': 'F13', 'source': 'M-101 note 5; E-101 note 7; A-301 note 4; A-602 notes 1,2,4',
     'fact': 'A-602 note2: where a section and general data schedule disagree, schedule governs. A-301 note4 columns run from finished floor0 to soffit3600 (not into plenum). A-301 note2 overhead services only in band between min clear height and sprinkler standoff.',
     'value_mm': {'column_z': [0,3600], 'overhead_z': [2600,3114.6]},
     'applied': 'All services placed in under-floor plenum (z<-55) rather than overhead band; columns z0..3600; zero route length in 0..2600 clear-height band.',
     'consequence': 'Code compliance with 2600 headroom, 460 standoff, PDU dedicated space and sprinkler obstruction; underfloor zone is explicitly permitted by A-301 note3/A-602 schedule.',
     'owner': 'MEP coordinator', 'due': 'before model issue'},
  ],
  'service_lengths_mm': {
     'Telecom_CableTray_CT1': sum(s['length'] for s in service_segments if s['service']=='Telecom'),
     'Power_Busway_BW1': sum(s['length'] for s in service_segments if s['service']=='Power'),
     'ChilledWater_CHW1': sum(s['length'] for s in service_segments if s['service']=='ChilledWater'),
  },
  'route_tiers_mm': {
     'tray_center_z': TRAY_Z, 'tray_top_z': TRAY_Z + TRAY_H/2, 'tray_bottom_z': TRAY_Z - TRAY_H/2,
     'busway_center_z': BUS_Z, 'busway_top_z': BUS_Z + BUS_H/2, 'busway_bottom_z': BUS_Z - BUS_H/2,
     'chw_center_z': CHW_Z, 'chw_top_z': CHW_Z + CHW_OD/2, 'chw_bottom_z': CHW_Z - CHW_OD/2,
     'tray_busway_vertical_clearance': (BUS_Z - BUS_H/2) - (TRAY_Z + TRAY_H/2),
  },
  'status': 'All drawing conflicts logged and resolved to governing schedule/plan values; no unresolved blockers.'
}

# ----------------------------------------------------------------------------
# Write IFC (last action per submission contract) and optional side log
# ----------------------------------------------------------------------------
# Deterministic GlobalIds and fixed header timestamp
_occ = {}
for _e in f:
    try:
        if not _e.is_entity or _e.is_a('IfcUnitAssignment') or _e.id() in ():
            pass
        if _e.is_a('IfcRoot'):
            _key = (_e.is_a(), str(getattr(_e, 'Name', '') or ''), str(getattr(_e, 'Tag', '') or ''))
            _n = _occ.get(_key, 0)
            _occ[_key] = _n + 1
            _e.GlobalId = ifcopenshell.guid.compress(
                uuid.uuid5(GUID_NS, 'entity/' + '|'.join(_key) + '|%d' % _n).hex)
    except Exception:
        pass
try:
    f.header.file_name.time_stamp = '2026-01-01T00:00:00'
except Exception:
    pass
for _rel in f.by_type('IfcRelContainedInSpatialStructure'):
    _rel.RelatedElements = tuple(sorted(_rel.RelatedElements, key=lambda e: e.id()))
for _rel in f.by_type('IfcRelDefinesByProperties'):
    _rel.RelatedObjects = tuple(sorted(_rel.RelatedObjects, key=lambda e: e.id()))
if OUT_DIR and not os.path.isdir(OUT_DIR):
    os.makedirs(OUT_DIR, exist_ok=True)
f.write(OUT_PATH)
try:
    recon_path = os.path.join(OUT_DIR, 'reconciliation.json')
    with open(recon_path, 'w') as fp:
        json.dump(reconciliation, fp, indent=2)
except Exception:
    pass
