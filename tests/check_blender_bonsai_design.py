"""Run with Blender and IfcOpenShell, no remote service or Bonsai UI required."""
from pathlib import Path
import sys
from types import SimpleNamespace
import math
import bpy
from mathutils import Matrix
import numpy as np
import ifcopenshell.api
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"blender"))
from lumora_blender import bonsai_design as design, ifc_builder

api = ifc_builder._api().api
f = api.project.create_file(version="IFC4")
project = api.root.create_entity(f, ifc_class="IfcProject")
api.unit.assign_unit(f)
model = api.context.add_context(f, context_type="Model")
body = api.context.add_context(f,context_type="Model", context_identifier="Body",
                               target_view="MODEL_VIEW",parent=model)
wall = api.root.create_entity(f,ifc_class="IfcWall")
door = api.root.create_entity(f,ifc_class="IfcDoor")
r = api.geometry.add_wall_representation(f,context=body,length=5.,height=3.,thickness=.2)
api.geometry.assign_representation(f,product=wall,representation=r)
api.geometry.edit_object_placement(f,product=wall,matrix=np.eye(4))
at = np.eye(4)
at[:3,3] = [2,.1,0]
api.geometry.edit_object_placement(f,product=door,matrix=at)
obj = SimpleNamespace(matrix_world=Matrix.Translation((12.,.1,0.)))
run = design.host_wall(obj,door,wall,1,.001)
assert np.allclose(run["start"],[10,.1,0]) and np.allclose(run["end"],[15,.1,0]),run
assert abs(run["height"]-3)<1e-6 and abs(run["thickness"]-.2)<1e-6
assert run["guid"] == wall.GlobalId

def prism(ring):
    n = len(ring)
    faces = []
    for k in range(n):
        j = (k+1)%n
        faces.extend([[k,j,j+n],[k,j+n,k+n]])
    return dict(vertices=[[x,y,z] for z in (0,2) for x,y in ring],faces=faces)

box = prism([(0,0),(2,0),(2,1),(0,1)])
assert design.classify(**box)["shape"]=="BOX"
assert design.classify(**prism([(0,0),(1,0),(0,1)]))["shape"]=="PROFILE"
wedge = prism([(0,0),(1,0),(1,1),(0,1)])
wedge["vertices"][4][0] = .25
assert design.classify(**wedge) is None
assert design.classify(**prism([(0,0),(2,2),(1,3),(-1,1)]))["shape"]=="BOX"
assert design.classify(**prism([(0,0),(1,0),(1,.3),(.3,.3),(.3,1),(0,1)]))["shape"]=="PROFILE"
assert design.classify(**prism([(math.cos(i*math.pi/8),math.sin(i*math.pi/8)) for i in range(16)]))["shape"]=="ROUND"
assert design.classify([[0,0,1]],[]) is None

valve=api.root.create_entity(f,ifc_class="IfcValve")
api.geometry.edit_object_placement(f,product=valve,matrix=np.eye(4))
from ifcopenshell.api.system import add_port
port=add_port(f,element=valve)
port.PredefinedType="PIPE"
at[:3,3]=[1,.5,2]
api.geometry.edit_object_placement(f,product=port,matrix=at)
assert design.design(obj,valve,box,f,1)["incomplete"]
pset=api.pset.add_pset(f,product=port,name="Pset_DistributionPortTypePipe")
api.pset.edit_pset(f,pset=pset,properties={"NominalDiameter":50.})
hint=design.design(obj,valve,box,f,1)
socket,=hint["ports"]
assert socket["domain"]=="DomainPiping" and abs(socket["width"]-.05)<1e-7
assert np.allclose(socket["point"],[13,.6,2])
assert np.allclose(socket["normal"],[0,0,1])
print("PASS · local profile recognition, IFC wall, true IFC pipe port, units and missing diameter")

