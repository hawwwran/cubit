#!/usr/bin/env python3
"""Measures between places that the photos of a scene show.
  scene.py PHOTO... [--keep FILE]
Works out where the photos were taken from (FILE keeps it for the next time, for a few sets of photos) and prints lines {"step", "share": of the work
that is done} meanwhile, then a line about the photos.
Photos go by their order in the command, places by pixels after the EXIF rotation, sizes in mm and degrees:
  {"photos": the ones it can use, "sizes": theirs, "moved": the ones where the cubes stood elsewhere, which can be given to another run, "doubtful": see cube.py,
   "cubes": {photo: {cube: {"sides": {side: its corners}, "front": the sides seen}}, the nearest cube first}, "surface": [cube, side] that the lowest cube stands on,
   "cameras": {photo: see cube.py, with "middle": how far its axis is from the middle of the photo}, "stands": {cube: as cube.py camera says it},
   "together": groups of photos that share more than the cube; one of another place shares only that}
Then every line of the input is answered with a line:
  {"find": [photo, x, y], "on": [cube, side] or null}
      -> {"sure": bool, "seen": [{"photo", "line": where it must be there, "spot": where it was found or null}],
          "apart": whether it clearly is not in the plane of that side}
  {"measure": "distance", "height" or "angle", "ends": [{"seen": [[photo, x, y, sigma], ...], "on": [cube, side] or null}, ...]}
      A place is known from two photos, or from one and the plane it lies in. The second end of a height is only
      what is seen right above the first one; the middle one of an angle is its corner. Ends may be missing yet.
      -> {"spots": by end, for each photo, "off": px by end, "guide": by photo, where the top of a height can be, "value", "give": 2 sigma}
  {"grid": [photo, cube, side]} -> {"lines": squares of 100 mm in the plane of that side}
The cube gives the first guess and the scale. What the photos share besides the cube then sets the
cameras more exactly: a cube is small, so the cameras it gives are a few degrees off far away from it."""
import argparse, hashlib, itertools, json, os, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np, cv2
import cube as C

VERSION = 4
SWAY = 40.              # pixels the middle of a photo moves about: the phone shifts its lens to steady the picture
SPREAD = 1.5            # the cameras are off by more than their fit says: sizes known beforehand asked for this much
READABLE = 12.          # px, the side of a pattern: below two for each of its squares anything can look like one
CLEAR = 30.              # px, from here on a cube is easy to read
SETS = 16               # of photos kept in one file, more than there are likely to be arrangements of the cubes: each of them takes one
SAMPLES = 24            # sets of cameras that would fit the photos about as well
NEAR, FAR = 150., 12000.  # mm from the camera, where a place is looked for
skew = lambda v: np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0.]])
turn = lambda w: cv2.Rodrigues(np.asarray(w, float))[0]


class Cameras:
    """x = R.X + t, pixel = f.m.(1 + k.|m|^2) + the middle of the photo; f and k are shared by photos of one lens"""
    def __init__(self, R, t, f, k, lens, mids, wh):
        self.wh = np.array(wh); self.R, self.t, self.f, self.k, self.lens, self.mids = np.array(R, float), np.array(t, float), np.array(f, float), np.array(k, float), np.array(lens), np.array(mids, float)

    def pixel(self, i, X):
        """pixels and depths; i is one photo or one for each point"""
        q = np.einsum('...ij,...j->...i', self.R[i], X) + self.t[i]; g = self.lens[i]; z = q[..., 2]
        m = q[..., :2]/np.where(z > 1, z, np.nan)[..., None]; r = (m**2).sum(-1, keepdims=True)
        bend = self.k[g][..., None]*r; m = np.where(1 + 3*bend > 0, m, np.nan)      # further out the formula folds back into the picture
        return m*(1 + bend)*self.f[g][..., None] + self.mids[i], z

    def flat(self, i, x):
        """pixels as (X/Z, Y/Z), without the bend of the lens"""
        g = self.lens[i]; b = m = (np.asarray(x, float)-self.mids[i])/self.f[g][..., None]
        for _ in range(5): m = b/(1 + self.k[g][..., None]*(m**2).sum(-1, keepdims=True))
        return m

    def eye(self, i): return -self.R[i].T @ self.t[i]
    def rays(self, i, x): m = self.flat(i, x); return np.concatenate([m, np.ones(m.shape[:-1] + (1,))], -1) @ self.R[i]

    def lines(self, i, x, j):
        """for places in photo i the lines a.x + b.y + c = 0 in photo j, |a, b| = 1, in flat pixels of j"""
        R = self.R[j] @ self.R[i].T; E = skew(self.t[j] - R @ self.t[i]) @ R; m = self.flat(i, x); f = self.f[self.lens[j]]
        l = np.c_[m, np.ones(len(m))] @ E.T; l = l*[1/f, 1/f, 1]; return l/np.linalg.norm(l[:, :2], axis=1, keepdims=True)

    def flat_pixels(self, i, x): return self.flat(i, x)*self.f[self.lens[i]]

    def points(self, i, x, j, y):
        """the places seen at x in photo i and at y in photo j"""
        a, b, D, E = self.eye(i), self.eye(j), self.rays(i, x), self.rays(j, y); aa, bb, ab = (D*D).sum(1), (E*E).sum(1), (D*E).sum(1); w = b-a
        den = np.maximum(aa*bb-ab**2, 1e-9*aa*bb); u = ((D @ w)*bb-(E @ w)*ab)/den; v = ((D @ w)*ab-(E @ w)*aa)/den
        return (a + u[:, None]*D + b + v[:, None]*E)/2


# --- what the photos share
def features(img):
    """SIFT at half the size: the rest of a photo from a phone is noise"""
    s = min(1., 2100/max(img.shape[:2])); g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY); g = cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else g
    g = cv2.createCLAHE(2, (16, 12)).apply(g); k, d = cv2.SIFT_create(9000, contrastThreshold=.012).detectAndCompute(g, None)
    if d is None: return np.zeros((0, 2)), np.zeros((0, 128), np.float32)
    d = np.sqrt(d/(d.sum(1, keepdims=True)+1e-9)).astype(np.float32); return (np.array([q.pt for q in k])+.5)/s-.5, d


def alike(cam, F, i, j, band):
    """pairs of features that look alike near their lines: (of i, of j, how much), the most alike first"""
    (x, a), (y, b) = F[i], F[j]; L = cam.lines(i, x, j).astype(np.float32); fy = cam.flat_pixels(j, y).astype(np.float32); out = []
    for s in range(0, len(x), 1024):
        sim = a[s:s+1024] @ b.T; off = L[s:s+1024, :2] @ fy.T; off += L[s:s+1024, 2:]; r, c = np.nonzero((sim > .7) & (np.abs(off) < band)); out.append(((r+s).astype(np.int32), c.astype(np.int32), sim[r, c]))
    r, c, v = (np.concatenate(q) for q in zip(*out)) if out else (np.zeros(0, int),)*3; o = np.argsort(-v); return r[o], c[o], v[o]

