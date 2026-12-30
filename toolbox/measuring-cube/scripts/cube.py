#!/usr/bin/env python3
"""Measuring from photos with the measuring cube (ArUco 4x4, 100 mm edge). Needs: numpy, scipy, opencv-contrib-python, pillow.
  cube.py detect PHOTO...                           what is in the photos and how reliable it is
  cube.py zoom PHOTO X Y [--size 400] -o OUT.png    a crop with a pixel grid, for reading points exactly
  cube.py plane PHOTO --on floor|+X|K1:+Z --pts "x,y x,y ..."       distances in one plane (1 photo)
  cube.py height PHOTO --base x,y --top x,y         vertical height above the floor (1 photo)
  cube.py solve PROJECT.json [-o OUT.json] [--dxf PLAN.dxf]         several photos: 3D points, dimensions, floor plan
  cube.py place MODEL --cameras OUT.json [--points "A=0,0,0 B=268,0,0" [--free] | --at=x,y,z --turn DEG] [--check OUT.png]
                                                    where a finished model stands in the photos of `solve`
  cube.py camera PHOTO...                           where the camera was above the floor (or table) under the cube
Coordinates are pixels of the photo after its EXIF rotation. Lengths are in mm."""
import argparse, json, math, os, sys
import numpy as np, cv2
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as Ro

EDGE, MARK = 100., 75.
CUBES = {'K1': {'+X': 7, '-X': 10, '+Y': 13, '-Y': 15, '+Z': 17, '-Z': 85},
         'K2': {'+X': 21, '-X': 22, '+Y': 23, '-Y': 24, '+Z': 30, '-Z': 87},
         'K3': {'+X': 34, '-X': 37, '+Y': 38, '-Y': 40, '+Z': 41, '-Z': 142},
         'K4': {'+X': 42, '-X': 43, '+Y': 45, '-Y': 48, '+Z': 49, '-Z': 184}}
# face: (normal, u = right, v = up) seen from outside; u x v = normal
FACES = {k: tuple(np.array(a, float) for a in v) for k, v in {
    '+X': ((1,0,0),(0,1,0),(0,0,1)), '-X': ((-1,0,0),(0,-1,0),(0,0,1)), '+Y': ((0,1,0),(-1,0,0),(0,0,1)),
    '-Y': ((0,-1,0),(1,0,0),(0,0,1)), '+Z': ((0,0,1),(1,0,0),(0,1,0)), '-Z': ((0,0,-1),(1,0,0),(0,-1,0))}.items()}
ID2 = {i: (c, f) for c, d in CUBES.items() for f, i in d.items()}
DICT = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_250)
SIZE = {}   # real sizes: {'K1': {'edge': 99.9, 'marker': 74.9}}
HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.exists(os.path.join(HERE, 'sizes.json')): SIZE = json.load(open(os.path.join(HERE, 'sizes.json')))
edge = lambda c: float(SIZE.get(c, {}).get('edge', EDGE))
mark = lambda c: float(SIZE.get(c, {}).get('marker', MARK))

def on_face(c, f, a, b):
    n, u, v = FACES[f]; return n*edge(c)/2 + u*a + v*b

def thin(c):
    """smallest height of the pattern, perpendicular to its edges (px)"""
    h = []
    for k in range(4):
        e = c[(k+1) % 4]-c[k]; e = e/np.linalg.norm(e); h += [abs(e[0]*(c[(k+j) % 4]-c[k])[1]-e[1]*(c[(k+j) % 4]-c[k])[0]) for j in (2, 3)]
    return float(min(h))

