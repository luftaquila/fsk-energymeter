"""FSK wireless R5-E3 180 deg / R7-F external SMA antenna. Run with Python 3.12 and CadQuery 2.8 in a new folder.
For the paired tray, lid and A/B adapters run mounts.py. This script checks the enclosure alone.
BOARD, GPS, SMA and compressed seal are dimensional references, not print parts.
Prototype only. The mounting, insertion tolerance and enclosure seal need physical validation.
"""
import cadquery as cq, math, itertools, json, os, tempfile, zipfile

from pathlib import Path

def box(a,b,c,d,z,end,r=0):
    p=cq.Workplane("XY").box(b-a,d-c,end-z, centered=(True,True,False)).translate(((a+b)/2,(c+d)/2,z))
    return p.edges("|Z").fillet(r) if r else p
def pin(x,y,z,t,r):
    return cq.Workplane("XY",origin=(x,y,z)).circle(r).extrude(t-z)
def tube(x,z,start,end,r):
    return cq.Workplane("XZ",origin=(x,end,z)).circle(r).extrude(end-start)
def sh(p):
    return p.val() if isinstance(p,cq.Workplane) else p
def pack(items):
    return cq.Compound.makeCompound([sh(p) for p in items])
def screw(x,y,z,length,diameter,head,h,key,reverse=False):
    sign=-1 if reverse else 1
    base=cq.Workplane("XY",origin=(x,y,z)).circle(head/2).extrude(h*sign)
    base=base.edges("<Z" if reverse else ">Z").chamfer(.13)
    socket=cq.Workplane("XY",origin=(x,y,z+.43*h*sign)).polygon(6,key/math.cos(math.pi/6)).extrude(h*sign)
    return base.cut(socket).union(cq.Workplane("XY",origin=(x,y,z)).circle(diameter/2).extrude(-sign*length))
def bb(s):
    b=sh(s).BoundingBox()
    return [round(a,4) for a in (b.xmin,b.xmax,b.ymin,b.ymax,b.zmin,b.zmax)]
def clear(a,b):return round(sh(a).distance(sh(b)),3)
def clash(a,b):
    A,B=bb(a),bb(b)
    if any(A[n+1]<=B[n]+1e-6 or B[n+1]<=A[n]+1e-6 for n in (0,2,4)):return 0
    return round(sh(a).intersect(sh(b)).Volume(),6)
# In the lid-off view the PCB and GPS sit against the left wall.
# The existing PCB is translated only. The SMA recess is on the right.
WALL_X=34.0
BOARD_DX=-0.20
# X across the case, Y up the hoop, Z towards the lid. PCB underside
# and GPS lower edge both face -Z. The bottom of the socket is horizontal.
GPS_X=-5.65
GPS_BACK=42.05
PATCH_PCB=0.80
PATCH_CERAMIC=4.00
EDGE=PATCH_PCB+PATCH_CERAMIC
GPS_Y=GPS_BACK+EDGE/2
GPS_FLOOR=0.0
GPS_DX=GPS_X-11.25
GPS_DY=GPS_BACK-57.6
GPS_DZ=GPS_FLOOR-3.6
SEAT_X=(-18.60,7.30)
RAIL_HEIGHT=3.60
TOP_ENTRY=19.35
GROOVE=5.00     # finished width, identical on tray and lid
SIDE_GAP=round((GROOVE-EDGE)/2,4)
def groove_limits(width):
    # Both parts share a datum. Other widths take patches of width - 2*SIDE_GAP.
    low=GPS_BACK-SIDE_GAP
    return low,low+width
TOP_GAP=0.50
STOP_Z=GPS_FLOOR+25.0+TOP_GAP
RETURN=1.75     # overlap on each edge of the 25 mm reference assembly
def gnss_components():
    # Reference active patch. Keep the shield and coax fixed when changing edge thickness.
    split=57.60+PATCH_PCB
    face=57.60+EDGE
    def layer(y1,y2,r=.55):return box(-1.25,23.75,y1,y2,3.6,28.6).edges("|Y").fillet(r)
    q=dict(GNSS_BASE=layer(57.6,split),
           GNSS_CERAMIC=layer(split,face,1.0),
           GNSS_FACE=tube(11.25,16.1,face,face+.50,.8),
           GNSS_LNA=box(2.35,20.15,55.90,57.60,7.2,25.).edges("|Y").fillet(.9))
    return {name:part.translate((GPS_DX,GPS_DY,GPS_DZ)) for name,part in q.items()}