def stepped(layers):
    # A single watertight shell with triangulated shoulders.
    points, sides = [], []
    for z, x0, x1, y0, y1 in layers:
        o=len(points)
        points += [[x0,y0,z],[x1,y0,z],[x1,y1,z],[x0,y1,z]]
        if not o:
            sides += [[0,2,1],[0,3,2]]
            continue
        for i in range(4):
            j = (i+1)%4
            sides += [[o-4+i,o-4+j,o+j],[o-4+i,o+j,o+i]]
    sides += [[o,o+1,o+2],[o,o+2,o+3]]
    return dict(vertices=points,faces=sides)

terrace=stepped([(0,-2,2,-2,2),(1,-2,2,-2,2),(1,-1,1,-1,1),(3,-1,1,-1,1)])
assert not design.design(obj,door,terrace,f,1)
hint=design.design(obj,door,terrace,f,1,adaptive=True)
assert hint["adaptive"] and hint["shape"]=="STACK" and hint["bands"]==2
assert hint["votes"]>=3
loft=stepped([(0,0,4,0,2),(3,1,3,0,1)])
assert design.complex_profile(**loft)["shape"]=="LOFT"
assert design.complex_profile(**stepped([(0,0,4,0,2),(3,1,2,0,1)])) is None
assert design.complex_profile(**wedge) is None
assert design.complex_profile(**stepped([(i*.001,0,1,0,1) for i in range(34)])) is None
split=dict(vertices=[terrace["vertices"][i] for face in terrace["faces"] for i in face],
           faces=[[3*i,3*i+1,3*i+2] for i in range(len(terrace["faces"]))])
assert design.complex_profile(**split)==design.complex_profile(**terrace)
obj.lm_bonsai_scale_ports=False
assert design.design(obj,valve,box,f,1,adaptive=True)["scalePorts"] is False
assert "scalePorts" not in design.design(obj,valve,box,f,1)
print("PASS · stepped profiles, eccentric loft, welded vertices, wedge rejection and port-size policy")

def shaped(stations, n=8):
    v,t=[],[]
    for z,rx,ry,turn in stations:
        offset = len(v)
        for i in range(n):
            theta = i*math.tau/n
            x,y = rx*math.cos(theta), ry*math.sin(theta)
            v.append([x*math.cos(turn)-y*math.sin(turn),x*math.sin(turn)+y*math.cos(turn),z])
        if offset:
            for i in range(n):
                a=offset+i
                b=offset+(i+1)%n
                t.extend([[a-n,b-n,b],[a-n,b,a]])
    for i in range(1,n-1):
        t.extend([[0,i+1,i],[offset,offset+i,offset+i+1]])
    return dict(vertices=v,faces=t)

twisted=shaped([(0,1,.6,0),(2,.8,.4,.35)],4)
curved=shaped([(0,1,.8,0),(.65,.65,.5,0),(1.3,.7,.6,0),(2,1,.8,0)])
for part, shape, count in ((twisted,"TWIST",1),(curved,"CURVED",3)):
    hint=design.design(obj,door,part,f,1,adaptive=True,spatial=True)
    assert hint and hint["shape"]==shape and hint["mapped"] and hint["bands"]==count, hint
    assert design.design(obj,door,part,f,1,adaptive=True) is None
    assert design.spatial_profile(part["vertices"],part["faces"][:-1]) is None
    assert design.spatial_profile(part["vertices"],[q[::-1] for q in part["faces"]])["shape"]==shape
    assert design.spatial_profile(part["vertices"],part["faces"]+part["faces"][:1]) is None
    split=[part["vertices"][i] for face in part["faces"] for i in face]
    assert design.spatial_profile(split,np.arange(len(split)).reshape(-1,3))["shape"]==shape
assert design.spatial_profile(**wedge) is None
assert design.spatial_profile(**shaped([(0,1,1,0),(1,1,1,.03)],65)) is None
assert design.design(obj,door,loft,f,1,adaptive=True,spatial=True)["shape"]=="LOFT"
print("PASS · curvature, twist, winding, split vertices, protocol 19 and invalid topology")

