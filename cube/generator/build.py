"""python build.py K1 [vystupni_slozka]  ->  K1-telo-bila.3mf, K1-vklady-cerna.3mf, K1-sestava.sc
pip install solidcraft opencv-contrib-python shapely numpy"""
import os, sys, math, numpy as np, solidcraft as sc
from geom import *
K=sys.argv[1]; ids=alloc()[0][K]; OUT=os.path.join(os.path.abspath(sys.argv[2] if len(sys.argv)>2 else '.'),'')
W="#f2f2ee"; BK="#1b1b1b"
def polys(p): return [q for q in getattr(p,'geoms',[p]) if q.geom_type=='Polygon' and q.area>1e-6]
cnt=0
def prism(d,poly,origin,xd,yd,h,op,body=None,targets=None):
    """vytlaci polygon (s otvory) po normale xd x yd od roviny origin"""
    global cnt
    for q in polys(poly.simplify(1e-6)):
        cnt+=1; nm=f"S{cnt}"
        d.cmd.sketch.create(plane=dict(origin=[float(a) for a in origin],x_dir=list(map(float,xd)),y_dir=list(map(float,yd))),name=nm)
        for ring in [q.exterior,*q.interiors]:
            d.cmd.sketch.line(points=[[round(a,6),round(b,6)] for a,b in ring.coords[:-1]],closed=True)
        d.cmd.sketch.finish()
        rp=q.representative_point()
        kw=dict(distance=h,operation=op,name=f"E{cnt}",profiles=[{"point":[rp.x,rp.y]}])
        if body: kw.update(body_name=body) if op=='new' else kw.update(targets=[body])
        d.cmd.solid.extrude(**kw)
def layers(f): return [black(ids[f],0. if f in('+Z','-Z') else round(LH*i,3)) for i in range(5)]
def frame(f): return map(np.array,FACES[f])
def make_body(d):
    d.cmd.solid.box(length=E,width=E,height=E,center=[0,0,0],body_name=f"{K}_telo")
    B=f"{K}_telo"
    h=50
    ed=[[a*h,b*h,0] for a in(-1,1) for b in(-1,1)]+[[a*h,0,b*h] for a in(-1,1) for b in(-1,1)]+[[0,a*h,b*h] for a in(-1,1) for b in(-1,1)]
    d.cmd.solid.chamfer(edges=ed,distance=1,name="Srazeni hran")
    vol=0
    for f in FACES:
        n,u,v=frame(f); L=layers(f); at=lambda dep:n*(50-dep)
        if f=='-Z' : prism(d,L[0],at(REC_B),u,v,REC_B,'cut'); vol+=L[0].area*REC_B
        elif f=='+Z': prism(d,L[0],at(REC),u,v,REC,'cut'); vol+=L[0].area*REC
        else:
            for i in range(4,-1,-1): prism(d,L[i],at(LH*(i+1)),u,v,LH*(i+1),'cut'); vol+=L[i].area*LH
        rec=REC_B if f=='-Z' else REC; r=MAG/2
        for a,b,pole in magnets(f):
            c=n*(50-SEAT)+u*a+v*b; top=rec
            if f=='-Z':     # postupne premosteni: drazka 45, ctverec 45, osmiuhelnik, kruh
                sg=np.sign(a*b); ang=-45 if sg>0 else 45
                sh=[affinity.rotate(box(-60,-r,60,r),ang,origin=(0,0)),affinity.rotate(box(-r,-r,r,r),45,origin=(0,0)),
                    Polygon([(r/math.cos(math.pi/8)*math.cos(math.pi/8+j*math.pi/4),r/math.cos(math.pi/8)*math.sin(math.pi/8+j*math.pi/4)) for j in range(8)])]
                for j,s in enumerate(sh):
                    p=affinity.translate(s,a,b).intersection(L[0]); p=[q for q in polys(p) if q.distance(Point(a,b))<1e-6][0]
                    prism(d,p,at(rec+LH*(j+1)),u,v,LH,'cut')
                top=rec+3*LH
            prism_h=SEAT-top
            d.cmd.solid.cylinder(diameter=MAG,height=prism_h,base=list(map(float,c)),axis=list(map(float,n)),operation='cut',targets=[B])
            if n[2]==0:     # bocni otvory: 0,3 mm rezerva na proveseny strop
                d.cmd.solid.cylinder(diameter=MAG,height=prism_h,base=list(map(float,c+np.array([0,0,.3]))),axis=list(map(float,n)),operation='cut',targets=[B])
            if pole=='N':   # drazka na dne = pol N ven
                g=affinity.translate(affinity.rotate(box(-6,-1,6,1),-45*np.sign(a*b),origin=(0,0)).intersection(Point(0,0).buffer(r-.05,64)),a,b)
                g=affinity.translate(affinity.rotate(box(-4.9,-1,4.9,1),-45*np.sign(a*b),origin=(0,0)),a,b)
                prism(d,g,at(SEAT+.4),u,v,.4,'cut')
    d.cmd.appearance.assign(bodies=[B],color=W); return B,vol
def inlay_layers(f): return [p.buffer(-CLR,join_style='mitre') for p in layers(f)[:4]]
def make_inlay(d,f,origin,xd,yd,nm,sgn):
    """vrstvy se smerem dovnitr zuzuji; origin = rovina povrchu, sgn=-1: hloubka jde proti normale xd x yd"""
    L=inlay_layers(f); n=np.cross(xd,yd)
    if f in('+Z','-Z'): L=[L[0]]; hs=[T_IN]
    else: hs=[LH*(i+1) for i in range(4)]
    first=True
    for p,h in sorted(zip(L,hs),key=lambda q:-q[1]):
        if sgn>0: p=affinity.scale(p,-1,1,origin=(0,0))
        prism(d,p,origin if sgn>0 else np.array(origin)-n*h,xd,yd,h,'new' if first else 'join',body=nm); first=False
    d.cmd.appearance.assign(bodies=[nm],color=BK)
if __name__=='__main__':
    names={f:f"{K}_vklad_{'plus' if f[0]=='+' else 'minus'}{f[1]}_ID{ids[f]}" for f in FACES}
    with sc.session() as d:
        B,v=make_body(d); print(d.changes()[:400] if isinstance(d.changes(),str) else d.changes())
        d.cmd.file.export_3mf(path=OUT+f'{K}-telo-bila.3mf',bodies=[B],quality='fine')
        for f in FACES:
            n,u,vv=frame(f); make_inlay(d,f,n*50,u,vv,names[f],-1)
        r=d.cmd.inspect.interference(); print('kolize',str(r)[:600])
        d.cmd.file.save(path=OUT+f'{K}-sestava.sc')
    with sc.session() as d:
        for i,f in enumerate(FACES): make_inlay(d,f,np.array([80*(i%3),80*(i//3),0.]),(1,0,0),(0,1,0),names[f],1)
        print(d.changes())
        d.cmd.file.export_3mf(path=OUT+f'{K}-vklady-cerna.3mf',bodies=list(names.values()),quality='fine')