def moved(cam, F, i, j):
    """whether what the two photos share clearly says that the cube stood elsewhere in one of them"""
    (x, a), (y, b) = F[i], F[j]
    if len(x) < 30 or len(y) < 30: return False
    to = np.zeros(len(x), int); one = np.zeros(len(x)); two = np.zeros(len(x)); back = np.zeros(len(y), int); top = np.zeros(len(y), np.float32)
    for s in range(0, len(x), 1024):
        sim = a[s:s+1024] @ b.T; k = sim.argmax(1); r = np.arange(len(k)); q = sim.argmax(0); m = sim[q, np.arange(len(y))]; better = m > top; back[better], top[better] = q[better]+s, m[better]
        to[s:s+1024], one[s:s+1024] = k, sim[r, k]; sim[r, k] = 0; two[s:s+1024] = sim.max(1)
    ok = np.flatnonzero((np.arccos(np.clip(one, 0, 1)) < .72*np.arccos(np.clip(two, 0, 1))) & (back[to] == np.arange(len(x))))
    if len(ok) < 30: return False
    _, fit = cv2.findFundamentalMat(x[ok], y[to[ok]], cv2.USAC_MAGSAC, 4., .999, 5000)
    if fit is None or fit.sum() < 30: return False
    ok = ok[fit.ravel() > 0]; _, flat = cv2.findHomography(x[ok], y[to[ok]], cv2.USAC_MAGSAC, 8.)
    if flat is not None and len(ok)-flat.sum() < 20: return False       # one flat print, which a box may have on two of its sides
    off = np.abs((cam.lines(i, x[ok], j)*np.c_[cam.flat_pixels(j, y[to[ok]]), np.ones(len(ok))]).sum(1)); return bool(np.median(off) > 60)

def best(own, other, v, n):
    """for every feature its best partner and how clearly it is the best; the pairs come sorted"""
    o = np.argsort(own, kind='stable'); own, other, v = own[o], other[o], np.arccos(np.clip(v[o], 0, 1)); first = np.flatnonzero(np.r_[True, own[1:] != own[:-1]]) if len(own) else np.zeros(0, int)
    two = np.full(len(first), np.arccos(.7)); more = first+1 < np.r_[first[1:], len(own)]; two[more] = v[first[more]+1]
    to, clear = np.full(n, -1), np.full(n, 9.); to[own[first]] = other[first]; clear[own[first]] = v[first]/np.maximum(two, 1e-6); return to, clear

def matches(cam, F, i, j, tol, near):
    """pairs of features. Near a line there is always something that looks alike, so the same search is done
    along wrong lines too: as clear as a match must be, wrong lines give only one for ten of the right ones."""
    r, c, v = near; off = (cam.lines(i, F[i][0], j)[r]*np.c_[cam.flat_pixels(j, F[j][0])[c], np.ones(len(c))]).sum(1)
    def both(shift):
        k = np.abs(off+shift) < tol; ab, qa = best(r[k], c[k], v[k], len(F[i][0])); ba, qb = best(c[k], r[k], v[k], len(F[j][0])); a = np.flatnonzero(ab >= 0); a = a[ba[ab[a]] == a]; return a, ab[a], np.maximum(qa[a], qb[ab[a]])
    a, b, q = both(0.); wrong = np.sort(np.concatenate([both(s)[2] for s in (6*tol, -6*tol)])); o = np.argsort(q); q = q[o]
    chance = np.searchsorted(wrong, q, 'right')/2; fine = np.where((chance <= .1*np.arange(1, len(q)+1)) & (q < .92))[0]
    n = fine[-1]+1 if len(fine) else 0; return a[o[:n]], b[o[:n]]

def tracks(pairs, F, cam, tol):
    """features joined over the photos, each at most once in a photo -> [(photos, spots, first guess)]"""
    up = {}
    def root(a):
        while up.setdefault(a, a) != a: up[a] = up[up[a]]; a = up[a]
        return a
    for (i, j), (a, b) in pairs.items():
        for x, y in zip(a, b): up[root((i, int(x)))] = root((j, int(y)))
    groups = {}
    for a in list(up): groups.setdefault(root(a), []).append(a)
    out = []
    for g in groups.values():
        ph = np.array([i for i, _ in g]); x = np.array([F[i][0][k] for i, k in g])
        if len(set(ph)) < len(ph): continue
        A = []; m = np.array([cam.flat(i, q) for i, q in zip(ph, x)])
        for i, q in zip(ph, m): P = np.c_[cam.R[i], cam.t[i]]; A += [q[0]*P[2]-P[0], q[1]*P[2]-P[1]]
        X = np.linalg.svd(np.array(A)*[1, 1, 1, 1000])[2][-1]*[1, 1, 1, 1000]
        if abs(X[3]) < 1e-9: continue
        X = X[:3]/X[3]; p, z = cam.pixel(ph, X[None].repeat(len(ph), 0))
        if (z > 50).all() and np.linalg.norm(p-x, axis=1).max() < 1.5*tol: out.append((ph, x, X))
    return out


# --- all the cameras together
def edge_normals(px):
    """for each corner of the patterns the normals of its two edges. The pattern lies a little deeper than the white
    around it, so from aside an edge moves by a pixel or two, and a sharp corner by many: only its distance from the edges counts."""
    q = px.reshape(-1, 4, 2); e = np.stack([q-np.roll(q, 1, 1), np.roll(q, -1, 1)-q], 2); e /= np.linalg.norm(e, axis=3, keepdims=True); return np.stack([-e[..., 1], e[..., 0]], -1).reshape(-1, 2, 2)