def rails(gap=GROOVE):
    """Two bottom channels, below the entire path of the board."""
    assert 4.10<=gap<=5.95
    y,f=groove_limits(gap)
    x0,x1=SEAT_X
    z=RAIL_HEIGHT
    def side(a,b,u,v):
        block=box(a,b,y-2.,f+2.35,-.12,z)
        section=[(y,-.25),(f,-.25),(f,z-.70),(f+.55,z),
                 (f+.55,z+.5),(y-.55,z+.5),(y-.55,z),(y,z-.70)]
        slot=cq.Workplane("YZ",origin=(u,0,0)).polyline(section).close().extrude(v-u)
        return block.cut(slot)
    left=side(x0-2.4,GPS_X-12.5+RETURN,x0,GPS_X-10.5)
    right=side(GPS_X+12.5-RETURN,x1+2.4,GPS_X+10.5,x1)
    return left,right
def upper(gap=GROOVE):
    """Downward-opening grooves at the two upper corners. The left side is
    backed by the existing wall. Keep the middle clear for the GPS lead.
    """
    assert 4.10<=gap<=5.95
    x0,x1=SEAT_X
    y,f=groove_limits(gap)
    z=TOP_ENTRY
    def side(a,b,u,v):
        block=box(a,b,y-2.0,f+2.35,z,32.55)
        section=[(y-.55,z-.25),(f+.55,z-.25),(f+.55,z),(f,z+.70),
                 (f,STOP_Z),(y,STOP_Z),(y,z+.70),(y-.55,z)]
        slot=cq.Workplane("YZ",origin=(u,0,0)).polyline(section).close().extrude(v-u)
        return block.cut(slot)
    left=side(x0+.35,GPS_X-12.5+RETURN,x0,GPS_X-10.5)
    right=side(GPS_X+12.5-RETURN,x1+2.40,GPS_X+10.5,x1+.10)
    return left,right
def cradle(base,lid,gap):
    left,right=rails(gap)
    a,b=upper(gap)
    return base.union(left).union(right),lid.union(a).union(b)
SMA_X=27.25
HOOP_X=BOARD_DX  # M12 and roll-hoop axes share one X datum
DEPTH=8
LONGER=-37.0
LID_JOINT = 22.85 + DEPTH
LID_SEAT = 2.0          # Material between the mating face and the bolt bearing surface.
LID_HEAD = 2.0
LID_RECESS = .20         # Makes LID_TOP - LID_JOINT 4.20, a whole number of 0.2 mm layers.
M2_LENGTH = 5.0  # Under-head length of all eleven M2 screws, lid and board.
# M2 x 3 x 3.5 inserts (length x knurl). Bore = knurl - 0.4, as CNC Kitchen M2 x 3 (3.6 -> 3.2).
M2_BORE = 3.1
# Board posts keep the 1.3 minimum M2 wall around the bore.
PCB_POST_D = M2_BORE + 2*1.3
# Lid insert bores reach insert length + 1 below the insert top (LID_JOINT - .10), rounded
# down to a 0.2 mm layer with FACE on the bed: 28.6 above the bed.
LID_BORE_FLOOR = LID_JOINT - .10 - 4.15
# The rim bosses keep full radius this far below the joint, so the cone under them still
# leaves the 1.3 wall at LID_BORE_FLOOR.
RIM_DROP = 2.0
LID_TOP = LID_JOINT + LID_SEAT + LID_HEAD + LID_RECESS
LID_INNER = 24.2 + DEPTH  # Keep the original inner face and GPS supports.
# Face seal for a 1 mm silicone cord. The lid prints top face down in 0.2 mm layers, so the
# mating face (4.20 above the bed) and the groove floor (3.60) both sit on layer boundaries.
# Depth 0.60 gives 40 % nominal squeeze and 82 % groove fill; 0.70 cannot print in 0.2 mm layers.
SEAL_WIDTH = 1.60
SEAL_DEPTH = 0.60
# Extra lid bolts on the M12 and SMA rims as (x, side), side +1 on the M12 rim.
# Both sit on one line at x 13. The SMA one keeps its head 4.25 outside the GPS patch
# width. The M12 one is 13.2 right of the M12 axis, so its boss stays 3.4 from the M12
# thread while the board tilts in.
RIM_BOLTS = ((13.0, 1), (13.0, -1))
RIM_BOSS = 1.6 + .8 + SEAL_WIDTH + 1.1  # insert, land, groove, land
def boss(x,y,r,drop):
    """Full radius down to drop below the joint, then a 45 degree cone that prints without support."""
    h=r-.3
    cone=cq.Solid.makeCone(.3,r,h,cq.Vector(x,y,LID_JOINT-drop-h),cq.Vector(0,0,1))
    return cq.Workplane('XY').add(cone).union(pin(x,y,LID_JOINT-drop,LID_JOINT,r))
