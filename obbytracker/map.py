"""The map: turns what was learned about a tower into a shape you can look at and a list of its jumps, with your fails on them.

The way you walked comes from your own keys and camera turns (16 studs a second, in the direction you pressed), and where nobody pressed
anything from the learned pictures, see shaft.py. Nothing on the screen says how high you are, so every floor of a tower is taken as equally high."""
import bisect, glob, os, threading
import cv2, numpy as np
from . import brain, guess, shaft
from .guess import HZ, W, A, S as BACK, D, SPACE
from .vision import _near, similarity

CELL = .2               # seconds of route per step
SPEED = 16.0            # studs a second
FOCAL = 540 / np.tan(np.radians(35)) / 2; MID = 410, 225; TILTS = np.radians([-80, -65, -45, -20])      # of the learned 740x375 views, and how far down you could be looking
HOP = .6                # jump to jump while space is held
AHEAD = .45             # a jump starts this long before its take-off
PIECE = 2.5             # seconds per piece where no keys are known
_shape = {}; _done = {}; _turns = {}; _looks = {}; _busy = threading.Lock()


# -- what you pressed
def pieces(m, K):
    """Cuts a recording into stretches of climbing without a fall -> [(times, positions)]"""
    out, a = [], 0; T, Q = K[:, 0], K[:, 1]; top = -1e9
    for i in range(len(Q) + 1):
        if i < len(Q) and (i == a or Q[i] >= top - 1.2 and T[i] - T[i - 1] < 2.5 and Q[i] - Q[i - 1] < 1 + 2.2 * (T[i] - T[i - 1])): top = max(top, Q[i]) if i > a else Q[i]; continue
        j = a + int(np.argmax(Q[a:i])) + 1           # what comes after the highest spot is the fall
        if j - a >= 3 and Q[j - 1] - Q[a:j].min() > .5: out.append((T[a:j], Q[a:j]))
        a = i; top = Q[i] if i < len(Q) else 0
    return out


def takeoffs(m):
    """When you jumped. Holding space jumps again every time you land"""
    k = m.k[:, SPACE]; out = []; e = np.flatnonzero(np.diff(np.concatenate([[0], k.astype(np.int8), [0]])))
    for a, b in zip(e[::2], e[1::2]):
        for i in range(a, max(a + 1, b - int(.15 * HZ)), int(HOP * HZ)):
            t = m.t0 + i / HZ
            if not out or t - out[-1] > .4: out.append(t)         # sooner than that you're still in the air
    return np.array(out)


class Pass:
    """One stretch of climbing: how you moved and turned on every step of the route"""

    def __init__(self, m, T, Q, jumps):
        self.a, self.b, self.keys = float(Q.min()), float(Q.max()), m.seen; self.m, self.T = m, T
        self.late = np.minimum.accumulate(Q[::-1])[::-1] + np.arange(len(Q)) * 1e-7        # the last time you were at each spot, so going back and waiting drop out
        j = jumps[(jumps >= T[0]) & (jumps <= T[-1] + .3)] if m.seen else np.zeros(0); self.jumps = np.interp(j, T, Q)

    def steps(self, c):
        """c: step numbers -> (degrees turned, studs along x and y seen from how you looked at the start of each step)"""
        m = self.m; y = np.concatenate([[0], np.cumsum(m.y)]); at = lambda p: np.clip(((np.interp(p, self.late, self.T) - m.t0) * HZ).astype(int), 0, len(m.y)); I, J = at(c * CELL), at((c + 1) * CELL)
        turn = y[J] - y[I]
        if not m.seen: return turn, None
        k = m.k.astype(float); f, l = k[:, W] - k[:, BACK], k[:, A] - k[:, D]; n = np.maximum(1, np.hypot(f, l)); h = np.radians(y[:-1]); s = SPEED / HZ / n
        X, Y = (np.concatenate([[0], np.cumsum(v)]) for v in (s * (f * np.cos(h) - l * np.sin(h)), s * (f * np.sin(h) + l * np.cos(h))))
        dx, dy, h = X[J] - X[I], Y[J] - Y[I], np.radians(y[I]); x, y = dx * np.cos(h) + dy * np.sin(h), dy * np.cos(h) - dx * np.sin(h)
        r = np.hypot(x, y); q = np.minimum(1, 1.25 * SPEED * CELL / np.maximum(r, 1e-6)); return turn, (x * q, y * q)      # pushing against a wall or trying twice isn't distance