def adjust(cam, tr, seen, cubes, fsig, rounds=25):
    """least squares over cameras, lenses, points and cubes. `seen`: (photo, cube, places on the cube, pixels, sigma).
    `cubes`: name -> (R, t); the first one stays where it is. Returns the points and the covariance of the rest."""
    n, g = len(cam.R), len(cam.f); names = list(cubes)[1:]; size = 8*n + 2*g + 6*len(names); f0, mid0 = cam.f.copy(), cam.mids.copy()
    ci = np.concatenate([t[0] for t in tr]) if tr else np.zeros(0, int); pi = np.repeat(np.arange(len(tr)), [len(t[0]) for t in tr]); ob = np.concatenate([t[1] for t in tr]) if tr else np.zeros((0, 2)); X = np.array([t[2] for t in tr]).reshape(-1, 3)
    across = {(i, name): edge_normals(px) for i, name, _, px, _ in seen}
    def camera_part(c, i, P):
        """derivatives of the pixel by (turn, shift, middle), (ln f, k) and by the place"""
        RX = np.einsum('nij,nj->ni', c.R[i], P); q = RX + c.t[i]; z = q[:, 2]; m = q[:, :2]/z[:, None]; r = (m**2).sum(1); l = c.lens[i]; f, k = c.f[l], c.k[l]
        dm = np.zeros((len(i), 2, 3)); dm[:, 0, 0] = dm[:, 1, 1] = 1/z; dm[:, :, 2] = -m/z[:, None]
        du = (1+k*r)[:, None, None]*np.eye(2) + 2*k[:, None, None]*m[:, :, None]*m[:, None, :]; J = f[:, None, None]*du @ dm
        S = np.zeros((len(i), 3, 3)); S[:, 0, 1], S[:, 0, 2], S[:, 1, 0], S[:, 1, 2], S[:, 2, 0], S[:, 2, 1] = RX[:, 2], -RX[:, 1], -RX[:, 2], RX[:, 0], RX[:, 1], -RX[:, 0]
        return np.concatenate([J @ S, J, np.broadcast_to(np.eye(2), (len(i), 2, 2))], 2), np.stack([f[:, None]*m*(1+k*r)[:, None], f[:, None]*m*r[:, None]], 2), J @ c.R[i]
    def build(c, X, Q):
        H = np.zeros((size, size)); b = np.zeros(size); cost = 0.; W = V = bp = None
        if len(tr):
            p, z = c.pixel(ci, X[pi]); e = np.nan_to_num(p-ob, nan=1e3); s = (e**2).sum(1)/2.25; w = 1/(1+s/4)/2.25; cost += 4*np.log1p(s/4).sum()   # Cauchy: what is far off hardly counts
            lost = np.zeros(len(X), bool); lost[pi[~np.isfinite(p).all(1)]] = True; w[lost[pi]] = 0.       # a wrong match that went behind a camera: at depth 0 its derivatives have no limit
            Jc, Jl, Jp = camera_part(c, ci, X[pi]); lens = 8*n + 2*c.lens[ci]; idx = np.concatenate([8*ci[:, None]+np.arange(8), lens[:, None]+np.arange(2)], 1); J = np.concatenate([Jc, Jl], 2)
            JW = J*w[:, None, None]; h = np.einsum('nai,naj->nij', JW, J); np.add.at(H, (idx[:, :, None], idx[:, None, :]), h); np.add.at(b, idx, np.einsum('nai,na->ni', JW, e))
            V = np.zeros((len(X), 3, 3)); np.add.at(V, pi, np.einsum('nai,naj->nij', Jp*w[:, None, None], Jp)); bp = np.zeros((len(X), 3)); np.add.at(bp, pi, np.einsum('nai,na->ni', Jp*w[:, None, None], e)); W = (idx, np.einsum('nai,naj->nij', JW, Jp))
        for i, name, O, px, sig in seen:
            R, t = Q[name]; P = O @ R.T + t; ii = np.full(len(P), i); p, _ = c.pixel(ii, P); e = np.einsum('nab,nb->na', across[i, name], np.nan_to_num(p-px, nan=1e3))/sig; Jc, Jl, Jp = camera_part(c, ii, P); idx = [*range(8*i, 8*i+8), 8*n+2*c.lens[i], 8*n+2*c.lens[i]+1]; J = np.concatenate([Jc, Jl], 2)
            if name in names:
                q = 8*n+2*g+6*names.index(name); idx += range(q, q+6); S = np.array([-skew(v) for v in P-t]); J = np.concatenate([J, Jp @ S, Jp], 2)
            J = np.einsum('nab,nbk->nak', across[i, name], J).reshape(-1, len(idx))/sig; H[np.ix_(idx, idx)] += J.T @ J; b[idx] += J.T @ e.ravel(); cost += (e**2).sum()
        for l in range(g):
            for a, v, s in ((0, np.log(c.f[l]/f0[l]), fsig[l]), (1, c.k[l], .015)): H[8*n+2*l+a, 8*n+2*l+a] += 1/s**2; b[8*n+2*l+a] += v/s**2; cost += (v/s)**2
        for i in range(n):
            for a in (0, 1): v = c.mids[i, a]-mid0[i, a]; H[8*i+6+a, 8*i+6+a] += 1/SWAY**2; b[8*i+6+a] += v/SWAY**2; cost += (v/SWAY)**2
        return H, b, W, V, bp, cost
    def reduce(H, b, W, V, bp, lam):
        H = H + np.diag(lam*np.diag(H)+1e-12)
        if W is None: return H, b, None
        Vi = np.linalg.inv(V + lam*np.einsum('nij,ij->nij', V, np.eye(3)) + 1e-9*np.eye(3)); idx, w = W; Y = np.einsum('nij,njk->nik', w, Vi[pi]); b = b.copy(); np.subtract.at(b, idx, np.einsum('nij,nj->ni', Y, bp[pi]))
        full = np.zeros((len(X), size, 3)); np.add.at(full, (pi[:, None], idx), w); half = np.einsum('nij,njk->nik', full, np.linalg.cholesky(Vi)); half = half.transpose(1, 0, 2).reshape(size, -1); return H - half @ half.T, b, (full, Vi)
    def moved(c, X, Q, d, dX):
        R = [turn(d[8*i:8*i+3]) @ c.R[i] for i in range(n)]; t = [c.t[i]+d[8*i+3:8*i+6] for i in range(n)]; mids = c.mids+[d[8*i+6:8*i+8] for i in range(n)]; l = d[8*n:8*n+2*g].reshape(-1, 2); out = {}
        for k, (R0, t0) in Q.items(): q = 8*n+2*g+6*names.index(k) if k in names else None; out[k] = (R0, t0) if q is None else (turn(d[q:q+3]) @ R0, t0+d[q+3:q+6])
        return Cameras(R, t, c.f*np.exp(l[:, 0]), c.k+l[:, 1], c.lens, mids, c.wh), X+dX, out
    lam = 1e-3; Q = dict(cubes); parts = build(cam, X, Q)
    for _ in range(rounds):
        S, b, back = reduce(*parts[:5], lam); d = -np.linalg.solve(S, b); dX = np.zeros_like(X)
        if back: dX = -np.einsum('nij,nj->ni', back[1], parts[4] + np.einsum('nij,i->nj', back[0], d))
        c2, X2, Q2 = moved(cam, X, Q, d, dX); new = build(c2, X2, Q2)
        if new[5] < parts[5]:
            done = parts[5]-new[5] < 1e-4*parts[5]; cam, X, Q, parts, lam = c2, X2, Q2, new, max(lam/5, 1e-9)
            if done: break
        else:
            lam *= 8
            if lam > 1e6: break
    S, _, _ = reduce(*parts[:5], 0.); cov = np.linalg.pinv(S, hermitian=True)
    rng = np.random.default_rng(0); L = np.linalg.cholesky(cov + 1e-12*np.trace(cov)/size*np.eye(size)); others = [moved(cam, X, Q, SPREAD*(L @ rng.normal(size=size)), 0*X)[::2] for _ in range(SAMPLES)]
    return cam, X, Q, others


