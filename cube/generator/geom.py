"""Measuring cube 100 mm - shared geometry (mm). Face: u=right, v=up seen from outside, u x v = normal."""
import cv2, math, numpy as np
from shapely.geometry import box, Polygon, Point
from shapely.ops import unary_union
from shapely import affinity
E=100.; M=12.5; H=37.5; LH=.2
CLR=.10; MAG=10.2; T_IN=.8; REC=1.0; REC_B=1.4   # REC_B: bottom face, to spare for sagging bridges
SEAT=4.2                                         # depth of the bottom of the magnet hole from the surface
MC=31.25
FACES={'+X':((1,0,0),(0,1,0),(0,0,1)),'-X':((-1,0,0),(0,-1,0),(0,0,1)),'+Y':((0,1,0),(-1,0,0),(0,0,1)),
       '-Y':((0,-1,0),(1,0,0),(0,0,1)),'+Z':((0,0,1),(1,0,0),(0,1,0)),'-Z':((0,0,-1),(1,0,0),(0,-1,0))}
D=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_250)
def grid(i): return cv2.aruco.generateImageMarker(D,i,6)>127
def usable(g):
    for r in range(5):
        for c in range(5):
            q=g[r:r+2,c:c+2]
            if q[0,0]==q[1,1]!=q[0,1]==q[1,0]: return False
    return cv2.connectedComponents((~g).astype(np.uint8),connectivity=4)[0]==2
def black(i,t=0.):
    g=grid(i); w=[box(-H+c*M,H-(r+1)*M-t,-H+(c+1)*M,H-r*M) for r in range(6) for c in range(6) if g[r,c]]
    if t: w.append(box(-H-1,H-t,H+1,H+1))
    return box(-H,-H,H,H).difference(unary_union(w)) 
def magnets(f):
    """[(u,v,pole)]: cubes with the same orientation attract each other along all axes"""
    n,u,v=map(np.array,FACES[f]); ax=int(np.argmax(abs(n))); s=n[ax]
    p=np.zeros(3); p[(ax+1)%3]=MC; p[(ax+2)%3]=-MC
    return [(float(p@u),float(p@v),'N' if s>0 else 'S'),(float(-p@u),float(-p@v),'S' if s>0 else 'N')]
def longest(i,ang):
    """longest unsupported bridge (mm) in the direction ang"""
    b=affinity.rotate(black(i),-ang,origin=(0,0)); best=0
    for y in np.arange(-53,53,.25):
        x=b.intersection(box(-60,y,60,y+.01))
        for p in getattr(x,'geoms',[x]):
            if not p.is_empty: best=max(best,p.bounds[2]-p.bounds[0])
    return best
def bridge_angle():
    (a,b,_),_2=magnets('-Z'); return 135. if a*b>0 else 45.
def alloc():
    ids=[i for i in range(250) if usable(grid(i))]; a=bridge_angle()
    L=sorted((round(longest(i,a),1),i) for i in ids); bot=[i for _,i in L[:4]]
    rest=[i for i in ids if i not in bot]
    return {f'K{k+1}':dict(zip(['+X','-X','+Y','-Y','+Z','-Z'],rest[5*k:5*k+5]+[bot[k]])) for k in range(4)},L
if __name__=='__main__':
    a,L=alloc(); print(a); print('bridges',L[:8],'angle',bridge_angle())
    for f in FACES: print(f,magnets(f))