def passes(root, ids):
    lib = brain.Library(root); out = []
    for i in ids:
        for m, K in lib.run(i):
            if len(K) < 3 or not len(m.y): continue
            K = K[(K[:, 0] >= m.t0) & (K[:, 0] <= m.t0 + len(m.y) / HZ)]; J = takeoffs(m) if m.seen else None
            if len(K) >= 3: out += [Pass(m, T, Q, J) for T, Q in pieces(m, K)]
    return out


# -- what the pictures say
def seen_turn(a, b):
    """How far the camera turned between two learned views -> (degrees, left is plus, how many details agree)"""
    if min(len(a.des), len(b.des)) < 20: return 0., 0
    near, i = _near(a.des[::3], b.des); q = np.flatnonzero(near < 50)
    if len(q) < 8: return 0., 0
    q = q[_near(b.des[i[q]], a.des)[1] == 3 * q]; A, B = (((p - MID) / (FOCAL, -FOCAL)) for p in (a.pts[3 * q], b.pts[i[q]])); best = 0., 0
    if len(q) < 5: return best
    def way(p, t): f, u = np.cos(t) - p[:, 1] * np.sin(t), np.sin(t) + p[:, 1] * np.cos(t); return np.degrees(np.arctan2(p[:, 0], f)), np.arctan2(u, np.hypot(p[:, 0], f))
    for t in TILTS:                                      # looking straight down, turning spins the picture. Looking ahead, it slides. Whatever most details agree on
        (x, u), (x2, u2) = way(A, t), way(B, t); d, e, w = x2 - x, np.degrees(u2 - u), np.cos((u + u2) / 2); near = (np.abs((d[:, None] - d + 180) % 360 - 180) * w < 4) & (np.abs(e[:, None] - e) < 6); n = near.sum(1); k = int(n.argmax())
        if n[k] > best[1]: z = near[k]; best = float((d[k] + np.average((d[z] - d[k] + 180) % 360 - 180, weights=w[z]) + 180) % 360 - 180), int(n[k])
    return best


def smooth(x, s):
    """Gaussian average over s steps, also right up to the ends"""
    r = int(3 * s); g = np.exp(-.5 * (np.arange(-r, r + 1) / s) ** 2); n = len(x); return np.stack([np.convolve(v, g)[r:r + n] for v in np.atleast_2d(x.T)], -1) / np.convolve(np.ones(n), g)[r:r + n, None]


# -- the shape and the jumps. Only depends on the learned views, the recordings and the floors
def shape(V, P, starts, known_turns, read=False):
    """V: [(position, Feat, picture or nothing)] in order, P: passes -> dict(L, turn, move and src per step, jumps = [a, b, at, sure])"""
    L = max(V[-1][0], .5); n = int(np.ceil(L / CELL)) + 1; c = np.arange(n); turn = np.zeros(n); move = np.zeros((n, 2)); src = np.zeros(n, int)       # 0 nothing, 1 turns only, 2 keys too
    for lvl, Q in ((2, [p for p in P if p.keys]), (1, [p for p in P if not p.keys])):
        i = 0
        while i < n:                                     # the pass that gets furthest from here, so it's pieced together as little as possible
            x = i * CELL; p = max((p for p in Q if p.a <= x + .05 and p.b - .4 >= x + CELL), key=lambda p: p.b, default=None)
            if p is None: i += 1; continue
            j = min(n, int((p.b - .4) / CELL)); q = c[i:max(j, i + 1)]; q = q[src[q] == 0]; t, xy = p.steps(q); turn[q] = t; src[q] = lvl; i = max(j, i + 1)
            if xy: move[q] = np.stack(xy, 1)
    full = src == 2; pace = float(np.clip(np.hypot(*move[full].T).mean(), 1.6, 2.8)) if full.sum() > 50 else 2.2; move[~full] = pace, 0
    if (src == 0).any() and not read:                    # no recording, and the pictures haven't been looked at closely yet: roughly line them up
        G = []
        for p, f, _ in V:
            if src[min(n - 1, int(p / CELL))] == 0 and (not G or p - G[-1][0] >= .24): G.append((p, f))
        for (p, f), (q, g) in zip(G, G[1:]):
            if q - p > 1.5: continue
            k = f.des[:3].tobytes() + g.des[:3].tobytes(); r = known_turns.get(k)
            if r is None: r = known_turns[k] = seen_turn(f, g)
            i, j = int(p / CELL), max(int(p / CELL) + 1, int(q / CELL)); z = c[i:min(j, n)]; z = z[src[z] == 0]
            if len(z): turn[z] += r[0] * r[1] / (r[1] + 8) / len(z)
    return dict(L=L, turn=turn, move=move, src=src, jumps=jumps(L, P, src, starts))