def detour(x,y,line,side,w=SEAL_WIDTH,z=-1.,h=36.,R=3.):
    """Groove that leaves the centre line y=line on an R arc, passes the bolt at (x, y) on
    the inner side at radius r and returns on a second R arc. Returns the groove and its half span."""
    r=1.6+.8+w/2
    cy=line+side*R
    dx=math.sqrt((R+r)**2-(cy-y)**2)
    tx,ty=dx*r/(R+r),y+(cy-y)*r/(R+r)
    P=lambda a,b:cq.Vector(x+a,b,z)
    def mid(s):
        u,v=tx-dx,ty-cy+line-cy
        n=math.hypot(u,v)
        return P(s*(dx+u/n*R),cy+v/n*R)
    path=cq.Wire.assembleEdges([
        cq.Edge.makeThreePointArc(P(-dx,line),mid(-1),P(-tx,ty)),
        cq.Edge.makeThreePointArc(P(-tx,ty),P(0,y+side*r),P(tx,ty)),
        cq.Edge.makeThreePointArc(P(tx,ty),mid(1),P(dx,line))])
    section=cq.Workplane(cq.Plane(origin=(x-dx,line,z+h/2),xDir=(0,1,0),normal=(1,0,0))).rect(w,h)
    return section.sweep(cq.Workplane('XY').add(path)),dx
RAMP_START=19.9
def roof_z(x):return RAMP_START+WALL_X-x
PCB_POSTS = {"H1": (-14.98 + BOARD_DX, 3.05), "H3": (-15.05 + BOARD_DX, 35.1),
             "H4": (25.50 + BOARD_DX, 16.90)}
# Post bore bottom at the inner floor. An M2 x 5 through the board ends 0.6 above it,
# and the 2.0 mm floor stays closed below.
POST_BORE = 0.

def check_posts(tray):
    """Require the entire annulus at all heights, plus a clear blind bore."""
    for ref, (x, y) in PCB_POSTS.items():
        bore = pin(x, y, POST_BORE, 4.2, M2_BORE/2)
        post = sh(pin(x, y, 0, 4., PCB_POST_D/2).cut(bore))
        missing = post.cut(sh(tray)).Volume()
        assert missing < 1e-5, (ref, 'missing post volume', missing)
        assert clash(tray, bore) < 1e-5, (ref, 'obstructed insert')
        floor = sh(pin(x, y, FACE, POST_BORE, M2_BORE/2))
        assert floor.cut(sh(tray)).Volume() < 1e-5, (ref, 'open insert floor')

def check_lid_bores(tray, inserts):
    """Require the 1.3 M2 wall from each lid insert top to the bore floor, and a closed floor."""
    r = M2_BORE/2
    for s in inserts.Solids():
        b = s.BoundingBox()
        x, y = (b.xmin+b.xmax)/2, (b.ymin+b.ymax)/2
        wall = pin(x, y, LID_BORE_FLOOR, b.zmax, r+1.3).cut(pin(x, y, LID_BORE_FLOOR-1, b.zmax+1, r))
        assert sh(wall).cut(tray).Volume() < 1e-5, ((x, y), 'thin lid insert wall')
        assert sh(pin(x, y, LID_BORE_FLOOR-1, LID_BORE_FLOOR, r)).cut(tray).Volume() < 1e-5, ((x, y), 'open lid insert floor')
        assert clash(tray, pin(x, y, LID_BORE_FLOOR, b.zmax, r)) < 1e-5, ((x, y), 'obstructed lid insert')

# Rear mounting grid. Z=0 is the inner floor, and FACE rests on the print bed.
X = (-23., 32.)
Y = (-1.5, 53.5)
FACE = -2.
SEAT_DEPTH, FLOOR, BOSS_RADIUS = 6., 1.5, 3.8
# M3 x 5 x 5 (length x knurl) in a 4.4 mm bore, the same insert as the meter.
M3_INSERT, SEAT_BORE = 5.0, 4.4