def examined(path):
    """a photo that cannot be opened is one without a cube; it must not end the work on the others"""
    try: s = C.analyse(path)
    except (OSError, SystemExit) as e: print(f'{path}: {e}', file=sys.stderr); return dict(cubes={})
    return dict(s, cubes={c: v for c, v in s['cubes'].items() if v['px'] >= READABLE})

# --- photos between which the cubes were moved
def stands_on(v):
    """the side a cube stands on, or None where the photo looks down too steeply to tell"""
    return v['down'] if (cv2.Rodrigues(v['r'])[0] @ C.FACES[v['down']][0])[1] > .7 else None

def turned(s, o, c):
    """whether a cube clearly stands on another side in the other photo, if both were taken with the phone upright"""
    a, b = stands_on(s['cubes'][c]), stands_on(o['cubes'][c]); return bool(a and b and a != b)

def shifted(s, o, a, b):
    """whether two cubes are clearly nearer or further from each other in the other photo. That does not depend on how they are turned, which small cubes tell badly,
    but it does on the focal length, so a guessed one proves nothing."""
    if s['fsrc'] != 'EXIF' or o['fsrc'] != 'EXIF': return False
    def apart(s): p, q = (np.ravel(s['cubes'][c]['t']) for c in (a, b)); return np.linalg.norm(p-q), 50 + .1*max(np.linalg.norm(p), np.linalg.norm(q))
    (d, give), (e, more) = apart(s), apart(o); return abs(d-e) > give+more

def rearranged(s, o):
    """whether two cubes changed towards each other between the photos: unlike the side a cube stands on, that does not depend on how the phone was held"""
    def between(s, a, b): R, Q = (cv2.Rodrigues(s['cubes'][c]['r'])[0] for c in (a, b)); return R.T @ Q
    def angle(a, b): return np.degrees(np.arccos(np.clip((np.trace(between(s, a, b).T @ between(o, a, b))-1)/2, -1, 1)))
    return any(shifted(s, o, a, b) or angle(a, b) > 60 for a, b in itertools.combinations(sorted(set(s['cubes']) & set(o['cubes'])), 2))

def false_cubes(i, S):
    """the cubes that all the other photos contradict, in a photo that two more of its cubes confirm. One at a time, the worst first: it contradicts the right ones too."""
    s, out = S[i], []; others = [o for j, o in S.items() if j != i]
    while True:
        left, bad = [c for c in s['cubes'] if c not in out], []
        for c in left:
            rest = [a for a in left if a != c]; seen = [o for o in others if c in o['cubes']]
            confirmed = any(a in o['cubes'] and b in o['cubes'] and not (turned(s, o, a) or turned(s, o, b) or shifted(s, o, a, b)) for a, b in itertools.combinations(rest, 2) for o in others)
            against = [turned(s, o, c) + sum(a in o['cubes'] and shifted(s, o, a, c) for a in rest) for o in seen]
            if confirmed and len(seen) > 1 and all(against): bad.append((sum(against), -s['cubes'][c]['px'], c))
        if not bad: return out
        out.append(max(bad)[2])

def fitting(s, group):
    """the cubes of a photo that stand as they do in a group of photos; none when it is of another arrangement.
    A cube that contradicts is left out only when two others confirm the photo, or one that is much easier to read: it is a false one, or was moved alone."""
    faint = lambda c: s['cubes'][c]['px'] < CLEAR
    good = [c for c in s['cubes'] if not any(c in o['cubes'] and turned(s, o, c) for o in group)]
    while True:
        pairs = [(a, b, [shifted(s, o, a, b) for o in group if a in o['cubes'] and b in o['cubes']]) for a, b in itertools.combinations(good, 2)]
        wrong = [(a, b) for a, b, found in pairs if any(found)]
        if not wrong:
            settled = all(faint(c) for c in s['cubes'] if c not in good) and any(not faint(c) and any(c in o['cubes'] for o in group) for c in good)
            return good if len(good) == len(s['cubes']) or settled or any(found for _, _, found in pairs) else []
        n = sorted(((sum(c in p for p in wrong), faint(c), c) for c in good), reverse=True)
        if n[0][:2] == n[1][:2]: return []        # either of the two may have been moved
        good.remove(n[0][2])

def arrangements(S):
    """photos in groups, in each of which the cubes stand the same: [{photo: what `examined` says, without cubes that do not fit}], the largest first"""
    false = {i: false_cubes(i, S) for i in S}; S = {i: dict(s, cubes={c: v for c, v in s['cubes'].items() if c not in false[i]}) for i, s in S.items()}
    left, out = dict(S), []; clear = lambda i: (sum(v['px'] >= CLEAR for v in S[i]['cubes'].values()), max(v['px'] for v in S[i]['cubes'].values()))
    while left:
        first = max(left, key=clear); group = {first: left.pop(first)}; grew = True
        while grew:
            grew = False; known = {c for s in group.values() for c in s['cubes']}
            for i in sorted(left, key=lambda i: (len(known & set(left[i]['cubes'])), clear(i)), reverse=True):
                good = fitting(left[i], group.values()) if known & set(left[i]['cubes']) else []
                if known & set(good): s = left.pop(i); group[i] = dict(s, cubes={c: s['cubes'][c] for c in good}); grew = True; break
        out.append(group)
    apart = []
    for group in sorted(out, key=len, reverse=True):        # a cube that only looks turned may have been photographed with the phone aside
        cubes = {c for s in group.values() for c in s['cubes']}
        same = next((g for g in apart if cubes & {c for s in g.values() for c in s['cubes']} and not any(rearranged(s, o) for s in group.values() for o in g.values())), None)
        if same is None: apart.append(group)
        else: same.update(group)
    return sorted((dict(sorted(g.items())) for g in apart), key=len, reverse=True)