from lumora_blender.bonsai_continuous import recognize, opening
inclined=shaped([(0,1,1,0),(1,.75,.75,.09),(2,1,.8,.18)],16)
for point in inclined['vertices']:
    point[2] += point[0]*(.08+.05*point[2])
smooth=recognize(**inclined)
assert smooth and len(smooth["sections"])==3 and smooth["shape"]=="SMOOTH",smooth
assert all(len(r)==16 for r in smooth["sections"])
assert not recognize(**twisted)
assert not recognize(inclined["vertices"],inclined["faces"][:-1])
seams=[inclined["vertices"][i] for t in inclined["faces"] for i in t]
assert recognize(seams,np.arange(len(seams)).reshape(-1,3))["bands"]==2
assert recognize(inclined["vertices"],[t[::-1] for t in inclined["faces"]])["bands"]==2
obj.lm_bonsai_choose=True
obj.lm_bonsai_surface="SMOOTH"
obj.lm_bonsai_fit_mm=8.5
wire=bpy.data.meshes.new("Vano")
wire.from_pydata([(math.cos(i*math.pi/8),0,math.sin(i*math.pi/8)) for i in range(16)],
                 [(i,(i+1)%16) for i in range(16)],[])
curve=bpy.data.objects.new("Vano",wire)
bpy.context.scene.collection.objects.link(curve)
curve.location.x=1
bpy.context.view_layer.update()
obj.lm_bonsai_cut=curve.name
out=design.design(obj,door,inclined,f,1,True,True,True)
assert out["toleranceMM"]==8.5 and len(out["cut"])==16 and out["cut"][0]==[2.,0.,0.]
assert design.design(obj,door,inclined,f,1,True,True) is None
assert out["native"] and out["shape"]=="SMOOTH"
obj.lm_bonsai_native=False
assisted=design.design(obj,door,inclined,f,1,True,True,True)
assert not assisted["native"] and assisted["cut"]==out["cut"]
obj.lm_bonsai_native=True
obj.lm_bonsai_surface="MESH"
assert design.design(obj,door,curved,f,1,True,True,True)["shape"]=="CURVED"
assert "native" not in design.design(obj,door,curved,f,1,True,True,True)
print("PASS · native and assisted smooth families, free cut and compatibility")

from lumora_blender.bonsai_continuous import template_hint
def sample(tilt, turn):
    points = []
    for j in range(4):
        for i in range(24):
            angle=i*math.tau/24
            x,y=math.cos(angle),.6*math.sin(angle)
            theta=turn*j/3
            x,y=x*math.cos(theta)-y*math.sin(theta),y*math.cos(theta)+x*math.sin(theta)
            points.append([4+x*math.cos(tilt),y-2,1+j+x*math.sin(tilt)])
    return points
indices=[list(range(i,i+24)) for i in range(0,96,24)]
for tilt,spin,kind in [(0,0,"AXIAL"),(.22,0,"TILTED"),(0,.55,"TWISTED"),(.22,-.42,"BOTH")]:
    points=sample(tilt,spin)
    assert template_hint(points,indices)==kind
    assert template_hint(points,[r[::-1] for r in indices[::-1]])==kind
assert "templateHint" not in out and "templateHint" not in assisted
obj.lm_bonsai_surface="SMOOTH"
r=design.design(obj,door,inclined,f,1,True,True,True,True)
assert r["templateHint"]=="BOTH" and r["native"] and len(r["cut"])==16
obj.lm_bonsai_native=False
assert "templateHint" not in design.design(obj,door,inclined,f,1,True,True,True,True)
print("PASS · template hints for tilt, twist, combined geometry and legacy transport")

from lumora_blender.bonsai_continuous import nonparallel
assert "angleControls" not in r  # transfer 23
assert "angleControls" not in design.design(obj,door,inclined,f,1,True,True,True,True,True)
obj.lm_bonsai_native=True
obj.lm_bonsai_angles="AUTO"
angled=design.design(obj,door,inclined,f,1,True,True,True,True,True)
assert angled["angleControls"] and angled["cut"]==r["cut"]
obj.lm_bonsai_angles="FIXED"
assert "angleControls" not in design.design(obj,door,inclined,f,1,True,True,True,True,True)
obj.lm_bonsai_angles="REQUIRE"
assert design.design(obj,door,inclined,f,1,True,True,True,True,True)["angleControls"]
points=sample(.22,.4)
assert not nonparallel(points,indices)
for q in points[24:48]:
    q[2]+=.02*(q[0]-4)