def edges(g, c, mod):
    """corners of the pattern as intersections of lines fitted to its white/black edges (without the shift cornerSubPix has on blurred corners)"""
    c = np.array(c, float); g = g.astype(np.float32)
    for it in range(4):
        ln = []; mid = c.mean(0)
        for k in range(4):
            p, q = c[k], c[(k+1) % 4]; e = (q-p)/np.linalg.norm(q-p); n = np.array([e[1], -e[0]]); n = n if n @ (p-mid) > 0 else -n
            hw = float(np.clip(.45*min((p-c[(k+2) % 4]) @ n, (p-c[(k+3) % 4]) @ n)/6, 1., 8)); s = np.linspace(-hw, hw, 33)   # samples perpendicular to the edge
            t = np.linspace(.06, .94, int(np.clip(np.linalg.norm(q-p), 12, 200))); X = p+t[:, None]*(q-p); Y = X[:, None]+s[:, None]*n
            I = cv2.remap(g, Y[..., 0].astype(np.float32), Y[..., 1].astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            lo, hi = I[:, :4].mean(1), I[:, -4:].mean(1); m = ((lo+hi)/2)[:, None]; up = (I[:, :-1] < m) & (I[:, 1:] >= m); ok = up.any(1) & (hi-lo > 15)
            if ok.sum() < 6: return None
            j = up.argmax(1); r = np.arange(len(I)); f = (m[:, 0]-I[r, j])/np.maximum(I[r, j+1]-I[r, j], 1e-6); d = s[j]+f*(s[1]-s[0])
            Z = (X+d[:, None]*n)[ok]
            vx, vy, x0, y0 = cv2.fitLine(Z.astype(np.float32), cv2.DIST_HUBER, 0, .001, .001).ravel(); ln.append((float(vy), -float(vx), float(vy*x0-vx*y0)))
        new = np.array([np.linalg.solve([ln[k-1][:2], ln[k][:2]], [ln[k-1][2], ln[k][2]]) for k in range(4)])
        if np.abs(new-c).max() > max(3, .5*mod): return None
        done = np.abs(new-c).max() < .005; c = new
        if done: break
    return c

def die(m): sys.exit('ERROR: ' + m)

def load(path):
    from PIL import Image, ImageOps
    try:
        import pillow_heif; pillow_heif.register_heif_opener()
    except ImportError: pass
    try: im = Image.open(path)
    except Exception as e: die(f'{path}: cannot be opened ({e}). HEIC: pip install pillow-heif, or convert to JPEG.')
    ex = im.getexif(); sub = ex.get_ifd(0x8769); f35 = sub.get(0xA405); model = str(ex.get(0x0110, ''))
    im = ImageOps.exif_transpose(im).convert('RGB'); a = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
    h, w = a.shape[:2]; f = float(f35)/43.2666*math.hypot(w, h) if f35 else None
    return a, f, (model, float(f35) if f35 else None, tuple(sorted((w, h))))

def detect(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    p = cv2.aruco.DetectorParameters(); p.minMarkerPerimeterRate = .008; p.adaptiveThreshWinSizeMax = 43
    p.adaptiveThreshWinSizeStep = 10; p.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_NONE
    det = cv2.aruco.ArucoDetector(DICT, p); found = {}
    for s in (1., .5, .25):
        if s < 1 and max(g.shape)*s < 700: break
        q = g if s == 1 else cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        c, ids, _ = det.detectMarkers(q)
        for cc, i in zip(c, [] if ids is None else ids.ravel()):
            if int(i) in ID2: found.setdefault(int(i), (cc[0]+.5)/s-.5)
    out = []
    for i, c in found.items():
        cube, face = ID2[i]; m = mark(cube)
        px = min(np.linalg.norm(c[k]-c[(k+1)%4]) for k in range(4)); mod = px/6
        Q = edges(g, c, mod)
        if Q is None: Q = cv2.cornerSubPix(g, np.float32(c).reshape(-1, 1, 2).copy(), (2, 2), (-1, -1), (3, 30, .01))[:, 0].astype(float)
        uv = [(-m/2, m/2), (m/2, m/2), (m/2, -m/2), (-m/2, -m/2)]; P = list(Q)
        out.append(dict(id=i, cube=cube, face=face, px=thin(c), w=min(1., thin(c)/20), obj=np.array([on_face(cube, face, a, b) for a, b in uv]), img=np.array(P, float)))
    return out

def Kmat(f, wh): return np.array([[f, 0, (wh[0]-1)/2], [0, f, (wh[1]-1)/2], [0, 0, 1.]])

def pose(ms, K):
    """pose of the cube relative to the camera: (rvec, tvec, rms px, ratio of the errors of the two solutions)"""
    O = np.concatenate([m['obj'] for m in ms]); P = np.concatenate([m['img'] for m in ms]); sols = []
    if len(ms) == 1:
        n, u, v = FACES[ms[0]['face']]; R = np.stack([u, v, n]); c = ms[0]
        L = (O @ R.T); z = L[0, 2]; L = L-[0, 0, z]
        _, rs, ts, _ = cv2.solvePnPGeneric(L, P, K, None, flags=cv2.SOLVEPNP_IPPE)
        for r, t in zip(rs, ts):
            A = cv2.Rodrigues(r)[0] @ R; sols.append((cv2.Rodrigues(A)[0], t - A @ (n*z).reshape(3, 1)))
    else:
        ok, r, t = cv2.solvePnP(O, P, K, None, flags=cv2.SOLVEPNP_SQPNP); sols = [(r, t)]
    res = []
    for r, t in sols:
        r, t = cv2.solvePnPRefineLM(O, P, K, None, r, t)
        e = cv2.projectPoints(O, r, t, K, None)[0][:, 0]-P; res.append((float(np.sqrt((e**2).sum(1).mean())), r.ravel(), t.ravel()))
    res.sort(key=lambda x: x[0]); amb = res[1][0]/max(res[0][0], .05) if len(res) > 1 else None
    return res[0][1], res[0][2], res[0][0], amb

def analyse(path, f_arg=None):
    img, f, grp = load(path); h, w = img.shape[:2]; ms = detect(img); by = {}
    for m in ms: by.setdefault(m['cube'], []).append(m)
    src = 'EXIF'
    if f_arg: f, src = f_arg, 'given'
    if not f:
        multi = [v for v in by.values() if len(v) > 1]; src = 'estimated from the cube'
        if multi:
            fs = np.geomspace(.4, 3, 60)*max(w, h); f = float(min(fs, key=lambda q: sum(pose(v, Kmat(q, (w, h)))[2] for v in multi)))
        else: f, src = .75*max(w, h), 'ROUGH GUESS'
    K = Kmat(f, (w, h)); cubes = {}
    for c, v in by.items():
        r, t, e, amb = pose(v, K); R = cv2.Rodrigues(r)[0]
        down = min(FACES, key=lambda k: -(R @ FACES[k][0])[1])    # the face that points down the most in the picture
        cubes[c] = dict(r=r, t=t, rms=e, amb=amb, faces=[m['face'] for m in v], px=max(m['px'] for m in v), down=down, ms=v)
    return dict(path=path, wh=(w, h), f=f, fsrc=src, K=K, cubes=cubes, group=grp, **(crisp(img, max(ms, key=lambda m: m['px'])['img']) if ms else {}))

def crisp(img, c):
    """how wide the step from white to black is at the edges of the pattern (px), and how high (of 255)"""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY); blur, step = [], []
    for k in range(4):
        p, q = c[k], c[(k+1) % 4]; e = (q-p)/np.linalg.norm(q-p); n = np.array([e[1], -e[0]]); n = n if n @ (p-c.mean(0)) > 0 else -n
        hw = .8*min((p-c[(k+2) % 4]) @ n, (p-c[(k+3) % 4]) @ n)/6; s = np.linspace(-hw, hw, 65); Y = (p+np.linspace(.1, .9, 40)[:, None]*(q-p))[:, None]+s[:, None]*n
        I = np.median(cv2.remap(g, Y[..., 0].astype(np.float32), Y[..., 1].astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), 0); lo, hi = I[:8].mean(), I[-8:].mean()
        step.append(max(0., float(hi-lo)))
        if hi-lo > 8: u = (I-lo)/(hi-lo); blur.append(float(((u > .1) & (u < .9)).sum()*(s[1]-s[0])))
    return dict(blur=float(np.median(blur)) if blur else 99., contrast=float(np.median(step)))

def warn(c, s=None):
    w = []
    if s and s['fsrc'] in ('estimated from the cube', 'ROUGH GUESS'): w.append('the photo has no focal length in EXIF, f is only an estimate: use the original')
    if len(c['faces']) == 1: w.append('only 1 face, the tilt is uncertain' + (' (TWO POSSIBLE SOLUTIONS)' if c['amb'] and c['amb'] < 2 else ''))
    if c['px'] < 30: w.append('pattern under 30 px (or seen at a steep angle), low accuracy')
    if c['rms'] > 1.5: w.append('large projection error: blur, wrong f or lens distortion')
    return w

USABLE = 4      # of 10; a photo below that spoils a result more than it helps
def grade(value, *steps):
    """1 to 10 between the given (value, grade), in the order of the grades from the best"""
    x, y = zip(*sorted(steps)); return int(np.clip(round(float(np.interp(value, x, y))), 1, 10))

def quality(s):
    """How far results from the photo can be trusted, 1 to 10. The worst of the grades decides. They come from real photos
    that were blurred, reduced and darkened, and from how far the dimensions then were from those of the original."""
    if not s['cubes']: return dict(score=1, use=False, checks=dict(cube=dict(score=1, value=0)))
    c = pick(s, ''); v = s['cubes'][c]; n = len(v['faces']); off = metre_off(s, c); detail = 100*s['blur']/max(s['wh'])
    checks = dict(faces=(n, 10 if n > 2 else 9 if n == 2 else 5 if v['amb'] >= 2 else 3), size=(round(v['px']), grade(v['px'], (40, 10), (30, 8), (15, 5), (8, 3))),
        sharp=(round(detail, 2), grade(detail, (.12, 10), (.25, 7), (.45, 4), (.8, 2))), light=(round(s['contrast']), grade(s['contrast'], (40, 10), (25, 7), (13, 4), (8, 2))),
        focal=(s['fsrc'], {'EXIF': 10, 'given': 10, 'ROUGH GUESS': 4}.get(s['fsrc'], 6)), fit=(round(v['rms'], 2), grade(v['rms']/max(v['px'], 30), (.015, 10), (.03, 5), (.05, 3), (.1, 1))),
        exact=(round(off, 1), grade(off, (1, 10), (1.6, 9), (3, 7), (6, 5), (10, 4), (15, 3), (25, 1))))
    score = min(g for _, g in checks.values()); return dict(score=score, use=score >= USABLE, checks={k: dict(score=g, value=x) for k, (x, g) in checks.items()})

def metre_off(s, c):
    """% by which a metre beside the cube, in the plane of its side that is seen best, may be off when it is measured in this photo alone"""
    v = s['cubes'][c]; R, t = cv2.Rodrigues(v['r'])[0], v['t']; f = max(v['ms'], key=lambda m: m['px'])['face']; n, a, b = FACES[f]; O = n*edge(c)/2; worst = 0.
    noise = max(.3, .07*s['blur']); cams = list(shaken(s, c, np.random.default_rng(0), 25, noise))
    for w in (a, -a, b, -b):
        q = np.array([O, O+1000*w]) @ R.T+t
        if (q[:, 2] < .2*np.linalg.norm(t)).any(): continue
        P = q[:, :2]/q[:, 2:]*s['f']+(np.array(s['wh'])-1)/2
        if (P < 0).any() or (P >= s['wh']).any(): continue
        L = []
        for fo, Q, u in cams:
            X = P-(np.array(s['wh'])-1)/2; D = np.c_[X/fo, np.ones(2)] @ Q; C = -Q.T @ u; k = (edge(c)/2-n @ C)/(D @ n); L.append(np.linalg.norm(np.diff(C+D*k[:, None], axis=0)) if (k > 0).all() else 0.)
        worst = max(worst, float(np.sqrt(np.mean((np.array(L)/10-100)**2))))
    return min(worst, 99.) if worst else 5.*max(1, 60/v['px'])/len(v['faces'])       # no metre of it is in the photo

def cmd_detect(a):
    out = []
    for p in a.photos:
        s = analyse(p, a.f)
        out.append(dict(photo=p, quality=quality(s), resolution=s['wh'], f_px=round(s['f'], 1), f_source=s['fsrc'], cubes={c: dict(faces=v['faces'], pattern_px=round(v['px'], 1),
            distance_mm=round(float(np.linalg.norm(v['t']))), eye=(-cv2.Rodrigues(v['r'])[0].T @ np.ravel(v['t'])).round().tolist(), error_px=round(v['rms'], 2), down=v['down'], warnings=warn(v, s)) for c, v in s['cubes'].items()}))
    print(json.dumps(out, ensure_ascii=False, indent=1))

def pts(s): return np.array([[float(q) for q in p.split(',')] for p in s.split()])

def pick(s, name):
    if not s['cubes']: die('there is no cube in the photo; use the original photo, not a reduced copy')
    if name and name not in s['cubes']: die(f"cube {name} is not in the photo, these are: {', '.join(s['cubes'])}")
    return name or max(s['cubes'], key=lambda c: (len(s['cubes'][c]['faces']) > 1, s['cubes'][c]['px']))

def ray_plane(P, f, wh, R, t, n, d):
    """intersection of a ray with the plane n.X = d in the frame of the cube"""
    C = -R.T @ t; D = np.c_[(P-[(wh[0]-1)/2, (wh[1]-1)/2])/f, np.ones(len(P))] @ R; k = (d-n @ C)/(D @ n)
    if (k <= 0).any(): die('the point is not in the given plane (its ray misses it), check the plane and the pixels')
    return C + D*k[:, None]

def shaken(s, c, rng, N, noise=.3):
    """N possible cameras (f, R, t): corner noise 0.3 px or as given, focal length 2 % (10 % without EXIF)"""
    for _ in range(N):
        f = s['f']*(1+rng.normal(0, dict(EXIF=.02, given=.005).get(s['fsrc'], .1))); ms = [dict(m, img=m['img']+rng.normal(0, noise, m['img'].shape)) for m in s['cubes'][c]['ms']]
        r, t, _, _ = pose(ms, Kmat(f, s['wh'])); yield f, cv2.Rodrigues(r)[0], t

def mc(s, c, fn, click, N=80):
    """uncertainty, 1 sigma: that of the camera and the reading of the points"""
    rng = np.random.default_rng(0); out = []
    for f, R, t in shaken(s, c, rng, N):
        try: out.append(fn(f, R, t, lambda P: P+rng.normal(0, click, P.shape)))
        except SystemExit: pass
    return np.std(out, 0)

def cmd_plane(a):
    s = analyse(a.photo, a.f); P = pts(a.pts); on = a.on; name = a.cube
    if len(P) < 2: die('give at least two points')
    if ':' in on: name, on = on.split(':')
    c = pick(s, name); v = s['cubes'][c]; f = a.down or v['down'] if on == 'floor' else on
    if f not in FACES: die('--on must be floor or a face such as +X')
    n = FACES[f][0]; d = edge(c)/2 + a.offset
    def fn(fo, R, t, j):
        X = ray_plane(j(P), fo, s['wh'], R, t, n, d); return [np.linalg.norm(X[i]-X[i+1]) for i in range(len(X)-1)]
    val = fn(s['f'], cv2.Rodrigues(v['r'])[0], v['t'], lambda P: P); sd = mc(s, c, fn, a.click)
    print(json.dumps(dict(cube=c, plane=f, offset_mm=a.offset, warnings=warn(v, s), segments=[{'from': i+1, 'to': i+2, 'mm': round(float(x), 1), 'sigma_mm': round(float(e), 1)} for i, (x, e) in enumerate(zip(val, sd))]), ensure_ascii=False, indent=1))

def cmd_height(a):
    s = analyse(a.photo, a.f); c = pick(s, a.cube); v = s['cubes'][c]; f = a.down or v['down']; n = FACES[f][0]; B, T = pts(a.base), pts(a.top)
    def fn(fo, R, t, j):
        X = ray_plane(j(B), fo, s['wh'], R, t, n, edge(c)/2)[0]; C = -R.T @ t
        D = R.T @ np.r_[(j(T)[0]-[(s['wh'][0]-1)/2, (s['wh'][1]-1)/2])/fo, 1.]; up = -n
        A = np.c_[up, -D]; q = np.linalg.lstsq(A, C-X, rcond=None)[0]; return [q[0]]
    val = fn(s['f'], cv2.Rodrigues(v['r'])[0], v['t'], lambda P: P)[0]
    print(json.dumps(dict(cube=c, down=f, height_mm=round(float(val), 1), sigma_mm=round(float(mc(s, c, fn, a.click)[0]), 1), warnings=warn(v, s)), ensure_ascii=False, indent=1))

def camera(f, R, t, wh, k1=0.):
    """x = R.X + t in the camera (x right, y down, z ahead); pixel = f.m.(1 + k1.|m|^2) + the middle of the photo, m = x/z, y/z"""
    return dict(size=list(wh), f=round(float(f), 3), k1=round(float(k1), 6), R=[[round(float(q), 9) for q in r] for r in R], t=[round(float(q), 4) for q in t])

def standing(c, down, R, t):
    """how cube c stands on its face `down`: the middle of its bottom, and its turn in degrees, always by the same edge of that face"""
    x = R @ FACES[down][1]; return dict(base=[round(float(z), 2) for z in t-[0, 0, edge(c)/2]], turn=round(float(np.degrees(np.arctan2(x[1], x[0]))), 2), edge=edge(c), down=down)

def doubtful(v): return len(v['faces']) == 1 or v['px'] < 30

def cmd_camera(a):
    out = []
    for p in a.photos:
        s = analyse(p, a.f)
        if not s['cubes']: out.append(dict(photo=p, camera=None)); continue
        c = pick(s, a.cube); v = s['cubes'][c]; A = align(v['down']); up = np.array([0, 0, edge(c)/2]); rng = np.random.default_rng(1)
        def above(f, R, t): R = R @ A.T; return f, R, t-R @ up
        def stands(q, R, t, r, tq): return standing(q, s['cubes'][q]['down'], R.T @ cv2.Rodrigues(r)[0], R.T @ (tq-t))
        w = above(s['f'], cv2.Rodrigues(v['r'])[0], v['t']); shaken_ = [above(*q) for q in shaken(s, c, np.random.default_rng(0), 40)]; cubes = {}
        for q in sorted(s['cubes'], key=lambda q: (q != c, -s['cubes'][q]['px'])):
            u = s['cubes'][q]; levels = []
            for f, R, t in shaken_:
                r, tq, _, _ = pose([dict(m, img=m['img']+rng.normal(0, .3, m['img'].shape)) for m in u['ms']], Kmat(f, s['wh'])); levels.append(0. if q == c else stands(q, R, t, r, tq)['base'][2])
            cubes[q] = dict(stands(q, *w[1:], u['r'], u['t']), doubtful=doubtful(u), levels=levels)
        out.append(dict(photo=p, cube=c, camera=camera(*w, s['wh']), shaken=[camera(*q, s['wh']) for q in shaken_], doubtful=doubtful(v), cubes=cubes, warnings=warn(v, s)))
    print(json.dumps(out, ensure_ascii=False))

def cmd_zoom(a):
    img, _, _ = load(a.photo); h, w = img.shape[:2]; n = a.size; x0 = int(np.clip(a.x-n/2, 0, max(0, w-n))); y0 = int(np.clip(a.y-n/2, 0, max(0, h-n)))
    c = img[y0:y0+n, x0:x0+n]; k = 1200/max(c.shape[:2]); o = cv2.resize(c, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC); st = next(q for q in (10, 20, 25, 50, 100, 200, 500, 1000) if n/q <= 12)
    for ax, o0, m in ((0, x0, c.shape[1]), (1, y0, c.shape[0])):
        for q in range(-(-o0//st)*st, o0+m, st):
            z = int((q-o0+.5)*k); A, B = ((z, 0), (z, o.shape[0])) if ax == 0 else ((0, z), (o.shape[1], z))
            l = o.copy(); cv2.line(l, A, B, (0, 255, 255), 1); o = cv2.addWeighted(l, .45, o, .55, 0)
            at = (z+3, 16) if ax == 0 else (3, z-4)
            cv2.putText(o, str(q), at, 0, .5, (0, 0, 0), 3); cv2.putText(o, str(q), at, 0, .5, (0, 255, 255), 1)
    cv2.imwrite(a.o, o); print(f'{a.o}: x {x0}-{x0+c.shape[1]}, y {y0}-{y0+c.shape[0]}, lines every {st} px')

# ---------- several photos ----------
def obs_xy(o):
    """[x, y] or two lines [[x1,y1,x2,y2],[x1,y1,x2,y2]] -> their intersection"""
    if np.ndim(o) == 1: return np.array(o, float)
    (a, b, c, d), (e, f, g, h) = o; p = np.cross(np.cross([a, b, 1.], [c, d, 1.]), np.cross([e, f, 1.], [g, h, 1.]))
    if abs(p[2]) < 1e-9: die('the lines to intersect are parallel')
    return p[:2]/p[2]

def T(R, t): A = np.eye(4); A[:3, :3] = R; A[:3, 3] = t; return A

def align(down):
    """rotation of the cube that points its face `down` to -Z of the world"""
    n = -FACES[down][0]; x = FACES[down][1]; return np.stack([x, np.cross(n, x), n])

def chain(S, ref, down):
    """poses of the cubes (W) and of the cameras (Cm) through the cubes the photos share, the best link first; `ref` stands on Z = 0 with its face `down`"""
    W = {ref: T(align(down), [0, 0, edge(ref)/2])}; Cm = {}
    q = lambda s, c: (len(s['cubes'][c]['faces']) > 1, s['cubes'][c]['px'])
    while True:
        cand = [(q(s, c), 'f', p, c) for p, s in S.items() if p not in Cm for c in s['cubes'] if c in W] + \
               [(q(S[p], c), 'c', p, c) for p in Cm for c in S[p]['cubes'] if c not in W]
        if not cand: return W, Cm
        _, k, p, c = max(cand, key=lambda x: x[0]); v = S[p]['cubes'][c]; A = T(cv2.Rodrigues(v['r'])[0], v['t'])
        if k == 'f': Cm[p] = A @ np.linalg.inv(W[c])
        else: W[c] = np.linalg.inv(Cm[p]) @ A

def cmd_solve(a):
    pj = json.load(open(a.project)); base = os.path.dirname(os.path.abspath(a.project)); free = set(pj.get('cubes_off_floor', [])); downs = pj.get('down', {})
    S = {}
    for p in pj['photos']: S[p] = analyse(os.path.join(base, p), pj.get('f_px'))
    notes = [f'{p}: no cube, photo left out' for p, s in S.items() if not s['cubes']]; S = {p: s for p, s in S.items() if s['cubes']}
    if not S: die('no photo shows a cube')
    names = sorted({c for s in S.values() for c in s['cubes']})
    for c in names:
        vote = [s['cubes'][c]['down'] for s in S.values() if c in s['cubes']]; downs.setdefault(c, max(set(vote), key=vote.count))
        if len(set(vote)) > 1: notes.append(f'{c}: the photos disagree on which face is down {sorted(set(vote))}, using {downs[c]}')
    floor = [c for c in names if c not in free]
    if not floor: die('at least one cube must stand on the floor')
    ref = max(floor, key=lambda c: sum(c in s['cubes'] for s in S.values()))
    W, Cm = chain(S, ref, downs[ref])
    lost = [p for p in S if p not in Cm]
    if lost: notes.append(f'UNCONNECTED PHOTOS left out (they share no cube with the others): {lost}')
    P = list(Cm); names = [c for c in names if c in W]; groups = sorted({S[p]['group'] for p in P}, key=str); gi = {g: i for i, g in enumerate(groups)}
    f0 = [np.median([S[p]['f'] for p in P if S[p]['group'] == g]) for g in groups]
    fsig = [.03 if any(S[p]['fsrc'] != 'ROUGH GUESS' for p in P if S[p]['group'] == g) else .3 for g in groups]
    # --- points: free | on:floor | above:A | wall:[A,B]
    pd = pj.get('points', {}); ob = [(p, n, obs_xy(o)) for n, d in pd.items() for p, o in d['obs'].items() if p in Cm]
    for n, d in pd.items():
        for p in d['obs']:
            if p not in pj['photos']: die(f'point {n}: photo {p} is not in the list of photos')
    kind = lambda n: 'floor' if pd[n].get('on') == 'floor' else 'above' if 'above' in pd[n] else 'wall' if 'wall' in pd[n] else 'free'
    dim = dict(floor=2, above=1, wall=2, free=3); X = {}
    def line(p, xy):
        s = S[p]; A = np.linalg.inv(Cm[p]); d = A[:3, :3] @ np.r_[(xy-[(s['wh'][0]-1)/2, (s['wh'][1]-1)/2])/s['f'], 1.]; return A[:3, 3], d/np.linalg.norm(d)
    par = {}
    def init(n):
        if n in par: return
        k = kind(n); L = [line(p, xy) for p, m, xy in ob if m == n]
        if not L: return
        for m in ([pd[n]['above']] if k == 'above' else pd[n]['wall'] if k == 'wall' else []):
            if m not in pd: die(f'point {n} refers to an unknown point {m}')
            init(m)
            if m not in par: return
        if k == 'floor':
            r = [C-D*C[2]/D[2] for C, D in L if D[2] < -1e-3]
            if r: par[n] = np.median(r, 0)[:2]
        elif k == 'above':
            b = where(pd[n]['above'], par); par[n] = np.array([np.median([(lambda q: q[0])(np.linalg.lstsq(np.c_[[0, 0, 1.], -D], C-[b[0], b[1], 0], rcond=None)[0]) for C, D in L])])
        elif k == 'wall':
            A, B = (where(m, par) for m in pd[n]['wall']); e = B[:2]-A[:2]; nn = np.array([-e[1], e[0], 0]); l = np.linalg.norm(e); r = []
            for C, D in L: Y = C+D*((np.r_[A[:2], 0]-C) @ nn)/(D @ nn); r.append([(Y[:2]-A[:2]) @ e/l, Y[2]])
            par[n] = np.median(r, 0)
        elif len(L) >= 2:
            M = sum(np.eye(3)-np.outer(D, D) for C, D in L); par[n] = np.linalg.lstsq(M, sum((np.eye(3)-np.outer(D, D)) @ C for C, D in L), rcond=None)[0]
    def where(n, q):
        k = kind(n)
        if k == 'floor': return np.r_[q[n], 0.]
        if k == 'above': return np.r_[where(pd[n]['above'], q)[:2], q[n][0]]
        if k == 'wall':
            A, B = (where(m, q) for m in pd[n]['wall']); e = B[:2]-A[:2]; return np.r_[A[:2]+e/np.linalg.norm(e)*q[n][0], q[n][1]]
        return np.asarray(q[n])
    for n in pd:
        init(n)
        if n not in par: notes.append(f'point {n}: too few observations (a free point needs 2 connected photos), left out')
    ob = [o for o in ob if o[1] in par]; click = float(pj.get('reading_accuracy_px', 4))
    # --- parameter vector (lengths in m)
    cf = [c for c in names if c != ref]; x0 = [np.array(f0)*0, np.zeros(len(groups))]
    for p in P: x0.append(np.r_[Ro.from_matrix(Cm[p][:3, :3]).as_rotvec(), Cm[p][:3, 3]/1000])
    for c in cf:
        if c in free: x0.append(np.r_[Ro.from_matrix(W[c][:3, :3]).as_rotvec(), W[c][:3, 3]/1000])
        else: R = W[c][:3, :3] @ align(downs[c]).T; x0.append(np.r_[math.atan2(R[1, 0]-R[0, 1], R[0, 0]+R[1, 1]), W[c][:2, 3]/1000])
    for n in par: x0.append(np.asarray(par[n])/1000)
    ln = [len(q) for q in x0]; off = np.r_[0, np.cumsum(ln)]; x0 = np.concatenate(x0); G = len(groups); al = {c: align(downs[c]) for c in names}
    def unpack(x):
        s = [x[off[i]:off[i+1]] for i in range(len(ln))]; cam = {p: (Ro.from_rotvec(s[2+i][:3]).as_matrix(), s[2+i][3:]*1000) for i, p in enumerate(P)}; w = {ref: (W[ref][:3, :3], W[ref][:3, 3])}
        for i, c in enumerate(cf):
            q = s[2+len(P)+i]
            w[c] = (Ro.from_rotvec(q[:3]).as_matrix(), q[3:]*1000) if c in free else (Ro.from_euler('z', q[0]).as_matrix() @ al[c], np.r_[q[1:]*1000, edge(c)/2])
        return np.array(f0)*np.exp(s[0]), s[1], cam, w, {n: s[2+len(P)+len(cf)+i]*1000 for i, n in enumerate(par)}
    def proj(f, k1, cam, p, Y):
        R, t = cam[p]; q = Y @ R.T+t; z = np.where(q[:, 2] > 1, q[:, 2], 1); m = q[:, :2]/z[:, None]; g = gi[S[p]['group']]
        return m*(1+k1[g]*(m**2).sum(1))[:, None]*f[g]+[(S[p]['wh'][0]-1)/2, (S[p]['wh'][1]-1)/2]
    def resid(x):
        f, k1, cam, w, pp = unpack(x); r = []
        for p in P:
            for c, v in S[p]['cubes'].items():
                R, t = w[c]
                for m in v['ms']: r.append(((proj(f, k1, cam, p, m['obj'] @ R.T+t)-m['img'])*m['w']/.4).ravel())
        for p, n, xy in ob: r.append((proj(f, k1, cam, p, where(n, pp)[None])[0]-xy)/click)
        return np.concatenate(r+[x[:G]/fsig, x[G:2*G]/.05])
    s = least_squares(resid, x0, x_scale='jac', loss='soft_l1', f_scale=3, max_nfev=200)
    f, k1, cam, w, pp = unpack(s.x); X = {n: where(n, pp) for n in par}; nc = sum(m['img'].size for p in P for v in S[p]['cubes'].values() for m in v['ms'])
    raw = resid(s.x); cub = float(np.sqrt((raw[:nc]**2).mean())*.4*2**.5); scale = max(1., np.sqrt((raw[:nc]**2).mean()))
    cov = np.linalg.pinv(s.jac.T @ s.jac)*scale**2
    def sig(fn):
        x = s.x; g = np.zeros(len(x)); b = fn(x)
        for i in np.nonzero(np.arange(len(x)) >= off[2+len(P)+len(cf)])[0]: y = x.copy(); y[i] += 1e-5; g[i] = (fn(y)-b)/1e-5
        return float(math.sqrt(max(0, g @ cov @ g)))
    at = lambda x, n: where(n, unpack(x)[4]); r1 = lambda v: round(float(v), 1)
    if not s.success: notes.append('the calculation did not converge, do not use the result')
    if cub > 1.5: notes.append(f'the cube error of {cub:.1f} px is large: blurred photos, a moved cube or lens distortion')
    for k, (p, n, xy) in enumerate(ob):
        e = np.linalg.norm(raw[nc+2*k:nc+2*k+2])*click
        if e > 4*click: notes.append(f'point {n} in {p} is off by {e:.0f} px, check its reading or its constraint')
    D = []
    for n1, n2 in pj.get('dimensions', []):
        if n1 in X and n2 in X: D.append({'from': n1, 'to': n2, 'mm': r1(np.linalg.norm(X[n1]-X[n2])), 'sigma_mm': r1(sig(lambda x: np.linalg.norm(at(x, n1)-at(x, n2))))})
        else: notes.append(f'dimension {n1}-{n2}: a point has no position')
    out = dict(frame=f'floor Z=0, origin under the centre of {ref}, Z up, mm', cube_error_px=round(cub, 2), f_px=[r1(q) for q in f], k1=[round(float(q), 4) for q in k1], photos=P,
               cubes={c: dict(center=[r1(q) for q in w[c][1]], down=downs[c]) for c in names}, points={n: [r1(q) for q in v] for n, v in X.items()}, dimensions=D, notes=notes)
    room = pj.get('room')
    if room and all(n in X for n in room['outline']):
        O = np.array([X[n][:2] for n in room['outline']]); N = np.roll(O, -1, 0); nm = room['outline']
        out['room'] = dict(area_m2=round(abs(float((O[:, 0]*N[:, 1]-O[:, 1]*N[:, 0]).sum()))/2e6, 2), walls=[{'from': nm[i], 'to': nm[(i+1) % len(nm)], 'mm': r1(np.linalg.norm(N[i]-O[i])),
            'sigma_mm': r1(sig(lambda x, i=i: np.linalg.norm(at(x, nm[i])[:2]-at(x, nm[(i+1) % len(nm)])[:2])))} for i in range(len(nm))])
        if a.dxf: dxf(a.dxf, O, room.get('openings', []), X); out['dxf'] = a.dxf
    elif a.dxf: notes.append('no DXF was made: room.outline or the position of one of its corners is missing')
    txt = json.dumps(out, ensure_ascii=False, indent=1); print(txt)
    if a.o:     # with the cameras, for `place`
        out['cameras'] = {os.path.abspath(os.path.join(base, p)): camera(f[gi[S[p]['group']]], *cam[p], S[p]['wh'], k1[gi[S[p]['group']]]) for p in P}
        open(a.o, 'w').write(json.dumps(out, ensure_ascii=False, indent=1))

# ---------- a model in the photos ----------
def fit(M, X, free):
    """rotation and shift that bring the points M of the model onto X; only turned about the vertical unless free"""
    m, x = M.mean(0), X.mean(0); H = (M-m).T @ (X-x)
    if free:
        if np.linalg.matrix_rank(M-m, 1e-3*np.abs(M-m).max()) < 2: die('--free needs at least 3 points that are not in one line')
        U, _, V = np.linalg.svd(H); R = V.T @ np.diag([1, 1, np.sign(np.linalg.det(V.T @ U.T))]) @ U.T
    else:
        if np.abs((M-m)[:, :2]).max() < 1: die('the points must not be just above each other')
        a = math.atan2(H[0, 1]-H[1, 0], H[0, 0]+H[1, 1]); R = Ro.from_euler('z', a).as_matrix()
    return R, x-R @ m

def cmd_place(a):
    import hashlib
    sol = json.load(open(a.cameras))
    if not sol.get('cameras'): die(f'{a.cameras} has no cameras: run `solve` again with -o')
    out = {}
    if a.points:
        pairs = dict(q.split('=') for q in a.points.split()); lost = [n for n in pairs if n not in sol['points']]
        if lost: die(f"these points are not in {a.cameras}: {', '.join(lost)}")
        if len(pairs) < 2: die('give at least 2 points, better 4 or more')
        M, X = (np.array(q, float) for q in ([p.split(',') for p in pairs.values()], [sol['points'][n] for n in pairs])); R, t = fit(M, X, a.free)
        far = np.linalg.norm(X-X.mean(0), axis=1).max()
        out['off_mm'] = {n: round(float(d), 1) for n, d in zip(pairs, np.linalg.norm(M @ R.T+t-X, axis=1))}
        if max(out['off_mm'].values()) > max(5, .05*far): out['warnings'] = ['the points do not fit the model: swapped corners, another size, or a model lying on its side (--free)']
    else: R, t = Ro.from_euler('z', a.turn, degrees=True).as_matrix(), np.array([float(q) for q in a.at.split(',')])
    o = a.o or os.path.join('work', os.path.basename(a.model)+'.placed.json'); os.makedirs(os.path.dirname(o) or '.', exist_ok=True)
    placed = dict(model=hashlib.sha256(open(a.model, 'rb').read()).hexdigest(), R=[[round(float(q), 9) for q in r] for r in R], t=[round(float(q), 3) for q in t],
                  photos={os.path.relpath(p): c for p, c in sol['cameras'].items()})
    open(o, 'w').write(json.dumps(placed, indent=1))
    print(json.dumps(dict(out, saved=o, at=placed['t'], photos=list(placed['photos'])), ensure_ascii=False, indent=1))
    if a.check: check(a.model, placed, a.check)

def check(model, placed, path):
    """the model drawn half transparent over each photo"""
    import trimesh
    m = trimesh.load(model, force='mesh'); R, t = np.array(placed['R']), np.array(placed['t']); X = m.triangles @ R.T+t; N = m.face_normals @ R.T; tiles = []
    for p, c in placed['photos'].items():
        img, _, _ = load(p); h, w = img.shape[:2]; Rc = np.array(c['R']); q = X @ Rc.T+c['t']; n = N @ Rc.T
        ok = (q[..., 2] > 1).all(1) & ((n*q[:, 0]).sum(1) < 0); q, n = q[ok], n[ok]
        if not len(q): continue
        k = q[..., :2]/q[..., 2:]; k = k*(1+c['k1']*(k**2).sum(-1, keepdims=True))*c['f']+[(w-1)/2, (h-1)/2]
        lo, hi = np.percentile(k.reshape(-1, 2), 1, 0), np.percentile(k.reshape(-1, 2), 99, 0)
        if (hi < 0).any() or (lo > [w, h]).any(): continue
        b = max(60, .35*(hi-lo).max()); x0, y0 = np.clip(lo-b, 0, [w-2, h-2]).astype(int); x1, y1 = np.clip(hi+b, [x0+1, y0+1], [w, h]).astype(int)
        lay = img.copy()
        for i in np.argsort(-q[..., 2].mean(1)): cv2.fillConvexPoly(lay, np.clip(k[i]*8, -1e6, 1e6).astype(np.int32), tuple(float(g) for g in np.array([60, 150, 255])*(.55-.45*n[i, 2])), cv2.LINE_8, 3)
        g = cv2.addWeighted(lay, .5, img, .5, 0)[y0:y1, x0:x1]; s = min(900/g.shape[1], 700/g.shape[0]); g = cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        T_ = np.zeros((740, 900, 3), np.uint8); T_[:g.shape[0], :g.shape[1]] = g; cv2.putText(T_, os.path.basename(p), (8, 730), 0, .7, (255, 255, 255), 1); tiles.append(T_)
    if not tiles: die('the model is not in view of any photo: check the points or --at and --turn')
    if len(tiles) % 2: tiles.append(np.zeros_like(tiles[0]))
    cv2.imwrite(path, np.vstack([np.hstack(tiles[i:i+2]) for i in range(0, len(tiles), 2)])); print(f'{path}: look at it, the model must cover the real object')

def dxf(path, O, openings, X):
    e0 = O[1]-O[0]; th = -math.atan2(e0[1], e0[0]); R = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]]); tr = lambda p: R @ (np.asarray(p)[:2]-O[0])
    L = ['0', 'SECTION', '2', 'HEADER', '9', '$ACADVER', '1', 'AC1009', '9', '$INSUNITS', '70', '4', '0', 'ENDSEC', '0', 'SECTION', '2', 'TABLES', '0', 'TABLE', '2', 'LAYER', '70', '4']
    for n, c in (('WALLS', 7), ('WINDOWS', 5), ('DOORS', 3), ('DIMENSIONS', 4)): L += ['0', 'LAYER', '2', n, '70', '0', '62', str(c), '6', 'CONTINUOUS']
    L += ['0', 'ENDTAB', '0', 'ENDSEC', '0', 'SECTION', '2', 'ENTITIES']
    def seg(a, b, l): L.extend(['0', 'LINE', '8', l, '10', f'{a[0]:.1f}', '20', f'{a[1]:.1f}', '30', '0', '11', f'{b[0]:.1f}', '21', f'{b[1]:.1f}', '31', '0'])
    def label(a, b, l, side=60):
        m = (a+b)/2; d = b-a; g = math.degrees(math.atan2(d[1], d[0])); g = g-180 if g > 90 else g+180 if g <= -90 else g; k = m+np.array([-math.sin(math.radians(g)), math.cos(math.radians(g))])*side
        L.extend(['0', 'TEXT', '8', l, '10', f'{k[0]:.1f}', '20', f'{k[1]:.1f}', '30', '0', '40', '90', '1', f'{np.linalg.norm(d):.0f}', '50', f'{g:.2f}'])
    Q = [tr(o) for o in O]
    for a, b in zip(Q, Q[1:]+Q[:1]): seg(a, b, 'WALLS'); label(a, b, 'DIMENSIONS')
    for o in openings:
        if all(n in X for n in o['points']): a, b = (tr(X[n]) for n in o['points'][:2]); l = 'WINDOWS' if o.get('type') == 'window' else 'DOORS'; seg(a, b, l); label(a, b, l, -150)
    open(path, 'w').write('\n'.join(L+['0', 'ENDSEC', '0', 'EOF'])+'\n')

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); sp = ap.add_subparsers(dest='c', required=True)
    p = sp.add_parser('detect'); p.add_argument('photos', nargs='+'); p.add_argument('--f', type=float)
    p = sp.add_parser('zoom'); p.add_argument('photo'); p.add_argument('x', type=float); p.add_argument('y', type=float); p.add_argument('--size', type=int, default=400); p.add_argument('-o', default='zoom.png')
    p = sp.add_parser('plane'); p.add_argument('photo'); p.add_argument('--on', default='floor'); p.add_argument('--pts', required=True); p.add_argument('--offset', type=float, default=0)
    q = sp.add_parser('height'); q.add_argument('photo'); q.add_argument('--base', required=True); q.add_argument('--top', required=True)
    for r in (p, q): r.add_argument("--cube"); r.add_argument('--down'); r.add_argument('--click', type=float, default=2); r.add_argument('--f', type=float)
    p = sp.add_parser('solve'); p.add_argument('project'); p.add_argument('-o'); p.add_argument('--dxf')
    p = sp.add_parser('camera'); p.add_argument('photos', nargs='+'); p.add_argument('--cube'); p.add_argument('--f', type=float)
    p = sp.add_parser('place'); p.add_argument('model'); p.add_argument('--cameras', required=True); p.add_argument('--points'); p.add_argument('--free', action='store_true')
    p.add_argument('--at', default='0,0,0'); p.add_argument('--turn', type=float, default=0); p.add_argument('--check'); p.add_argument('-o')
    a = ap.parse_args(); globals()['cmd_'+a.c](a)