def solve(paths, say=lambda *_a: None):
    """-> what Scene is made of, or None"""
    say('cubes', 0.)
    with ThreadPoolExecutor(4) as ex: S = dict(enumerate(ex.map(examined, paths)))
    S = {i: s for i, s in S.items() if s['cubes']}
    if not S: return None
    S, *rest = arrangements(S); there = {c for s in S.values() for c in s['cubes']}
    elsewhere = {i for group in rest if there & {c for s in group.values() for c in s['cubes']} for i in group}     # the others just share no cube with these
    downs = {}
    for s in S.values():
        for c, v in s['cubes'].items(): downs.setdefault(c, []).append(v['down'])
    ref = max(downs, key=lambda c: (len(downs[c]), max(s['cubes'][c]['px'] for s in S.values() if c in s['cubes']))); down = max(set(downs[ref]), key=downs[ref].count)
    W, Cm = C.chain(S, ref, down); at = sorted(Cm); cam, fsig = first_cameras(S, Cm, at); F = [np.zeros((0, 2))]*len(at); out = set()
    if len(at) > 1:
        say('details', .1)
        with ThreadPoolExecutor(2) as ex: F = list(          # more at once would take gigabytes
            ex.map(lambda i: features(C.load(paths[i])[0]), at))
        pairs = neighbours(cam, np.mean([A[:3, 3] for A in W.values()], axis=0))
        with ThreadPoolExecutor(4) as ex: wrong = [p for p, bad in zip(pairs, ex.map(lambda p: moved(cam, F, *p), pairs)) if bad]
        while wrong:
            n = [i for p in wrong for i in p]; worst = max(set(n), key=lambda i: (n.count(i), i)); out.add(worst); wrong = [p for p in wrong if worst not in p]
    if out:
        F = [f for n, f in enumerate(F) if n not in out]; out = {at[n] for n in out}; S = {i: s for i, s in S.items() if i not in out}; W, Cm = C.chain(S, ref, down); again = sorted(Cm); F = [f for i, f in zip([i for i in at if i not in out], F) if i in Cm]; at = again; cam, fsig = first_cameras(S, Cm, at)
    cubes = {c: (A[:3, :3], A[:3, 3]) for c, A in W.items()}; seen = [(n, c, np.concatenate([m['obj'] for m in v['ms']]), np.concatenate([m['img'] for m in v['ms']]), 1.) for n, i in enumerate(at) for c, v in S[i]['cubes'].items() if c in W]
    about = dict(at=at, moved=sorted(out | elsewhere), down={c: next(v['down'] for s in S.values() for q, v in s['cubes'].items() if q == c) if c != ref else down for c in cubes},
                 shown={i: [c for c in S[i]['cubes'] if c in cubes] for i in at}, doubtful=at if len(at) < 2 and all(C.doubtful(v) for v in S[at[0]]['cubes'].values()) else [])
    if len(at) < 2: cam, X, cubes, others = adjust(cam, [], seen, cubes, fsig); return dict(about, together=[at], cam=cam, cubes=cubes, others=others, X=X)
    pairs = neighbours(cam, np.mean([t for _, t in cubes.values()], axis=0)); near = {}
    for tol, share in ((30., .2), (8., .6), (4., .9)):          # the share as it came out for seven photos
        say('cameras', share)
        def match(p):
            # kept only once the cameras are nearly right and few pairs are near the lines: in all they take gigabytes
            found = near.get(p) or alike(cam, F, *p, 8*tol)
            if tol == 8: near[p] = found
            return matches(cam, F, *p, tol, found)
        with ThreadPoolExecutor(4) as ex: M = dict(zip(pairs, ex.map(match, pairs)))
        tr = tracks(M, F, cam, tol); cam, X, cubes, others = adjust(cam, tr, seen, cubes, fsig)
    return dict(about, together=[[at[n] for n in g] for g in together(tr, len(at))], cam=cam, cubes=cubes, others=others, X=X)

def together(tr, n, enough=40):
    """groups of photos that enough features join, by their numbers"""
    shared = np.zeros((n, n), int); group = list(range(n))
    for ph, _, _ in tr:
        for i, j in itertools.combinations(sorted(ph), 2): shared[i, j] += 1
    for i, j in np.argwhere(shared >= enough): group = [group[i] if g == group[j] else g for g in group]
    return [[i for i in range(n) if group[i] == g] for g in dict.fromkeys(group)]

def neighbours(cam, middle, most=6):
    """pairs of photos to compare: every photo with those taken from the nearest directions"""
    d = np.array([cam.eye(i)-middle for i in range(len(cam.R))]); d /= np.linalg.norm(d, axis=1, keepdims=True); order = np.argsort(-(d @ d.T-2*np.eye(len(d))), axis=1, kind='stable')
    return sorted({(min(i, int(j)), max(i, int(j))) for i in range(len(d)) for j in order[i, :most] if j != i})

def first_cameras(S, Cm, at):
    """what the cubes alone say, and how far off the focal lengths may be"""
    groups = sorted({S[i]['group'] for i in at}, key=str); of = {g: [S[i] for i in at if S[i]['group'] == g] for g in groups}
    cam = Cameras([Cm[i][:3, :3] for i in at], [Cm[i][:3, 3] for i in at], [float(np.median([s['f'] for s in of[g]])) for g in groups], [0.]*len(groups), [groups.index(S[i]['group']) for i in at], [[(q-1)/2 for q in S[i]['wh']] for i in at], [S[i]['wh'] for i in at])
    return cam, [.02 if all(s['fsrc'] == 'EXIF' for s in of[g]) else .3 for g in groups]


# --- the same place in another photo
AROUND = [np.array([0, 0, 1.])] + [np.array([np.cos(a), np.sin(a), 0]) for a in np.arange(16)*np.pi/8]     # ways a surface may face: up, or upright
WINDOWS = [(h, np.array(o)*h) for h in (16., 36.) for o in ((0, 0), (.8, .8), (-.8, .8), (.8, -.8), (-.8, -.8))]  # around the place or beside it, as it may be on an edge
GRID = np.linspace(1/FAR, 1/NEAR, 1600)

class Pictures:
    """grey photos in halved sizes, read when needed"""
    def __init__(self, paths): self.paths, self.kept = paths, {}
    def __getitem__(self, i):
        if i not in self.kept:
            g = cv2.cvtColor(C.load(self.paths[i])[0], cv2.COLOR_BGR2GRAY); self.kept[i] = [g] + [g := cv2.pyrDown(g) for _ in range(4)]
        return self.kept[i]

def sample(levels, l, xy):
    xy = ((xy+.5)/2**l-.5).astype(np.float32); return cv2.remap(levels[l].astype(np.float32) if levels[l].dtype != np.uint8 else levels[l], xy[..., 0], xy[..., 1], cv2.INTER_LINEAR, borderValue=0).astype(np.float32)