def build(gap=GROOVE, *, seats=True):
    # y points up the hoop. z=0 is the inside of the floor. All dimensions in mm.
    extra=14.0+LONGER
    left,right,front,sky=-27.,36.,-5.5,80.5+extra
    top,back=26+DEPTH,-2
    axis=14.1012
    def level(y):return LID_JOINT
    def plane(delta=0):
        return cq.Workplane("YZ",origin=(-40,0,0)).polyline([(-10,-10),(105,-10),(105,level(105)+delta),(-10,level(-10)+delta)]).close().extrude(85)
    def outer(z,h):return box(left,right,front,sky,z,h,3.4)
    inner_front = -.6
    def opening(z,h):return box(-18.6,27.6,inner_front,76.5+extra,z,h,1.1)
    slope=plane()
    base=outer(back,top).intersect(slope).cut(opening(0,top+2))
    lid=outer(back,LID_TOP).cut(slope).cut(opening(-1,LID_INNER))
    # A single planar face seal on the lid underside, SEAL_WIDTH x SEAL_DEPTH. The groove keeps
    # its outer edge, widens inwards and passes inside the two rim bolts on local lid bosses.
    w=SEAL_WIDTH
    band=box(-21.3,30.3,-4.7,79.2+extra,-1,27+DEPTH,3.7).cut(box(-21.3+w,30.3-w,-4.7+w,79.2+extra-w,-2,28+DEPTH,3.7-w))
    rims=[(x,front+3.1 if side>0 else sky-3.1,side) for x,side in RIM_BOLTS]
    for x,y,side in rims:
        line=-4.7+w/2 if side>0 else 79.2+extra-w/2
        jog,half=detour(x,y,line,side)
        band=band.cut(box(x-half,x+half,line-w,line+w,-2,28+DEPTH)).union(jog)
        lid=lid.union(pin(x,y,LID_JOINT,LID_TOP,RIM_BOSS).intersect(outer(back,LID_TOP)))
    gasket=band.cut(slope).intersect(plane(SEAL_DEPTH))
    lid=lid.cut(gasket)
    if gap is not None: base,lid=cradle(base,lid,gap)
    screws=[];inserts=[]
    corners=[(x,y) for x in (left+3.1,right-3.3) for y in (1.5,38.5+extra/2,75.5+extra)]
    for x,y in corners+[(x,y) for x,y,side in rims]:
        level0=level(y)
        flat=level0-.10
        head=level0+LID_SEAT
        lid=lid.cut(pin(x,y,-1,LID_TOP+1,1.15)).cut(pin(x,y,head,LID_TOP+1,2.2))
        base=base.cut(pin(x,y,LID_BORE_FLOOR,24+DEPTH,M2_BORE/2))
        screws.append(screw(x,y,head,M2_LENGTH,2,3.8,LID_HEAD,1.5))
        inserts.append(pin(x,y,flat-3,flat,M2_BORE/2).cut(pin(x,y,flat-3.1,flat+.1,1.01)))
    # 2 mm panel with constant cross section, flat seal land at least 0.8 on the front wall.
    # A single slope links the 2 mm panel to the 4.9 mm sealing rim.
    # Keep the last 4.50 mm below the seal flat and full thickness.
    rim=level(0)-4.50
    recess=(cq.Workplane("YZ",origin=(BOARD_DX-8.95,0,0))
            .polyline([(-3.50,5.30),(-3.50,22.58),
                       (inner_front,rim),(.15,rim),(.15,5.30)])
            .close().extrude(17.90))
    cutout=tube(12.5,axis,-5.6,-3.4,6.1).intersect(box(7.2,17.8,-6,-3,5.7,21.7))
    base=base.cut(recess).cut(cutout.translate((BOARD_DX-12.50,0,0)))
    # Front end fully closed. Taper the inner roof 45 degrees under the screw rail.
    h=roof_z(26.1)
    profile=[(WALL_X,0),(26.1,0),(26.1,h),(WALL_X,RAMP_START)]
    pocket=(cq.Workplane('XZ',origin=(0,53.5,0)).polyline(profile).close().extrude(53.5-inner_front)
            .edges('|Z and >X').fillet(.70))
    base=base.cut(pocket)
    # Machine the side pocket before adding the posts. It crosses H4 at X=26.1.
    board=box(-18.+BOARD_DX,28.5+BOARD_DX,0,38.50,4.0,5.6,2.0)
    pc_s=[];pc_i=[]
    for x,y in PCB_POSTS.values():
        board=board.cut(pin(x,y,3.9,5.7,1.10))
        post=pin(x,y,-.15,4.0,PCB_POST_D/2)
        base=base.union(post).cut(pin(x,y,POST_BORE,4.2,M2_BORE/2))
        pc_s.append(screw(x,y,5.6,M2_LENGTH,2,3.8,2,1.5))
        pc_i.append(pin(x,y,1.0,4.0,M2_BORE/2).cut(pin(x,y,.8,4.1,1.01)))
    # Rim bolt bosses grow inwards under the seal land. Cut the insert bore again through them.
    for x,y,side in rims:
        base=base.union(boss(x,y,RIM_BOSS,RIM_DROP).intersect(outer(back,LID_JOINT)))
        base=base.cut(pin(x,y,LID_BORE_FLOOR,24+DEPTH,M2_BORE/2))
    elems=list(gnss_components().values())
    patch=elems[0]
    for e in elems[1:]:patch=patch.union(e)
    # GCT CAB602RF dimensional study. The O-ring is captive inside the flange
    # envelope. The antenna shape is a simplified outline from TI.96.A113 p12.
    x=SMA_X
    z=16.1
    def ring(start,end,rad):return tube(x,z,start,end,rad)
    def D(start,end,rad,flat):return ring(start,end,rad).intersect(box(x-10,x-rad+flat,start-.1,end+.1,z-10,z+10))
    base=base.cut(D(53.45,57.55,3.25,6.00))
    def hexagon(af,start,end):
        return cq.Workplane("XZ",origin=(x,end,z)).polygon(6,af/math.cos(math.pi/6)).extrude(end-start).rotate((x,start,z),(x,end,z),90)
    smabody=hexagon(11,50.1,53.5).union(D(53.5,66.5,3.175,5.85)).cut(ring(50.0,50.3,.65))
    strain=ring(40.1,50.1,1.7).cut(ring(40.0,50.2,.65))
    smawasher=ring(57.5,58.6,5.1).cut(ring(57.4,58.7,3.3))
    smanut=hexagon(8,58.6,60.35).cut(ring(58.5,60.45,3.25))
    # Assumed nut to plug skirt gap 0.55. Do not use the envelope as a mating datum.
    y0=60.9
    lower=ring(y0,y0+9,6.35).cut(ring(y0-.05,66.55,3.25))
    # Simple rounded envelope of the hinge and tapered radome
    upper=ring(y0+9,y0+30.8,6.35).union(
        cq.Solid.makeCone(6.5,5.5,172.2,cq.Vector(x,y0+30.8,z),cq.Vector(0,1,0)))
    solids=dict(TRAY=base,LID=lid,SEAL=gasket,LID_SCREWS=pack(screws),LID_INSERTS=pack(inserts),PCB_SCREWS=pack(pc_s),PCB_INSERTS=pack(pc_i),GPS=patch,SMA_BODY=smabody,SMA_BOOT=strain,SMA_WASHER=smawasher,SMA_NUT=smanut,SMA_COUPLER=lower,WHIP=upper,BOARD=board)
    if seats:
        # The two left corners are already solid. Fill the two in the SMA pocket.
        for x,y in itertools.product(X,Y):
            if x == X[1]:
                base = base.union(pin(x,y,-.1,FACE+SEAT_DEPTH+FLOOR,BOSS_RADIUS))
            base = base.cut(pin(x,y,FACE-.1,FACE+SEAT_DEPTH,SEAT_BORE/2))
        solids.update(TRAY=base)
    return {k:sh(v) for k,v in solids.items()}


if __name__=="__main__":
    d=build()
    check_posts(d["TRAY"])
    check_lid_bores(d["TRAY"], d["LID_INSERTS"])
    for k,v in d.items():
        print(k,bb(v),v.isValid(),len(v.Solids()),flush=True)
        assert v.isValid() and v.Volume()>0
        if k in ('TRAY','LID','SEAL'):
            assert len(v.Solids())==1
            cq.exporters.export(v,k+'.step')
        if k.startswith('SMA') or k in ('TRAY','LID','SEAL','LID_SCREWS','LID_INSERTS','PCB_SCREWS','PCB_INSERTS','WHIP'):
            v.exportStl(k+'.stl',tolerance=.015,angularTolerance=.10,relative=False)
    a=cq.Assembly(name="R5E3_180_R7F")
    for k,v in d.items():a.add(v,name=k)
    a.export('Fit_reference.step')
    errors=[]
    for (k,x),(n,y) in itertools.combinations(d.items(),2):
        v=clash(x,y)
        if v>0.0001:errors.append((k,n,v))
    print('pair interference mm^3',errors,flush=True)
    assert not errors