def jumps(L, P, src, starts):
    """Where the take-offs are. With several tries at a spot, a take-off is where most of them jumped"""
    Q = [p for p in P if p.keys]; x = np.arange(0, L + .05, .05); score = np.zeros(len(x)); cov = np.zeros(len(x)); near = int(.5 / .05)
    for p in Q:
        cov[int(max(0, p.a) / .05):int(max(0, p.b) / .05) + 1] += 1; one = np.zeros(len(x))
        for j in p.jumps:
            i = int(round(j / .05)); a, b = max(0, i - near), min(len(x), i + near + 1)
            if b > a: one[a:b] = np.maximum(one[a:b], np.exp(-.5 * ((x[a:b] - j) / .17) ** 2))
        score += one
    s = np.where(cov > 0, score / np.maximum(1, cov), 0); T = []
    for i in np.argsort(-s, kind="stable"):
        if s[i] < .42: break
        if all(abs(x[i] - t) >= .6 for t in T): T.append(float(x[i]))
    T.sort(); edge = [0.0] + [s for s in starts if .3 < s < L - .3] + [L]; out = []
    keyed = lambda a, b: src[int(a / CELL):int(b / CELL) + 1].min(initial=2) == 2
    for a, b in zip(edge, edge[1:]):
        t = [v for v in T if a - .1 <= v < b - .25]; cut = []       # (start, take-off or None)
        for v in t:
            s = max(a, v - AHEAD, cut[-1][1] + .2 if cut else a)
            cut.append((s, max(a, v)))
        if not cut or cut[0][0] - a > .8: cut.insert(0, (a, None))
        else: cut[0] = (a, cut[0][1])
        for (s, v), e in zip(cut, [q[0] for q in cut[1:]] + [b]):
            first = e
            if v is not None:                            # a jump, and maybe a stretch after it where nothing is known or you only walked
                first = min(e, v + 1.6)
                if e - first < (2.6 if keyed(first, e) else 1.2): first = e
                out.append([s, first, v, True])
            else: first = s
            if e - first > .01:
                k = max(1, int((e - first) / PIECE + .5)); d = (e - first) / k; out += [[first + d * i, first + d * (i + 1), first + d * i + min(AHEAD, d / 2), False] for i in range(k)]
    return out


def path(G, V, floors, count, tower, links):
    """floors: [(start, number)] of a tower, count: how many it has -> (the way you go, the walls around it or None)"""
    L = G["L"]; marks = []
    if tower:
        T = shaft.TALL; F = [(a, n) for a, n in floors if a < L - .3] or [(0.0, 1)]; marks = [(max(0.0, a), (n - 1) * T) for a, n in F]; a, n = F[-1]
        if n >= count: end = n * T
        else: one = a / (n - 1) if n > 1 else 60.0; end = (n - 1 + min(count - n + 1, max(.1, (L - a) / one))) * T      # not all of it is marked: as if the rest went as fast
        marks = sorted({max(0.0, a): h for a, h in marks}.items()); marks = [(0.0, 0.0)] * (marks[0][0] > .3) + marks + [(L, end)]
    P, W = shaft.solve(L, G, V, marks, tower, links, CELL, [a for a, _ in floors]); i = np.arange(0, int(L / .2) + 2) * .2; i = np.append(i[i < L - .05], L); p = np.stack([np.interp(i, P, W[:, k]) for k in range(3)], 1); p = smooth(p, 1.5)
    if tower: p[:, :2] = np.clip(p[:, :2], -shaft.HALF, shaft.HALF)
    o = p[0].copy(); p = p - o; k = np.arange(0, len(i), 2); k = k if k[-1] == len(i) - 1 else np.append(k, len(i) - 1); frame = None
    if tower: w = shaft.HALF + 1.5; lo = np.array([marks[0][1]] + [h for _, h in marks[1:]]) - o[2]; frame = {**{n: round(float(v), 1) for n, v in zip(("x0", "z0", "x1", "z1"), (-w - o[0], -w - o[1], w - o[0], w - o[1]))}, "floors": [[round(float(a), 1) + 0.0, round(float(b), 1)] for a, b in zip(lo, lo[1:])]}
    return [[round(float(i[j]), 2), *(round(float(v), 1) + 0.0 for v in p[j])] for j in k], frame