def depths(cam, i, x, j, wh, step=2.5):
    """places along the ray through x, `step` pixels apart in photo j, as distances along it"""
    e, d = cam.eye(i), cam.rays(i, x[None])[0]; z = 1/np.linspace(1/NEAR, 1/FAR, 400); p, _ = cam.pixel(j, e + z[:, None]*d); ok = np.isfinite(p).all(1) & (p >= 0).all(1) & (p < wh).all(1)
    if ok.sum() < 2: return None
    a = np.r_[0, np.cumsum(np.where(ok[1:] & ok[:-1], np.nan_to_num(np.linalg.norm(np.diff(p, axis=0), axis=1)), 0))]
    return 1/np.interp(np.arange(0, a[-1], step), a, 1/z) if a[-1] > step else None

def likeness(cam, pics, i, x, j, window, z):
    """how much photo j at each distance looks like photo i around x, over the ways the surface may face"""
    half, off = window; g = np.linspace(-half, half, 9); uv = np.stack(np.meshgrid(g, g), -1).reshape(-1, 2)+off; l = max(0, min(4, int(np.log2(half/4)))); a = sample(pics[i], l, (x+uv)[None])[0]; spread = a.std()
    if spread < 3: return None
    a = (a-a.mean())/spread; e, D = cam.eye(i), cam.rays(i, np.vstack([x[None], x+uv])); d0, D = D[0], D[1:]; Q = e+z[:, None]*d0; to = cam.eye(j)-Q; out = np.full(len(z), -1.); mid = len(uv)//2
    for N in AROUND:
        s0 = d0 @ N
        if abs(s0) < .1*np.linalg.norm(d0): continue
        s = D @ N; k = s0/np.where(np.abs(s) < 1e-9, 1e-9, s)
        if (k <= .2).any() or (k > 5).any(): continue
        good = np.flatnonzero((to @ N)*-s0 > .1*np.linalg.norm(to, axis=1)*abs(s0))
        if not len(good): continue
        p, _ = cam.pixel(j, e + (z[good, None]*k[None])[..., None]*D[None]); fine = np.isfinite(p).all((1, 2)); good, p = good[fine], p[fine]
        if not len(good): continue
        m = int(np.clip(round(np.log2(max(np.median(np.linalg.norm(p[:, mid+1]-p[:, mid], axis=1)), 1))), 0, 4)); b = sample(pics[j], m, p); b -= b.mean(1, keepdims=True)
        out[good] = np.maximum(out[good], (b*a).mean(1)/np.maximum(b.std(1), 3))
    return out

def candidates(cam, pics, i, x, j, near=12.):
    """[(distance, pixel, likeness, how much more than anywhere else, window)] of the best place for each window"""
    wh = np.array(pics[j][0].shape[::-1]); z = depths(cam, i, x, j, wh); out = []
    if z is None or len(z) < 3: return out
    p, _ = cam.pixel(j, cam.eye(i)+z[:, None]*cam.rays(i, x[None])[0])
    for n, w in enumerate(WINDOWS):
        v = likeness(cam, pics, i, x, j, w, z)
        if v is None: continue
        k = v.argmax(); far = np.linalg.norm(p-p[k], axis=1) > near; out.append((z[k], p[k], v[k], v[k]-(v[far].max() if far.any() else 0), n))
    return out