assert nonparallel(points,indices)
assert nonparallel(points,[s[::-1] for s in indices[::-1]])
assert not nonparallel([[0,0,1]]*96,indices)
print("PASS · adaptive angles, parallel ends, protected opening and v23 compatibility")

# A planar side extending through three stations is not another end cap.
frame=shaped([(0,1,1,0),(.14,1,1,0),(.28,1,1,0)],32)
for v in frame["vertices"]:
    v[2]*=1-.14*v[0]
proposal=recognize(**frame,automatic=False)
assert proposal and proposal["bands"]==2 and nonparallel(frame["vertices"],proposal["sections"])
print("PASS · inclined opening with coplanar side strips")

def propose(target, nested=True):
    return design.design(obj,target,inclined,f,1,True,True,True,True,True,nested)
obj.lm_bonsai_angles="AUTO"
obj.lm_bonsai_nesting="AUTO"
assert propose(door)["nesting"]=="AUTO"
assert propose(valve)["nesting"]=="AUTO"
free=api.root.create_entity(f,ifc_class="IfcFurniture")
assert "nesting" not in propose(free)
obj.lm_bonsai_nesting="ADAPTIVE"
assert propose(free)["nesting"]=="ADAPTIVE"
assert "nesting" not in propose(door,False)  # revitTransfer24
obj.lm_bonsai_nesting="STEPS"
steps=propose(valve)
assert steps["nesting"]=="STEPS" and not steps["scalePorts"]
assert len(steps["ports"])==1 and steps["ports"][0]["width"]==.05
assert propose(door)["cut"]==r["cut"]
obj.lm_bonsai_nesting="DIRECT"
assert "nesting" not in propose(door)
obj.lm_bonsai_nesting="ADAPTIVE"
obj.lm_bonsai_angles="FIXED"
assert "nesting" not in propose(door)
obj.lm_bonsai_angles="AUTO"
obj.lm_bonsai_native=False
assert "nesting" not in propose(door)
print("PASS · nested design preference, wall contour, fixed ports and v24")

# A v25 receiver must never see the new mode. The explicit preference
# survives save/reopen without shifting any older RNA enum values.
obj.lm_bonsai_native=True
obj.lm_bonsai_nesting="CONTINUOUS"
assert "nesting" not in propose(valve)
def continuous_request(target):
    return design.design(obj,target,inclined,f,1,True,True,True,True,True,True,True)
window=continuous_request(door)
fitting=continuous_request(valve)
assert window["cut"]==r["cut"] and window["angleControls"]
assert fitting["ports"]==steps["ports"] and not fitting["scalePorts"]
assert all(x["nesting"]=="CONTINUOUS" and x["native"] for x in [window,fitting,continuous_request(free)])
obj.lm_bonsai_angles="FIXED"
assert "nesting" not in continuous_request(door)
print("PASS · continuous nested request, exact opening and nominal port, v25 compatibility")

obj.lm_bonsai_nesting="NATIVE_SIZE"
assert "nesting" not in continuous_request(door)
def sized(target):
    return design.design(obj,target,inclined,f,1,True,True,True,True,True,True,True,True)
assert sized(door)["cut"]==r["cut"] and "angleControls" not in sized(door)
obj.lm_bonsai_angles="AUTO"
obj.lm_bonsai_scale_ports=True
assert sized(valve)["ports"]==steps["ports"] and sized(valve)["scalePorts"]
assert all(sized(x)["nesting"]=="NATIVE_SIZE" and sized(x)["angleControls"] for x in [door,valve,free])
print("PASS · independent native dimensions, protected v26, scalable connectors")