def spans(ok, L):
    e = np.flatnonzero(np.diff(np.concatenate([[0], ok.astype(np.int8), [0]]))); return [[round(float(a * CELL), 1), round(float(min(b * CELL, L)), 1)] for a, b in zip(e[::2], e[1::2]) if b - a >= 5]


# -- what looks wrong
def odd(V, starts, called, short=3.5):
    """Holes, thin spots, missing climbing and the same place twice. Turning round quickly looks a lot like a hole, so only clear cases are said"""
    P = np.array([v[0] for v in V]); out = []; add = lambda a, b, kind, text: out.append(dict(a=round(float(a), 1), b=round(float(b), 1), kind=kind, text=text))
    for i in np.flatnonzero(np.diff(np.append(0, P)) > 2): a = P[i - 1] if i else 0; add(a, P[i], "hole", f"Nothing learned for {P[i] - a:.0f} seconds here.")
    n = np.histogram(P, np.arange(0, P[-1] + 1, 1))[0]; few = np.array([n[i:i + 4].sum() for i in range(len(n) - 3)])      # normally there are 20 in four seconds
    i = 0
    while i < len(few):
        if few[i] >= 7: i += 1; continue
        j = i
        while j + 1 < len(few) and few[j + 1] < 7: j += 1
        if not any(o["a"] < j + 4 and o["b"] > i for o in out): add(i, min(j + 4, P[-1]), "thin", "Only a few pictures learned here, so it can lose you.")
        i = j + 1
    for a, b in zip(starts, starts[1:]):  # a floor that's over right away was never climbed
        if b - a < short: add(a, b, "hole", f"{called(a + .01)} is only {b - a:.1f} seconds long. Most of it is missing.")
    X = [(v[0], h) for v in V if v[2] for h in [look(v[2]).tint] if h is not None]
    if X:                                                # all colors change at once, and it isn't where a floor starts
        Q = np.array([x[0] for x in X]); H = np.stack([x[1] for x in X]); last = -9
        for i in range(5, len(X) - 4):
            a, b = H[(Q < Q[i]) & (Q >= Q[i] - 4)], H[(Q >= Q[i]) & (Q < Q[i] + 4)]
            if min(len(a), len(b)) < 5 or (a @ b.T).max() > .15 or min((abs(Q[i] - s) for s in starts), default=9) < 3 or Q[i] - last < 5: continue
            last = Q[i]; add(Q[i - 1], Q[i], "hole", "Everything changes at once here. Some climbing could be missing.")
    k = np.arange(0, len(V), 1 + len(V) // 5000); T = np.stack([V[i][1].thumb for i in k]); Z = P[k]; hit = []
    for a in range(0, len(k), 400):                      # in parts, so it doesn't need a lot of memory
        M = T[a:a + 400] @ T.T; M[Z[None] - Z[a:a + 400, None] < 6] = 0; best = np.argpartition(M, -2, 1)[:, -2:] if len(k) > 2 else np.zeros((len(M), 0), int)
        hit += [(float(M[i, j]), float(Z[a + i]), float(Z[j]), int(k[a + i]), int(k[j])) for i in range(len(M)) for j in best[i] if M[i, j] > .5]
    hit = sorted(hit, reverse=True)[:400]; same = sorted((p, q) for _, p, q, i, j in hit if similarity(V[i][1], V[j][1]) >= 26); G = []
    for p, q in same:                                    # one place can look like another, several seconds in a row can't
        g = next((g for g in G if 0 <= p - g[-1][0] < 3 and abs((q - p) - (g[-1][1] - g[-1][0])) < 1), None)
        if g: g.append((p, q))
        else: G.append([(p, q)])
    for g in G:
        if len(g) >= 6 and g[-1][0] - g[0][0] >= 3: add(g[0][1], g[-1][1], "same", f"Looks the same as {called(g[0][0])}, {g[-1][0] - g[0][0]:.0f} seconds of it. It could be learned twice.")
    return out


# -- pictures you'd recognize
_y, _x = np.mgrid[0:61, 0:120]; _YOU = ((_x - 66.5) / 11.4) ** 2 + ((_y - 42.6) / 18.2) ** 2 < 1      # your character isn't the obby
_cell = (_y * 6 // 61 * 10 + _x * 10 // 120)[~_YOU]; _many = np.maximum(1, np.bincount(_cell, minlength=60)); _whole = _many > 60


def hues(v):
    """The same as tracker.tint, from a picture that's already open"""
    h = cv2.cvtColor(cv2.resize(v, (64, 36), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(int); ok = (h[:, 1] > 90) & (h[:, 2] > 45)
    if ok.mean() < .15: return None
    x = np.bincount(h[ok, 0] // 6, h[ok, 1] * h[ok, 2] / 65025., minlength=30); return x / max(1e-6, np.linalg.norm(x))


def small(v):
    """A learned picture at 120x61, only the part without buttons and text"""
    h, w = v.shape[:2]
    if h / w > .54: v = v[h * 22 // 270:h * 210 // 270, w * 35 // 480:w * 405 // 480]       # older ones are of the whole screen
    return cv2.resize(v, (120, 61), interpolation=cv2.INTER_AREA)


def shirt(v):
    """Blue to lavender, or pale pink in front of something red: avatars, also see-through ones. Some floors have that color too, so it only counts where the pictures around it don't"""
    h, s, v = cv2.split(cv2.cvtColor(v, cv2.COLOR_BGR2HSV)); return (h >= 114) & (v > 70) & (s > 22) & ((h <= 140) | (s < 125))


class Look:
    """How well a learned picture shows a place, and its colors"""
    __slots__ = ("good", "tiny", "you", "colors", "tint", "v")

    def __init__(self, jpg):
        v = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_REDUCED_COLOR_4); self.good, self.tiny, self.you, self.colors, self.tint, self.v = -9.0, None, 0.0, {}, None, None
        if v is None: return
        self.tint = hues(v); self.v = v = small(v)
        g = cv2.cvtColor(v, cv2.COLOR_BGR2GRAY).astype(np.float32); see = ~_YOU; x = g[see]; self.you = float(shirt(v)[see].mean())
        m = np.bincount(_cell, x, 60) / _many; dev = np.sqrt(np.maximum(0, np.bincount(_cell, x * x, 60) / _many - m * m)); full = float((dev > 7)[_whole].mean())      # how much of it has something in it
        edge = float(np.minimum(np.abs(cv2.Laplacian(g, cv2.CV_32F))[see], 40).mean()) / 12; q = v[see].astype(int) >> 5; flat = float(np.bincount((q[:, 0] << 6) + (q[:, 1] << 3) + q[:, 2]).max()) / len(x)
        dark = float((x < 22).mean()); self.good = 1.2 * full + .6 * min(1.0, edge) + .5 * min(1.0, float(x.std()) / 45) - 1.2 * max(0.0, flat - .35) - .8 * max(0.0, dark - .4)
        t = cv2.resize(v, (16, 8), interpolation=cv2.INTER_AREA).astype(np.float32).ravel(); t -= t.mean(); self.tiny = t / (np.linalg.norm(t) + 1e-6)

    def paint(self, jpg, you):
        """you: is the blue in it somebody's avatar? -> [main color, a second one that stands out from it], as hex. Worked out when it's needed"""
        if you in self.colors: return self.colors[you]
        v = self.v
        if v is None: v = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_REDUCED_COLOR_4); v = None if v is None else small(v)
        if v is None: return ["808080", "b0b0b0"]
        use = ~_YOU & ~shirt(v) if you else ~_YOU; v = v[use] if use.sum() > 500 else v[~_YOU]
        top = v.max(1); lit = top > max(40, .3 * np.percentile(top, 97)); v = v[lit] if lit.sum() > 300 else v      # the dark behind everything isn't a color
        L = cv2.cvtColor(v[:, None], cv2.COLOR_BGR2LAB)[:, 0].astype(np.float32) - np.float32([0, 128, 128]); k = ((L[:, 1:] + 128) // 12).astype(int); kx, ky = k.T; n = cv2.boxFilter(np.bincount(kx * 22 + ky, minlength=484).reshape(22, 22).astype(np.float32), -1, (3, 3), normalize=False, borderType=cv2.BORDER_CONSTANT)
        a, b = np.unravel_index(int(n.argmax()), n.shape); near = (abs(kx - a) <= 1) & (abs(ky - b) <= 1)       # the same paint in light and shadow
        def of(m): x = v[m]; t = x.max(1); return np.median(x[t >= np.percentile(t, 60)], 0)                 # how it looks where there's light on it
        one = of(near); rest = ~near & (np.hypot(*(L[:, 1:] - L[near][:, 1:].mean(0)).T) > 22)
        if rest.sum() > .04 * len(v): z = np.bincount((kx * 22 + ky)[rest], np.hypot(*L[rest][:, 1:].T) + 15, 484); i = int(z.argmax()); two = of(rest & (abs(kx - i // 22) <= 1) & (abs(ky - i % 22) <= 1))
        else: y = L[near, 0]; c = np.median(v[near & (L[:, 0] <= np.percentile(y, 20))], 0); two = c if one.max() - c.max() > 45 else one * .55      # all one color: its shadow
        self.colors[you] = ["".join(f"{int(round(c)):02x}" for c in x[::-1]) for x in (one, two)]; return self.colors[you]


def look(jpg):
    k = hash(jpg); x = _looks.get(k)
    if x is None:
        if len(_looks) > 8000: _looks.clear()
        x = _looks[k] = Look(jpg)
    return x


def shown(r):
    """Every picture you can ask for by its position -> [(position, picture)] in order. Left out: the ones another picture is shown for"""
    O = [(float(p), j) for p, j in zip(r.own.pos, r.own.jpgs) if j]; X = O + [(r.g2p(g), j) for g, j in zip(r.guide.pos, r.guide.jpgs) if j]; out = []
    if not X: return out
    P = np.array([p for p, _ in X]); n = len(O)
    for i, (p, j) in enumerate(X):
        q = round(p, 2)
        if q < 0: continue
        d = np.abs(P - q); k = int(d[:n].argmin()) if n else -1                  # the same choice as Route.picture
        if k < 0 or d[k] >= 1: k = int(d.argmin())
        if k == i: out.append((q, j))
    return sorted(out, key=lambda x: x[0])


def choose(J, X):
    """The picture that shows each jump best, and up to three that tell it apart: before, at and after the take-off -> [(position, positions, colors)]"""
    P = [p for p, _ in X]; K = [look(g) for _, g in X]; Y = [float(np.median([k.you for k in K[max(0, i - 24):i + 25]])) < .3 for i in range(len(K))]; out = []; last = None      # Y: is blue an avatar around here?
    for a, b, t, _ in J:
        i, j = bisect.bisect_left(P, round(a, 2)), bisect.bisect_left(P, round(b, 2) if b < J[-1][1] else 1e9)
        if not X: out.append((None, [], None)); continue
        if i == j: i = min(range(len(P)), key=lambda k: abs(P[k] - t)); j = i + 1       # no picture of its own
        C = [(*X[k], K[k], Y[k], t) for k in range(i, j)]; tell = lambda x, y: float(x.tiny @ y.tiny) if x.tiny is not None and y.tiny is not None else 0.0
        def fine(c): return c[2].good - 1.8 * c[2].you * c[3] - .25 * abs(c[0] - c[4])            # an avatar in the way hides the jump
        def worth(c): d = c[0] - t; return fine(c) + .8 * np.exp(-.5 * ((d + .15) / (.7 if d < -.15 else .4)) ** 2) - (1.5 * max(0.0, tell(c[2], last) - .6) if last else 0)
        best = max(C, key=worth); last = best[2]; keep = [best]
        for w in (t - .5, t, t + .7):                    # one from each part of the jump, if it looks any different
            if len(keep) == 3: break
            N = [c for c in C if abs(c[0] - w) < (.35 if w == t else .7) and all(tell(c[2], k[2]) < .9 and abs(c[0] - k[0]) >= .3 for k in keep)]
            if N and not any(abs(k[0] - w) < .25 for k in keep): keep.append(max(N, key=lambda c: fine(c) - .5 * abs(c[0] - w)))
        out.append((best[0], sorted(k[0] for k in keep), best[2].paint(best[1], best[3])))
    for k in K: k.v = None                               # not needed any more, and it's a lot
    return out


# -- everything together
def views(r):
    """Your own views, and the guide's from where yours end, in order"""
    e = r.own.end if len(r.own) else -1.0; V = list(zip(r.own.pos, r.own.feats, r.own.jpgs))
    if len(r.guide): V += [(p, f, j) for p, f, j in ((r.g2p(g), f, j) for g, f, j in zip(r.guide.pos, r.guide.feats, r.guide.jpgs)) if p > e]
    return [(max(0.0, float(p)), f, j) for p, f, j in sorted(V, key=lambda v: v[0])]      # the start platform is a bit below 0 and belongs to the first jump


def made(S, tid, fails, at, where):
    """How often you got to each jump and how often past it. A climb starts at the bottom or wherever a fall left you"""
    n = len(at); got, past = np.zeros(n, int), np.zeros(n, int); by = {}
    for f in fails: by.setdefault(f["run"], []).append(f)
    def climb(lo, j, fell):
        i = min(j, bisect.bisect_left(at, lo - .3)) if lo > .5 else 0; got[i:j + 1] += 1; past[i:j if fell != "won" else n] += 1
    for r in S.db["runs"].values():
        if r["tower"] != tid: continue
        lo = 0.0; F = sorted(by.get(r["id"], []), key=lambda f: f["t"])
        for f in F: climb(lo, where[f["id"]], "fell"); lo = f["to"]
        top = (F[-1].get("later") or 0) if F else r["best"]
        if F and F[-1]["ended"]: continue
        if r["end"] == "win" and top > .9 * at[-1]: climb(lo, n - 1, "won")
        elif top > lo and top > .5: climb(lo, max(0, bisect.bisect_right(at, top) - 1), "left")
    return got, past


def count(xs):
    c = {}
    for x in xs: c[x] = c.get(x, 0) + 1
    return sorted(([k, v] for k, v in c.items()), key=lambda x: -x[1])


def build(S, tid, read=True):
    """read: may it start looking at pictures it hasn't seen yet, in its own program? The next call after that has the better path"""
    with S.lock:
        tw = S.db["towers"][tid]; r = S.route(tid); tiered = tw.get("game") == "tiered"; m = max(len(r.own), len(r.guide))
        F = sorted((f["start"], f["n"]) for f in tw["floors"] if f["start"] is not None); names = {n: S.stage(tw, n) for _, n in F}
        h = S.home(tid); G_ = S.group(tid)               # the way you move through it is the same in all that share the map
        ids = [x["id"] for x in S.db["runs"].values() if x["tower"] in G_] + sorted({x["prac"] for x in S.db["pruns"].values() if x["tower"] in G_})
        rec = tuple((p, os.path.getmtime(p)) for i in ids for e in ("_*.npz", ".json") for p in sorted(glob.glob(os.path.join(S.root, "moves", glob.escape(i) + e))) if ".tmp" not in p and os.path.exists(p))
        key = (id(r), len(r.own), len(r.guide), len(r.links), round(r.length, 2), tuple(F), rec, os.path.getmtime(shaft.name(S.root, h)) if os.path.exists(shaft.name(S.root, h)) else 0); was = _shape.get((S.root, h))
        if was and was[0][:-1] == key[:-1] and shaft.reading(h): key = was[0]      # halfway through the pictures isn't worth working it all out again
        full = (key, S.version); old = _done.get((S.root, tid))
        if old and old[0] == full: return old[1]
        V = views(r) if m else []; X = shown(r) if m else []; top = S.tops().get(tid); called = sorted((float(x["at"]), str(x["name"])) for x in tw.get("jump_names") or [] if x.get("at") is not None and x.get("name"))
    out = dict(tower=tid, top=top, floors=[], path=[], path_from=None, frame=None, reading=False, known=[], jumps=[], odd=[])
    starts = [s for s, _ in F]; num = lambda p: F[max(0, bisect.bisect_right(starts, p + 1e-6) - 1)][1] if F else 1
    if not V: out["floors"] = [dict(n=n, a=round(a, 1), b=round(b, 1)) for (a, n), b in zip(F, starts[1:])]; return out
    with _busy:                                          # two pages asking at once would do all of it twice
        have = _shape.get((S.root, h))
        if not have or have[0] != key:
            if len(_turns) > 40000: _turns.clear()
            links = shaft.load(S.root, h); C = [(p, shaft.mark(f)) for p, f, _ in V]; W_ = shaft.want(C, starts); new = sum(w not in links for w in W_); G = shape(V, passes(S.root, ids), starts, _turns, new < .5 * len(W_)); G["new"] = new; title = lambda p: names.get(num(p)) or f"Floor {num(p)}"
            G["path"], G["frame"] = path(G, C, F, len(tw["floors"]), not tiered, links); G["odd"] = odd(V, starts, title, 1 if tiered else 3.5); G["pics"] = choose(G["jumps"], X); G["r"] = r      # keeps the route, so its id can't be given to another one
            have = _shape[S.root, h] = (key, G)
    if read and have[1]["new"]: shaft.start(S, h, starts)
    G = have[1]; L = G["L"]; src = G["src"]
    with S.lock:
        old = S.version; fails = [f for f in S.fails_view() if f["tower"] == tid and not f["hidden"]]
        try: wrong = [dict(w) for w in S.wrong(tid) if w.get("like") is None or w["a"] < starts[-1] or len(F) == len(tw["floors"])]      # above the last mark it can't know which floor it is
        except Exception as e: print("map:", e); wrong = []      # a picture it can't read shouldn't cost you the map
        J = G["jumps"]; A = [j[0] for j in J]; where = {}
        for f in fails:
            p = max(f["pos"], next((s for s, n in F if n == f["floor"]), 0))       # right before a floor it already counts as on it
            where[f["id"]] = max(0, bisect.bisect_right(A, p + 1e-6) - 1)
        got, past = made(S, tid, fails, [j[2] for j in J], where)
    at = {}; [at.setdefault(where[f["id"]], []).append(f) for f in fails]; P = np.array([v[0] for v in V]); k = {}
    for i, (a, b, t, sure) in enumerate(J):
        H = at.get(i, []); n = num(a); k[n] = k.get(n, 0) + 1; w = max(H, key=lambda f: (f["weight"], f["pos"] - f["to"]), default=None); no = len(H)
        pic, pics, paint = G["pics"][i]; own = min(((abs(p - t), s) for p, s in called if (a <= p or not i) and (p < b or i + 1 == len(J))), default=(0, ""))[1]
        reasons = {f["id"]: brain.reasons(f) for f in H}
        out["jumps"].append(dict(i=i + 1, floor=n, k=k[n], a=round(a, 2), b=round(b, 2), at=round(t, 2), pic=round(t, 2) if pic is None else pic, pics=pics, colors=paint, sure=sure, name=next((f["spot_name"] for f in H if f["spot_name"]), own),
                                 fails=[f["id"] for f in H], worst=w["id"] if w else None, clips=[f["id"] for f in H if f.get("clip")], reasons=count(x for f in H for x in reasons[f["id"]]),
                                 guesses=count(f["guess"][0][0] for f in H if not reasons[f["id"]] and f.get("guess")), reached=max(int(got[i]), int(past[i]) + no), made=int(past[i]),
                                 views=int(np.searchsorted(P, b if i + 1 < len(J) else b + 1) - np.searchsorted(P, a))))
    out["floors"] = [dict(n=n, a=round(a, 1), b=round(b, 1)) for (a, n), b in zip(F, starts[1:] + [max(L, starts[-1] if F else 0)])]
    out["path"], out["frame"], out["reading"] = G["path"], G["frame"], G["new"] > 0; out["known"] = spans(src == 2, L); out["path_from"] = "moves" if (src == 2).mean() > .9 else "guess"
    for w in wrong:
        like = w.get("like"); n = w.get("floor")
        text = f"This is on {names.get(n, f'Floor {n}')} but it looks like {names.get(like, f'Floor {like}')}." if like else "A run matched this before you could have been here. Something learned here could be wrong."
        out["odd"].append(dict(a=round(w["a"], 1), b=round(w["b"], 1), kind="floor", text=text))
    out["odd"] = sorted(out["odd"] + G["odd"], key=lambda o: o["a"]); _done[S.root, tid] = ((key, old), out); return out