# --- answers
REACH = 3000.           # mm; the plane of a side is not known exactly further from its cube, and what is seen there is hardly in it
READ = 2.               # px, how exactly a place is found
class Scene:
    def __init__(self, paths, at, moved, cam, cubes, others, X, down, shown, doubtful, together):
        """`others`: cameras and cubes that would fit the photos about as well"""
        self.at, self.moved, self.cam, self.cubes, self.others, self.X, self.down, self.shown, self.doubtful, self.together = at, moved, cam, cubes, others, X, down, shown, doubtful, together; self.pics = Pictures([paths[i] for i in at]); self.pool = ThreadPoolExecutor(min(8, os.cpu_count() or 2))

    def ways(self, i, x):
        """the other photos, the best to look at first, with the line on which the place must be"""
        e, d = self.cam.eye(i), self.cam.rays(i, x[None])[0]; z = 1/np.linspace(1/NEAR, 1/FAR, 160); usual = 1500.
        if len(self.X):
            p, depth = self.cam.pixel(i, self.X); ok = np.isfinite(p).all(1) & (depth > 0)
            if ok.any(): usual = float(np.median(depth[ok][np.argsort(np.linalg.norm(p[ok]-x, axis=1))[:7]]))
        out = []
        for j in range(len(self.at)):
            if j == i: continue
            p, _ = self.cam.pixel(j, e+z[:, None]*d); ok = np.isfinite(p).all(1) & (p >= 0).all(1) & (p < self.cam.wh[j]).all(1)
            if ok.sum() < 2: continue
            P = e+usual*d; a, b = e-P, self.cam.eye(j)-P; angle = np.degrees(np.arccos(np.clip(a @ b/np.linalg.norm(a)/np.linalg.norm(b), -1, 1))); there = ok[np.abs(z-usual).argmin()]
            k = np.flatnonzero(ok); line = p[k[0]:k[-1]+1]; line = line[np.isfinite(line).all(1)]; out.append((float(np.exp(-((angle-30)/30)**2)+.7*there), j, line))
        return sorted(out, key=lambda q: -q[0])

    # the sides of the cubes
    @staticmethod
    def side(cubes, name, side):
        """the middle of a side, its normal and the two ways along it"""
        R, t = cubes[name]; n, u, v = (R @ a for a in C.FACES[side]); return t+n*C.edge(name)/2, n, u, v

    def about(self):
        def one(n, name):
            sides, front = {}, []
            for s in C.FACES:
                m, w, u, v = self.side(self.cubes, name, s); h = C.edge(name)/2; p, _ = self.cam.pixel(n, m+h*np.array([u+v, v-u, -u-v, u-v]))
                if np.isfinite(p).all(): sides[s] = p.round(1).tolist()
                if s in sides and (self.cam.eye(n)-m) @ w > 0: front.append(s)
            return dict(sides=sides, front=front)
        low = {c: self.side(self.cubes, c, s)[0][2] for c, s in self.down.items()}; name = next(c for c in low if low[c] < min(low.values())+20)
        return dict(photos=self.at, sizes=self.cam.wh.tolist(), moved=self.moved, doubtful=self.doubtful, surface=[name, self.down[name]], together=self.together,
                    cameras={i: dict(C.camera(self.cam.f[l := self.cam.lens[n]], self.cam.R[n], self.cam.t[n], self.cam.wh[n].tolist(), self.cam.k[l]), middle=(self.cam.mids[n]-(self.cam.wh[n]-1)/2).round(2).tolist()) for n, i in enumerate(self.at)},
                    stands={c: C.standing(c, self.down[c], R, t) for c, (R, t) in self.cubes.items()},
                    cubes={i: {c: one(n, c) for c in sorted(self.shown[i], key=lambda c: np.linalg.norm(self.cubes[c][1]-self.cam.eye(n)))} for n, i in enumerate(self.at)})

    def grid(self, i, name, side, reach=6, step=100.):
        n = self.at.index(i); m, _, u, v = self.side(self.cubes, name, side); a = np.arange(-reach, reach+1)*step; out = []
        for one, two in ((u, v), (v, u)):
            for k in a:
                p, z = self.cam.pixel(n, m + k*one + np.linspace(a[0], a[-1], 49)[:, None]*two); run = []
                for q, d in zip(p, z):
                    if d > 60 and np.isfinite(q).all() and (np.abs(q-self.cam.wh[n]/2) < 1.5*self.cam.wh[n]).all(): run.append(q.round(1).tolist()); continue
                    if len(run) > 1: out.append(run)
                    run = []
                if len(run) > 1: out.append(run)
        return dict(lines=out)

    def find(self, i, x, on=None):
        i, x = self.at.index(i), np.array(x, float); ways = self.ways(i, x); hits = []
        for (_, j, _), got in zip(ways, self.pool.map(lambda w: candidates(self.cam, self.pics, i, x, w[1]), ways[:6])): hits += [(j, *h) for h in got]
        sure, spots = self.agreed(i, x, [w[1] for w in ways], hits); return dict(sure=sure, seen=[dict(photo=self.at[j], line=line.round(1).tolist(), spot=spots.get(j)) for _, j, line in ways],
                                                                                   apart=bool(on) and self.apart(i, x, spots if sure else {}, on))

    def apart(self, i, x, spots, on):
        """whether other photos say that what is seen at x is not in the plane of that side, or all that is known around it is well in front of the plane or behind it"""
        assumed = self.meet(self.cam, self.cubes, i, x, on); e = self.cam.eye(i); away = np.linalg.norm(assumed-e); give = max(30., .05*away)
        if spots: return bool(np.linalg.norm(self.place(self.cam, [(i, x, READ)] + [(j, np.array(p), READ) for j, p in spots.items()])-assumed) > give)
        if not len(self.X): return False
        p, z = self.cam.pixel(i, self.X); near = np.nan_to_num(np.linalg.norm(p-x, axis=1), nan=1e9); k = np.argsort(near)[:5]; k = k[near[k] < .05*self.cam.wh[i].max()]; d = np.linalg.norm(self.X[k]-e, axis=1)-away
        return len(k) >= 3 and bool((d < -2*give).all() or (d > 2*give).all())

    def agreed(self, i, x, photos, hits):
        """What the windows and photos agree on. Sure only when nothing else comes close and the windows on
        all sides of the place say so: at the corner of a thing most of them see the wall behind it."""
        if not hits: return False, {}
        e, d = self.cam.eye(i), self.cam.rays(i, x[None])[0]; P = np.array([[self.cam.pixel(j, e+h[1]*d[None])[0][0] for j in photos] for h in hits]); of = np.array([h[0] for h in hits])
        w = np.array([max(0, h[3]-.8)*5*np.clip(h[4]/.1, 0, 1) for h in hits]); same = np.nan_to_num(np.linalg.norm(P[:, None]-P[None], axis=3), nan=0.).max(2) < 20
        def top(use):
            """the best supported answer among some of the hits, its support and that of the next one"""
            full = (same & use) @ w*use; q = int(full.argmax()); return q, full[q], max((full[r] for r in np.flatnonzero(~same[q] & use)), default=0.)
        def spots(q, use):
            by = {}
            for r in np.flatnonzero(same[q] & use & (w > 0)): by.setdefault(int(of[r]), []).append(r)
            return {j: hits[max(r, key=lambda n: w[n])][2].round(1).tolist() for j, r in by.items() if w[r].sum() > .1}
        def around(q, use): return {hits[r][5] % 5 for r in np.flatnonzero(same[q] & use & (w > 0))} >= {1, 2, 3, 4}
        everything = np.ones(len(hits), bool); q, full, rival = top(everything); found = spots(q, everything)
        if len(found) > 1 and full > 3 and rival < .3*full: return around(q, everything), found
        alone, most = {}, 0.
        for j in set(of.tolist()):
            q, own, second = top(of == j)
            if own > 4 and second < .15*own and (w[~same[q] & (of != j)].sum() < .5*own): return around(q, of == j), spots(q, of == j)
            if own > max(2, most) and second < .7*own: alone, most = spots(q, of == j), own
        return False, alone

    @staticmethod
    def place(cam, end):
        """the place nearest to all the rays, each counted by how exact it is there"""
        M, v = np.zeros((3, 3)), np.zeros(3); X = None
        for _ in range(2):
            for i, x, s in end:
                D = cam.rays(i, x[None])[0]; D = D/np.linalg.norm(D); e = cam.eye(i); w = 1/s**2/(1. if X is None else ((X-e) @ (X-e))/1e6); Q = (np.eye(3)-np.outer(D, D))*w; M += Q; v += Q @ e
            X = np.linalg.solve(M, v); M, v = np.zeros((3, 3)), np.zeros(3)
        return X

    @classmethod
    def meet(cls, cam, cubes, i, x, on):
        """where the ray through x meets the plane of a side"""
        m, n, _, _ = cls.side(cubes, *on); D = cam.rays(i, x[None])[0]; D = D/np.linalg.norm(D); e = cam.eye(i); slope = D @ n
        if abs(slope) < .01 or (m-e) @ n/slope < 10: raise ValueError('the plane is not seen there')
        X = e + (m-e) @ n/slope*D
        if np.linalg.norm(X-m) > REACH: raise ValueError('too far from the cube')
        return X

    @staticmethod
    def away(cam, i, x, far):
        """the place seen at x this far from the camera: a point of a model that the app has put into the photo"""
        D = cam.rays(i, x[None])[0]; return cam.eye(i) + far*D/np.linalg.norm(D)

    def carried(self, cubes, X):
        """the same place among other cubes: a model stands by a cube, so its points go with the nearest one"""
        c = min(self.cubes, key=lambda c: np.linalg.norm(self.cubes[c][1]-X))
        if cubes is self.cubes or c not in cubes: return X
        (R, t), (Q, s) = self.cubes[c], cubes[c]; return Q @ R.T @ (X-t) + s

    @staticmethod
    def over(cam, i, x, foot, way):
        """how far from the foot along `way` is what is seen at x"""
        D = cam.rays(i, x[None])[0]; D = D/np.linalg.norm(D); e = cam.eye(i); c = D @ way; w = foot-e
        if 1-c*c < 1e-4 or (w @ D-(w @ way)*c)/(1-c*c) < 10: raise ValueError('nothing is over the foot there')
        return (c*(w @ D)-w @ way)/(1-c*c)

    def way(self, cam, cubes, ends):
        """up, or away from the side on which the foot is"""
        i, on = ends[0]['seen'][0][0], ends[0]['on']
        if not on: return np.array([0, 0, 1.])
        m, n, _, _ = self.side(cubes, *on); return n if (cam.eye(i)-m) @ n > 0 else -n

    def places(self, kind, cam, cubes, ends, noise=lambda s: 0.):
        out = []
        for n, end in enumerate(ends):
            seen = [(i, x+noise(s), s) for i, x, s in end['seen']]
            if kind == 'height' and n: way = self.way(cam, cubes, ends); out.append(out[0] + self.over(cam, *seen[0][:2], out[0], way)*way)
            elif end.get('far'): out.append(self.carried(cubes, self.away(self.cam, *end['seen'][0][:2], end['far'])))
            elif end['on'] and len(seen) == 1: out.append(self.meet(cam, cubes, *seen[0][:2], end['on']))
            else: out.append(self.place(cam, seen))
        return out

    @staticmethod
    def value(kind, P):
        if kind == 'area': return float(np.linalg.norm(sum(np.cross(a, b) for a, b in zip(P, P[1:] + P[:1])))/2)     # of what the outline covers in its own plane
        if kind != 'angle': return float(np.linalg.norm(P[0]-P[1]))
        a, b = P[0]-P[1], P[2]-P[1]; return float(np.degrees(np.arctan2(np.linalg.norm(np.cross(a, b)), a @ b)))

    def measure(self, kind, ends):
        ends = [dict(on=end.get('on'), far=end.get('far'), seen=[(self.at.index(i), np.array([x, y], float), max(s, READ)) for i, x, y, s in end['seen']]) for end in ends]; P = self.places(kind, self.cam, self.cubes, ends); out = dict(spots=[], off=[], guide={})
        def shown(X): return {self.at[j]: q[0].round(1).tolist() for j in range(len(self.at)) for q, z in [self.cam.pixel(j, X[None])] if z[0] > 1 and (q[0] >= 0).all() and (q[0] < self.cam.wh[j]).all()}
        for X, end in zip(P, ends):
            off = [np.linalg.norm(self.cam.pixel(i, X[None])[0][0]-x) for i, x, _ in end['seen']]; out['off'].append(round(float(np.nan_to_num(max(off), nan=1e4)), 1)); out['spots'].append(shown(X))
        if kind == 'height':
            line = P[0] + np.linspace(0, 3000, 61)[:, None]*self.way(self.cam, self.cubes, ends)
            for j in range(len(self.at)):
                p, z = self.cam.pixel(j, line); ok = (z > 60) & np.isfinite(p).all(1) & (p > -500).all(1) & (p < self.cam.wh[j]+500).all(1); n = len(ok) if ok.all() else int(ok.argmin())
                if n > 1: out['guide'][self.at[j]] = p[:n].round(1).tolist()
        if len(P) > 2 if kind == 'area' else len(P) == (3 if kind == 'angle' else 2):
            rough = [dict(end, seen=[(i, x, max(s, off/2)) for i, x, s in end['seen']]) for end, off in zip(ends, out['off'])]     # rays that miss each other were not read that exactly
            if kind == 'height': rough[1] = ends[1]
            rng = np.random.default_rng(0); tried = []; value = self.value(kind, P)
            for cam, cubes in self.others*3:
                try: tried.append(self.value(kind, self.places(kind, cam, cubes, rough, lambda s: rng.normal(0, s, 2))))
                except ValueError: pass
            sure = len(tried) > 2*len(self.others)      # else it is at the edge of what can be seen at all
            out.update(value=round(value, 2), give=round(2*max(float(np.sqrt(np.mean(np.square(np.array(tried)-value)))), .2 if kind == 'angle' else (.004 if kind == 'area' else .002)*value), 2) if sure else None)
            if kind == 'area': out['around'] = round(float(sum(np.linalg.norm(a-b) for a, b in zip(P, P[1:] + P[:1]))), 1)
        return out


def digest(paths):
    h = hashlib.sha256(json.dumps([VERSION, C.SIZE], sort_keys=True).encode())
    for p in paths:
        with open(p, 'rb') as f: h.update(hashlib.sha256(f.read()).digest())
    return h.hexdigest()

def packed(cam, cubes): return dict({k: getattr(cam, k).tolist() for k in ('R', 't', 'f', 'k', 'lens', 'mids', 'wh')}, cubes={c: [R.tolist(), t.tolist()] for c, (R, t) in cubes.items()})
def unpacked(d): return Cameras(**{k: v for k, v in d.items() if k != 'cubes'}), {c: (np.array(R), np.array(t)) for c, (R, t) in d['cubes'].items()}

def opened(paths, keep, say=lambda *_a: None):
    key = digest(paths); kept = []
    try:
        with open(keep) as f: kept = list(json.load(f)['sets'])
        d = next((dict(one) for one in kept if one['key'] == key), None)
        if d:
            del d['key']; cam, cubes = unpacked(d.pop('first')); return dict(d, cam=cam, cubes=cubes, others=[unpacked(o) for o in d['others']], X=np.array(d['X']).reshape(-1, 3), shown={int(i): c for i, c in d['shown'].items()})
    except (OSError, ValueError, KeyError, TypeError, AttributeError): pass
    s = solve(paths, say)
    if s and keep:
        os.makedirs(os.path.dirname(os.path.abspath(keep)), exist_ok=True); part = f'{keep}.{os.getpid()}'
        new = dict({k: s[k] for k in ('at', 'moved', 'down', 'shown', 'doubtful', 'together')}, key=key, first=packed(s['cam'], s['cubes']), others=[packed(*o) for o in s['others']], X=s['X'].round(1).tolist())
        with open(part, 'w') as f: json.dump(dict(sets=[new, *(one for one in kept if isinstance(one, dict) and one.get('key') != key)][:SETS]), f)
        os.replace(part, keep)
    return s

def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument('photos', nargs='+'); a.add_argument('--keep', default=''); a = a.parse_args(); say = lambda d: print(json.dumps(d, ensure_ascii=False), flush=True)
    s = opened(a.photos, a.keep, lambda step, share: say(dict(step=step, share=share)))
    if not s: say(dict(photos=[], sizes=[], moved=[], doubtful=[], cubes={}, surface=None)); return
    scene = Scene(a.photos, **s); say(scene.about()); cv2.setNumThreads(1)
    for line in sys.stdin:
        try:
            q = json.loads(line); say(scene.find(q['find'][0], q['find'][1:], q.get('on')) if 'find' in q else scene.grid(*q['grid']) if 'grid' in q else scene.measure(q['measure'], q['ends']))
        except (ValueError, KeyError, IndexError, TypeError, np.linalg.LinAlgError) as e: say(dict(error=f'{type(e).__name__}: {e}'))

if __name__ == '__main__': main()
