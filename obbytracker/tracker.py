"""Turns what's on screen into: a learned route per tower, where you are on it, and every time you lost ground.

Route position is measured in seconds of clean climbing, so "fell 14" means 14 seconds of climbing has to be redone.
A tower can also have a guide: a full run by someone else. It's only used past the point your own runs have reached,
and it slides into place as your own runs reach further."""
import bisect, json, os, re
from .vision import Feat, Mode, Probe, similarity      # first: it keeps the maths to one thread
import cv2, numpy as np

SMALL, BIG = 1.2, 4.0   # a drop under BIG only counts if it also cost real time to get back
STILL, FALL = .97, 3.0  # views this alike mean you're standing still; how long a fall takes at most
REDO_S = 3.4            # seconds before you're back where you were. Netted jumps cost less than this
SURE = 22               # matching details needed to trust a match when learning
PER_BIN = 3             # views remembered per half second of route
PLAYED = 8, 3.0         # places and seconds of climbing it has to recognize before a fall can be a fail
ALONE = 10.0            # in an all jump, climbing this long without seeing anything from before means you aren't where it thinks
AFK = 10.0              # doing nothing for longer than this isn't playing
LOST = 6.0              # on ground it knows, nothing looks strange for this long unless you fell
PACE = 2.2, 8.0        # nobody gets up faster than this many seconds of climb per second, plus a bit
OFF_MAX = 600           # views remembered of places you only get to by falling


class Idle:
    """Times you weren't playing: no key down and the camera not moving, or Roblox not the window in front.
    Whether the camera moves is judged by details staying at exactly the same spot, so moving scenery and other players don't matter."""

    def __init__(self, t): self.last = self.t = t; self.spans = []; self.ref = self.mask = None; self.ref_t = t; self.odd = None; self.gone = None

    def same(self, f):
        r = self.ref
        if r is None: return True
        if min(len(r.pts), len(f.pts)) < 40: return float(r.thumb @ f.thumb) > .97      # hardly anything to go by
        if self.mask is None:
            m = np.zeros((377, 742), np.uint8); p = (r.pts + 1.5).astype(np.intp); m[p[:, 1], p[:, 0]] = 1; self.mask = cv2.dilate(m, np.ones((3, 3), np.uint8))
        p = (f.pts + 1.5).astype(np.intp); h = self.mask[p[:, 1], p[:, 0]] > 0; g = p[:, 1] // 94 * 4 + p[:, 0] // 186      # 16 parts of the picture
        n = np.bincount(g, minlength=16); k = np.bincount(g[h], minlength=16); u = n >= 8; k = np.sort(k[u] / n[u]); return len(k) > 0 and float(k[len(k) * 3 // 5]) > .42      # two in five have to stay put

    def look(self, t, f): self.ref, self.mask, self.ref_t, self.odd = f, None, t, None

    def end(self, t):
        if t - self.last > AFK: self.spans.append((self.last, t))

    def away(self, t): self.gone = t                    # tabbed out or minimized, also when there are no pictures

    def watching(self, t):
        """Spectating somebody isn't playing either"""
        if self.spans and self.spans[-1][1] == self.t == self.last: self.spans[-1] = (self.spans[-1][0], t)
        else: self.spans.append((self.last if t - self.last > AFK else min(self.t, t), t))
        self.t = self.last = t; self.ref = None

    def step(self, t, feat, go=None, away=False):
        """-> 0 playing, 1 tabbed out, 2 nothing has moved for a while"""
        was, self.t = self.t, t; gap = t - was > 2 and not (self.gone and self.gone > was)
        if go is not True or away:
            if self.same(feat):
                self.odd = None
                if self.ref is None or t - self.ref_t > 30: self.look(t, feat)           # slow changes in the light are fine, creeping up a wall isn't
            elif away: self.look(t, feat)               # carried along by something, but not by you
            elif self.odd is None and not gap: self.odd = t      # a single odd picture is nothing
            else: self.end(was if gap else self.odd); self.last = t; self.look(t, feat)
            if away: self.gone = t; return 1
            return 2 if t - self.last > 2 else 0
        self.end(was if gap else t); self.last = t; self.look(t, feat); return 0

    def all(self, t=None):
        """-> [(from, to)], with the one that's still going on"""
        t = self.t if t is None else t; return self.spans + ([(self.last, t)] if t - self.last > AFK else [])


def spans(xs, off=0.0, end=1e9):
    """Stretches as run times: in order, joined where they touch, nothing past the end -> ([[from, to]], seconds)"""
    out = []
    for a, b in sorted((max(0.0, a - off), min(end, b - off)) for a, b in xs):
        if out and a - out[-1][1] < 1: out[-1][1] = max(out[-1][1], b)
        elif b > a: out.append([a, b])
    out = [[round(a, 1), round(b, 1)] for a, b in out if b - a > AFK - .5]; return out, round(min(end, sum(b - a for a, b in out)), 1)


def tint(jpg):
    """Which colors a picture is made of. Floors mostly have their own color, so it tells floors apart even in a spot nobody has seen"""
    v = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_REDUCED_COLOR_4) if jpg else None
    if v is None: return None
    h = cv2.cvtColor(cv2.resize(v, (64, 36), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(int); ok = (h[:, 1] > 90) & (h[:, 2] > 45)
    if ok.mean() < .15: return None                      # too grey or dark to tell
    x = np.bincount(h[ok, 0] // 6, h[ok, 1] * h[ok, 2] / 65025., minlength=30); return x / max(1e-6, np.linalg.norm(x))


def lab(b): return cv2.cvtColor(np.asarray(b, np.uint8).reshape(-1, 1, 3), cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32) * (.35 * 100 / 255, 1, 1)


def floor_lab(hexes):
    """The game's own colors of a tower's floors, ready for comparing. None if they aren't all known"""
    return lab([[int(h[i:i + 2], 16) for i in (4, 2, 0)] for h in hexes]) if hexes and all(re.fullmatch("[0-9a-fA-F]{6}", h or "") for h in hexes) else None


def differ(a, b):
    """Two floors: is a really another color than b, not the same one in more or less light?"""
    a, b = a[1:] - 128, b[1:] - 128; x, y = np.hypot(*a), np.hypot(*b); return x > 12 and np.hypot(*(a - b)) > 12 and (y < .55 * x or float(a @ b) < .9 * x * y)


def shares(jpg, F):
    """How much of a picture is in the color of each floor"""
    v = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_REDUCED_COLOR_8) if jpg else None
    return None if v is None else (((lab(v)[:, None] - F[None]) ** 2).sum(2) < 121).mean(0)


class Views:
    def __init__(self):
        self.pos, self.feats, self.jpgs, self._T = [], [], [], None

    def __len__(self): return len(self.pos)

    @property
    def end(self): return float(self.arrays()[1].max()) if self.pos else 0.0

    def put(self, pos, feat, jpg=b""):
        self.pos.append(float(pos)); self.feats.append(feat); self.jpgs.append(jpg)

    def arrays(self):
        """Overviews and positions as arrays. They grow in steps, so adding a view stays cheap."""
        n = len(self.pos); T = self._T
        if T is None or not isinstance(T, tuple):
            T = self._T = (np.empty((max(256, n * 5 // 4), 512), np.float32), np.empty(max(256, n * 5 // 4)), [0])
        if len(T[0]) < n:
            A, P = np.empty((n * 3 // 2, 512), np.float32), np.empty(n * 3 // 2); h = T[2][0]
            A[:h], P[:h] = T[0][:h], T[1][:h]; T = self._T = (A, P, [h])
        for i in range(T[2][0], n):
            T[0][i] = self.feats[i].thumb; T[1][i] = self.pos[i]
        T[2][0] = n
        return T[0][:n], T[1][:n]

    def __getstate__(self): return dict(pos=self.pos, feats=self.feats, jpgs=self.jpgs, _T=None)

    def pick(self, probe, cand, enough=40):
        """Best match among candidates, likeliest first. Looks at a few at a time and stops at a sure one. -> (index, strength)"""
        best, bi = 0, None
        for a in range(0, len(cand), 4):
            h = [(probe.hint(self.feats[i]), int(i)) for i in cand[a:a + 4]]
            for n, i in sorted((x for x in h if x[0]), reverse=True)[:3]:
                s = probe.compare(self.feats[i])
                if s > best:
                    best, bi = s, i
                    if s >= enough: return bi, best
            if best >= SURE: break
        return bi, best

    def find(self, feat, near=None, k=10, lo=-1e9, hi=1e9, upto=None):
        """-> (index, strength)"""
        if not self.pos: return None, 0
        p = feat if isinstance(feat, Probe) else Probe(feat); T, P = self.arrays()
        if upto is not None: T, P = T[:upto], P[:upto]
        ok = np.flatnonzero((P >= lo) & (P <= hi)) if lo > -1e9 or hi < 1e9 else None
        if ok is not None and not len(ok): return None, 0
        s = T @ p.f.thumb
        if near is not None:                             # most of the time you're right next to where you just were
            idx = np.flatnonzero(np.abs(P - near) < 2)
            if ok is not None: idx = np.intersect1d(idx, ok)
            close = idx[np.argsort(-s[idx])][:4]
            i, n = self.pick(p, close)
            if n >= 30: return i, n
        else: i, n, close = None, 0, ()
        if ok is not None: s2 = s[ok]
        else: s2 = s
        c = np.argpartition(-s2, k)[:k] if len(s2) > k else np.arange(len(s2)); c = c[np.argsort(-s2[c])]
        if ok is not None: c = ok[c]
        j, m = self.pick(p, [x for x in c if x not in close])
        return (j, m) if m > n else (i, n)

    def pack(self, p):
        off = np.cumsum([0] + [len(f.des) for f in self.feats]); jo = np.cumsum([0] + [len(j) for j in self.jpgs])
        cat = lambda xs, e: np.concatenate(xs) if xs else e
        return {p + "pos": np.array(self.pos), p + "off": off, p + "joff": jo,
                p + "pts": cat([f.pts for f in self.feats], np.zeros((0, 2), np.float32)), p + "des": cat([f.des for f in self.feats], np.zeros((0, 32), np.uint8)),
                p + "thumb": np.stack([f.thumb for f in self.feats]) if self.feats else np.zeros((0, 512), np.float32), p + "jpg": np.frombuffer(b"".join(self.jpgs), np.uint8)}

    @classmethod
    def unpack(cls, d, p):
        v = cls()
        if p + "pos" not in d: return v
        o, jo, blob = d[p + "off"], d[p + "joff"], d[p + "jpg"].tobytes()
        for i, q in enumerate(d[p + "pos"]):
            v.put(q, Feat(d[p + "pts"][o[i]:o[i + 1]], d[p + "des"][o[i]:o[i + 1]], d[p + "thumb"][i]), blob[jo[i]:jo[i + 1]])
        return v

    def copy(self):
        v = Views(); v.pos, v.feats, v.jpgs = list(self.pos), list(self.feats), list(self.jpgs)
        v._T = tuple(x.copy() if isinstance(x, np.ndarray) else list(x) for x in self._T) if isinstance(self._T, tuple) else None; return v


def chain(pairs):
    """Longest run of (a, b) pairs that move forward in both."""
    tail = []
    for a, b in sorted(pairs):
        x = bisect.bisect_right([t[0] for t in tail], b); tail[x:x + 1] = [(b, a, tail[x - 1] if x else None)]
    out, n = [], tail[-1] if tail else None
    while n: out.append((n[1], n[0])); n = n[2]
    return out[::-1]


class Route:
    def __init__(self):
        self.own, self.guide, self.links = Views(), Views(), []   # links: (guide time, own position)
        self.trial = []                                  # new ground from the last few runs. It only counts once another run climbs the same way
        self.off = Views()                               # places beside the route you fell to, by seconds since the fall
        self._map = None; self._tints = None

    def tints(self, starts):
        """[the usual colors of each floor, or None]"""
        key = (tuple(starts), len(self.own) // 200)
        if not self._tints or self._tints[0] != key:
            P = [(p, j) for p, j in zip(self.own.pos, self.own.jpgs) if j]; far = max((p for p, _ in P), default=0); P += [(q, j) for q, j in ((self.g2p(p), j) for p, j in zip(self.guide.pos, self.guide.jpgs) if j) if q > far]; out = []
            for a, b in zip(starts, list(starts[1:]) + [1e9]):
                x = [j for p, j in P if a + 1 <= p < b - 1]; h = [h for h in (tint(j) for j in x[::max(1, len(x) // 14)]) if h is not None]
                m = np.mean(h, axis=0) if len(h) >= 3 else None; out.append(None if m is None else m / max(1e-6, np.linalg.norm(m)))
            self._tints = (key, out)
        return self._tints[1]

    def mixed(self, starts, F):
        """Parts that are saved on one floor but show the color of a lower one. That happens when a fall was taken for new ground.
        starts: where each floor starts, F: floor_lab. -> [dict(a, b, floor, like)]"""
        other = [[differ(a, b) for b in F] for a in F] if F is not None else []
        n = min(len(starts), len(F)) if F is not None else 0; S = sorted((p, j) for p, j in zip(self.own.pos, self.own.jpgs) if j); out, L = [], []
        if n < 2: return []
        for p, j in S:
            k = bisect.bisect_right(starts[:n], p) - 1; lo = [i for i in range(k) if other[i][k]]
            if k < 1 or min(abs(p - x) for x in starts[:n]) < 2: continue
            s = shares(j, F) if lo else None; i = max(lo, key=lambda i: s[i]) if s is not None else None
            L.append((p, k, i if i is not None and s[i] > .12 and s[i] > 4 * max(s[k:k + 2]) else None))
        a = 0
        while a < len(L):                                # one odd view is nothing, most of several seconds is
            if L[a][2] is None: a += 1; continue
            b, hit, i = a, 1, a + 1
            while i < len(L) and L[i][0] - L[b][0] < 4 and L[i][1] == L[a][1]:
                if L[i][2] is not None: hit += 1; b = i
                i += 1
            if hit >= 5 and hit >= .4 * (b - a + 1): like = [x[2] for x in L[a:b + 1] if x[2] is not None]; out.append(dict(a=round(L[a][0], 1), b=round(L[b][0], 1), floor=L[a][1] + 1, like=max(set(like), key=like.count) + 1))
            a = b + 1
        return out

    def second_look(self, before):
        """self: what one more run made of the route `before`. New ground at the top only stays when an earlier run climbed the same way, because one
        fall to a spot nobody has seen looks just like new ground. -> how far up new ground was believed"""
        end = before.own.end; o = self.own; new = Views(); own = Views()
        for p, f, j in zip(o.pos, o.feats, o.jpgs): (new if p > end + .05 else own).put(p, f, j)
        if not len(new): return end
        top = end
        for v in before.trial:
            C = [(p, v.pos[i]) for p, f in zip(new.pos, new.feats) for i, s in [v.find(f, None, 8)] if i is not None and s >= SURE]
            C = [c for c in chain(C) if abs(c[0] - c[1]) <= 2 + .3 * (c[0] - end)]; n = 0
            for k, (p, _) in enumerate(C):               # it has to carry on from the end without a big hole
                if p - (C[k - 1][0] if k else end) > 8: break
                n = k + 1
            if n >= 6 and C[n - 1][0] - C[0][0] >= 1.5: top = max(top, C[n - 1][0])
        rest = Views()
        for p, f, j in zip(new.pos, new.feats, new.jpgs): (own if p <= top else rest).put(p, f, j)
        self.own = own; self._tints = None; self.trial = ([] if top > end else before.trial[-2:]) + ([rest] if len(rest) >= 8 else []); return top

    def onto(self, new):
        """Where places on this route are on a newer one of the same tower -> function, None if they have too little in common"""
        o = self.own; C = chain([(o.pos[i], new.own.pos[k]) for i in range(0, len(o), max(1, len(o) // 700)) for k, s in [new.own.find(o.feats[i], None, 12)] if k is not None and s >= SURE])
        if len(C) < 12 or C[-1][0] - C[0][0] < 5: return None
        A, B = np.array(C, float).T
        return lambda p: float(max(0, B[0] - (A[0] - p)) if p <= A[0] else B[-1] + p - A[-1] if p >= A[-1] else np.interp(p, A, B))

    @property
    def length(self): return max(self.own.end, self.g2p(self.guide.end) if len(self.guide) else 0)

    def _lines(self):
        if self._map is None:
            c = chain(self.links); self._map = (np.array([x[0] for x in c]), np.array([x[1] for x in c]))
        return self._map

    def g2p(self, g):
        G, P = self._lines()
        if not len(G): return float(g - (self.guide.pos[0] if len(self.guide) else 0))
        if g <= G[0]: return float(max(0, P[0] - (G[0] - g)))
        return float(P[-1] + g - G[-1]) if g >= G[-1] else float(np.interp(g, G, P))

    def p2g(self, p):
        G, P = self._lines()
        if not len(G): return float(p + (self.guide.pos[0] if len(self.guide) else 0))
        if p <= P[0]: return float(G[0] - (P[0] - p))
        return float(G[-1] + p - P[-1]) if p >= P[-1] else float(np.interp(p, P, G))

    def add(self, pos, feat, jpg):
        o = self.own; d = np.abs(o.arrays()[1] - pos)
        if jpg and any(o.jpgs[i] for i in np.flatnonzero(d < .5)): jpg = b""       # one picture per half second is plenty
        if (d < .25).sum() < PER_BIN: o.put(pos, feat, jpg)
        elif jpg: o.jpgs[int(d.argmin())] = jpg

    def locate(self, feat, near=None):
        """-> (position, strength) or (None, 0)"""
        p = feat if isinstance(feat, Probe) else Probe(feat)
        i, s = self.own.find(p, near)
        if i is not None: return self.own.pos[i], s
        if len(self.guide) and (near is None or near > self.own.end - 12):   # far below the end, the guide has nothing to add
            i, s = self.guide.find(p, None if near is None else self.p2g(near), 10, lo=self.p2g(self.own.end - 3))
            if i is not None and s >= 18: return self.g2p(self.guide.pos[i]), s
        return None, 0

    def stray(self, xs):
        """Remember views of a place you only got to by falling. xs: [(seconds since the fall, view)]"""
        o = self.off
        for d, f in xs:
            if len(f.des) >= 60 and o.find(f, None, 6)[1] < 40: o.put(d, f)
        n = len(o) - OFF_MAX
        if n > 0: self.off = v = Views(); [v.put(p, f) for p, f in zip(o.pos[n:], o.feats[n:])]

    def picture(self, pos):
        """Closest picture, from your own runs or the guide."""
        c = [(abs(p - pos), j) for p, j in zip(self.own.pos, self.own.jpgs) if j]
        own = min(c, key=lambda x: x[0], default=None)
        if own and own[0] < 1: return own[1]
        c += [(abs(self.g2p(g) - pos), j) for g, j in zip(self.guide.pos, self.guide.jpgs) if j]
        return min(c, key=lambda x: x[0], default=(0, b""))[1]

    def copy(self):
        r = Route(); r.own, r.guide, r.links, r.off = self.own.copy(), self.guide, list(self.links), self.off.copy(); r.trial = list(self.trial); return r

    def save(self, path):
        tmp = str(path) + ".tmp.npz"
        np.savez(tmp, links=np.array(self.links).reshape(-1, 2), **self.own.pack(""), **self.off.pack("o_"), **{k: x for i, v in enumerate(self.trial) for k, x in v.pack(f"t{i}_").items()}); os.replace(tmp, path)
        g = str(path)[:-4] + ".guide.npz"     # big and never changes, so it's written once
        if len(self.guide) and not os.path.exists(g): np.savez(tmp, **self.guide.pack("")); os.replace(tmp, g)

    @classmethod
    def load(cls, path):
        with np.load(path) as z: d = {k: z[k] for k in z.files}
        r = cls(); r.own = Views.unpack(d, ""); r.off = Views.unpack(d, "o_"); r.trial = [Views.unpack(d, f"t{i}_") for i in range(3) if f"t{i}_pos" in d]; g = str(path)[:-4] + ".guide.npz"
        if os.path.exists(g):
            with np.load(g) as z: r.guide = Views.unpack({k: z[k] for k in z.files}, "")
        r.links = [tuple(map(float, x)) for x in d.get("links", [])]
        return r


# ---- splitting a recording into runs ------------------------------------
def split_runs(frames):
    """-> list of runs {i0,i1,end:'reset'|'left'|'cut'|'practice', off} using the on-screen timer. Practice and all jump mode are left out."""
    runs, cur, last = [], None, None
    def close(i, why):
        nonlocal cur
        if cur and i - cur["i0"] >= 5: runs.append(dict(cur, i1=i, end=why))
        cur = None
    mode = Mode()
    for i, f in enumerate(frames):
        v = f["timer"]
        if mode.step(f.get("blue")):
            if cur: close(max(cur["i0"], i - 4), "practice"); last = None
            continue
        if isinstance(v, float):
            if cur and last is not None and v < last[1] - 1: close(last[0], "reset")
            if cur is None: cur = dict(i0=i, off=f["t"] - v)
            last = (i, v)
        elif cur and f["t"] - frames[last[0]]["t"] > (3 if v == "lobby" else 6):
            close(last[0], "left"); last = None
    if cur: close(last[0], "cut")
    return runs


# ---- learning the route -------------------------------------------------
def _go(): pass


def self_matches(fs, pause=None):
    """For each view, later moments that show the same place. pause() is called every few ms of work and may sleep."""
    pause = pause or _go; T = np.stack([f["feat"].thumb for f in fs]); n, later = len(fs), {}
    for i in range(n):
        pause(); s = T @ T[i]; s[:min(n, i + 13)] = -9; p = Probe(fs[i]["feat"])
        for c, j in enumerate(np.argsort(-s)[:18]):
            if s[j] < .15: break
            if c % 6 == 5: pause()
            if p.hint(fs[j]["feat"]) >= 5 and p.compare(fs[j]["feat"]) >= SURE: later.setdefault(i, []).append(int(j))
    return later


def clean_path(fs, died, pause=None):
    """Cut every repeated loop out of a run, leaving the climb that actually worked."""
    later = self_matches(fs, pause); n, i, path = len(fs), 0, []
    def supported(i, j):
        return sum(any(abs((b - a) - (j - i)) <= 4 for b in later.get(a, ())) for a in range(max(0, i - 4), i + 5)) >= 3
    while i < n:
        js = [j for j in later.get(i, ()) if supported(i, j)]
        if js: i = max(js)
        path.append(i); i += 1
    if died:                              # the last moments are the fall itself
        path = [p for p in path if fs[p]["t"] < fs[-1]["t"] - 2.5]
    return path


def learn(route, fs, died, pause=None):
    """pause() is called often while working and may sleep, so this can run beside a game."""
    pause = pause or _go; _learn(route, fs, died, pause)
    # ground you reached and then fell from isn't part of the climb that worked, so it's added on its own
    w = Follow(); end = route.own.end
    if not end: return
    for f in fs: w.step(f["t"], f["feat"], route, f.get("go"), f.get("idle")); pause()
    # when you fell off new ground there's no telling where the climb stopped and the way back began, so its last seconds aren't learned
    keep = [(t, q) for t, q in w.known() if q > end and not any(b - 8 < t < b for b in w.back)] if w.new else []
    if keep and max(q for _, q in keep) > end + 3:
        by = {f["t"]: f for f in fs}
        for t, q in keep: route.add(q, by[t]["feat"], by[t].get("jpg") or b"")
    for f in w.fails(True): route.stray(w.detour(f)); pause()


def teach(route, fs, tick=None):
    """Learn from an all jump video. -> (how many tries were cut out, seconds of clean climbing in it)"""
    path, cut = one_climb(fs, tick); q = _learn(route, fs, False, _go, path)
    return cut, float(q or 0)


def _learn(route, fs, died, pause, path=None):
    path = path or clean_path(fs, died, pause)
    if len(path) < 10: return
    step = np.median(np.diff([f["t"] for f in fs])); clock = np.arange(len(path)) * step
    press = np.array([f.get("go") is not False and not f.get("idle") for f in fs]); n = int(1 / step); busy = [bool(press[max(0, p - n):p + 1].any()) for p in path]
    busy = [b and (i == 0 or float(fs[path[i]]["feat"].thumb @ fs[path[i - 1]]["feat"].thumb) < .995) for i, b in enumerate(busy)]
    clock = np.concatenate([[0], np.cumsum(np.where(busy[1:], step, 0))])      # time spent only looking around isn't climbing
    own = route.own; before = own.end; placed = []          # (index in path, position)
    if not len(own):
        placed = list(enumerate(clock))
        # if the start wasn't recorded, the guide says how far up this is
        G = chain([(clock[k], route.guide.pos[i]) for k in range(0, len(path), 2) for i, s in [route.guide.find(fs[path[k]]["feat"], None, 20)] if s >= SURE]) if len(route.guide) else []
        if len(G) >= 4:
            shift = np.median([route.g2p(g) - c for c, g in G]); placed = [(k, c + (shift if shift > 5 else 0)) for k, c in placed]
    else:
        A = []
        near = None
        for k, p in enumerate(path):
            pause(); i, s = own.find(fs[p]["feat"], near); near = own.pos[i] if s >= SURE else near
            if s >= SURE: A.append((k, own.pos[i]))
        A = chain(A)
        if len(A) < 8: return
        ks, qs = np.array([a[0] for a in A]), np.array([a[1] for a in A]); end = own.end
        for k in range(int(ks[0]), len(path)):
            if k <= ks[-1]:
                a = int(np.searchsorted(ks, k, side="right")) - 1
                if a + 1 < len(ks):
                    dt, dq = clock[ks[a + 1]] - clock[ks[a]], qs[a + 1] - qs[a]
                    if ks[a] != k and (dt > 6 or abs(dq - dt) > 2.5): continue   # not sure enough where this view belongs
                placed.append((k, float(np.interp(k, ks, qs))))
            elif qs[-1] > end - 4: placed.append((k, float(qs[-1] + clock[k] - clock[ks[-1]])))   # new ground
    if len(route.guide):
        for k, q in placed[::2]:
            pause(); i, s = route.guide.find(fs[path[k]]["feat"], None, 20)
            if s >= SURE: route.links.append((route.guide.pos[i], float(q)))
    for k, q in placed: route.add(q, fs[path[k]]["feat"], fs[path[k]]["jpg"])
    if len(route.guide):                  # and the other way round, for ground that was new in this run
        route._map = None; after = own.end; lo, hi = route.p2g(max(0, before - 5)) - 10, route.p2g(own.end) + 25
        for i, g in enumerate(route.guide.pos):
            if lo <= g <= hi and after > before + 1:
                pause(); j, s = own.find(route.guide.feats[i], None, 25)
                if s >= 19: route.links.append((g, own.pos[j]))
        if len(route.links) > 1500: route.links = chain(route.links)
        route._map = None
    return clock[-1]


def one_climb(fs, tick=None):
    """An all jump video, with every try that ended in going back to a checkpoint cut out. -> indexes of the views to keep, in order, and the number of times you went back.
    Every view is a step on from the one before, unless it shows a place that was already there: then it goes on from that place.
    Falls and failed tries end up as side branches. The branch that got furthest is the climb.
    A checkpoint puts you back up without climbing there again, and the jumps after it can all be new. So when a climb goes on for a while from
    far below without coming past anything in between, it's joined on where you were before the fall instead of where you fell to."""
    moved, far = [], int(round(ALONE / max(.05, float(np.median(np.diff([f["t"] for f in fs]))))))
    def above(k):                                     # the way down from there
        out = set()
        while k >= 0: out.add(k); k = up[k]
        return out
    def shift(root, to):                              # hang a branch somewhere else
        d = depth[to] + 1 - depth[root]; up[root] = to; kids = {root}; depth[root] += d
        for k in range(root + 1, len(up)):
            if up[k] in kids: kids.add(k); depth[k] += d
    def join():
        """Does where you are now hang too low? Then hang it on the top"""
        nonlocal top, trunk
        k, root = cur, -1
        while k >= 0 and k not in trunk: root, k = k, up[k]
        if root < 0 or k < 0 or depth[cur] - depth[k] < far or depth[top] - depth[k] < far or depth[cur] > depth[top]: return
        way = []; x = cur                               # what you climbed since. It starts with the fall and looking around, until the checkpoint put you back
        while x != k: way.append(x); x = up[x]
        way = way[::-1]; n = min(len(way) - 1, far); like = [float(seen.feats[a].thumb @ seen.feats[b].thumb) for a, b in zip([k] + way, way[:n])]; cut = int(np.argmin(like)) if like else 0
        moved.append((way[cut], up[way[cut]], depth[top], depth[k])); shift(way[cut], top); top = cur; trunk = above(top)
    top, trunk = -1, set(); seen, up, depth, src = Views(), [], [], []; hits, back = [], 0; cur = -1; step = float(np.median(np.diff([f["t"] for f in fs]))); gap = max(2, int(1.0 / step))
    for i, f in enumerate(fs):
        if tick and i % 10 == 0: tick(i / len(fs))
        p = Probe(f["feat"]); m = None; n = len(src)
        same = cur >= 0 and float(seen.feats[cur].thumb @ f["feat"].thumb) > .995
        if same and not hits: continue                    # standing still
        if n > gap:
            j, s = seen.find(p, None, 10, upto=n - gap)
            if s >= SURE and (depth[j] > depth[cur] or depth[cur] - depth[j] > 60 or s >= 1.25 * p.compare(seen.feats[cur])): m = j
        if m is not None:
            hits = [h for h in hits if i - h[0] <= 6] + [(i, m)]
            if sum(abs((depth[m] - depth[a]) - (i - b)) <= 5 for b, a in hits) >= 3:
                if depth[cur] - depth[m] > 3 or depth[m] - depth[cur] > 8:
                    back += 1; late = [k for k in range(len(src) - 1, max(-1, len(src) - 8), -1) if src[k] >= hits[0][0]]      # the last few views were already from down there
                    while top in late: top = up[top]
                    for k in late: up[k] = m if m < k else up[k]; depth[k] = depth[m] + 1 if m < k else depth[k]
                    if late: trunk = above(top)
                while moved and m < moved[-1][0] and m in trunk and moved[-1][3] + 5 < depth[m] < moved[-1][2] - 15 and len(up) - moved[-1][0] < 3 * far:      # you were climbing back up after all
                    a, b, _, _ = moved.pop(); shift(a, b); top = int(np.argmax(depth)); trunk = above(top)
                cur = m; continue
        elif hits and i - hits[-1][0] > 6: hits = []
        seen.put(n * step, f["feat"]); up.append(cur); depth.append(depth[cur] + 1 if cur >= 0 else 0); src.append(i); cur = n
        if top < 0 or up[n] == top: top = n; trunk.add(n)
        elif depth[n] > depth[top]: top = n; trunk = above(n)
        elif n % 3 == 0: join()
    k = int(np.argmax(depth)); path = []
    while k >= 0: path.append(src[k]); k = up[k]
    return path[::-1], back


def trust(fails, had):
    """Small steps back on ground that was brand new in this run can't be told for sure, so they don't count."""
    return [x for x in fails if not had or x[3] <= had or x[1] - x[3] >= BIG]


# ---- following a run ----------------------------------------------------
def solid(K):
    """[(t, position)] without the bits that turn up out of nowhere: being somewhere you didn't climb to only counts after a few seconds of climbing there"""
    out = []; i = 0; n = len(K)
    while i < n:
        j = i + 1
        while j < n and K[j][0] - K[j - 1][0] <= 10 and -SMALL < K[j][1] - K[j - 1][1] <= 3 + 2 * (K[j][0] - K[j - 1][0]): j += 1
        t, q = K[i]; b = out[-1] if out else None
        climbed = q < 6 or b and (q <= b[1] + 3 or t - b[0] <= 30 and q - b[1] <= 3 + 2 * (t - b[0]))
        if climbed or j - i >= PLAYED[0] and K[j - 1][0] - t >= PLAYED[1]: out += K[i:j]
        i = j
    return out


class Follow:
    """Feed it views one at a time (live or from a recording). It says where you are and when you lost ground."""

    def __init__(self, nets=(), starts=()):
        self.starts = list(starts); self.gone = None; self.loose = None; self.undo = []; self.fast = []       # falls to places it doesn't know, see lost_ground
        self.nets = nets; self.K = []; self.near = None
        self.mem = Views(); self.mem_t = []; self.wait = []   # this run so far; views not placed yet
        self.told = []; self.now = 0.0; self.cur = None
        self.keep, self.settled = [], 0                  # points that won't change any more
        self.base, self.at, self.mark, self.found = 0, 0, None, []   # how far fails() has finished
        # climbing past everything known: from where, views not counted yet, how far up, matches not believed yet, whether it put down new ground
        self.edge, self.hold, self.up, self.got, self.new = None, [], 0.0, [], False; self.active = 0.0; self.sure_to = 0.0
        # places beside the route: every unknown view, where falls led, matches with those, since when you're lost, when new ground ended in a fall
        self.guessed = []; self.loft, self.low, self.first = None, [], 0.0      # a skip that isn't sure yet: (since when, when and where you were before), views from lower down since
        self.F, self.skips, self.skipped = None, [], []       # the colors of the floors, [where a skip starts, where it lands], skips done in this run
        self.zero, self.reach, self.leap, self.odd = None, 0.0, [], []       # when the timer was at 0. With that known, places nobody could have climbed to yet aren't believed
        self.dark, self.off, self.hits, self.lost, self.back = [], Views(), [], None, []; self.woke = 0.0; self.done = set(); self.more = []

    def step(self, t, feat, route, go=None, idle=0, jpg=b""):
        """go: whether you're pressing a movement key, None if that can't be seen. idle: what Idle.step said"""
        if go is not False and not idle: self.active = t
        if idle != 2: self.woke = t
        self.now = t; self.sure_to = route.own.end; feat0, feat = feat, Probe(feat); q, s = route.locate(feat, self.near)
        if q is not None and self.zero is not None and self.too_far(t, q, jpg): q, s, self.near = None, 0, None
        if s >= SURE: self.near = q
        if q is None:                                    # unknown to the route: seen it earlier in this run?
            n = bisect.bisect_left(self.mem_t, t - 4)
            if n:
                i, s2 = self.mem.find(feat, None, 6, upto=n)
                if i is not None and s2 >= SURE: q, s = self.mem.pos[i], s2
        still = (idle or go is not None) and t - self.active > .8   # nothing pressed: looking around doesn't move you
        if still and q is not None:
            p = self.up if self.edge else self.K[-1][1] if self.K and t - self.K[-1][0] < 2 else None
            if p is not None and abs(q - p) < 3: q = p
            elif idle == 2 and not self.edge:            # nothing on screen moved since it last knew where you were, so you're still there
                k = self.known(1)
                if k and k[-1][0] > self.woke - 2 and abs(q - k[-1][1]) >= 3: return k[-1][1]
        if self.edge:                                    # one familiar view can be a mix-up, three that agree aren't. Older ground just below you stays in sight, so that takes more
            if q is not None:
                self.got = [g for g in self.got if t - g[0] < FALL - .5] + [(t, q, s)]
                if sum(abs((q - b) - (t - a)) <= 1.8 + .5 * (t - a) for a, b, _ in self.got) >= (3 if q < self.up - 10 or q > self.up - 1.2 else 8):
                    if self.up - q >= BIG: self.back.append(self.got[0][0])
                    self.K += self.got; self.edge, self.hold, self.got, self.wait, self.near = None, [], [], [], q; self.lost, self.hits = None, []; return q
            else: self.astray(t, feat, route)
            if self.lost is None: self.beyond(t, feat0)
            return self.up if self.new else None
        last = self.K[-1] if self.K else None
        if q is None:
            self.dark.append((t, feat0)); k = self.known(1); top = route.own.end          # above it, also where this run has been before: that was seen once, so a lot of it won't be recognized
            if k and len(route.own) and k[-1][1] >= top - 3 and t - k[-1][0] < 3: self.edge = k[-1]; self.up = k[-1][1]; self.got = []; self.hold = []; self.beyond(t, feat0)
            if last and t - last[0] < 60: self.wait.append((t, feat0))
            if not self.edge and not (self.leap and t - self.leap[-1][0] < 3 or self.low): self.lost_ground(t, go, route, jpg)
            return q
        if s >= SURE and last:
            if self.wait:                                # climbed normally in between: place those views
                dt, dq = t - last[0], q - last[1]
                if dq > 0 and .4 < dq / dt < 2 and all(x[1] <= q + SMALL for x in self.known(1)):      # not on the way back after a fall
                    for tt, f in self.wait: self.mem.put(last[1] + (tt - last[0]) * dq / dt, f); self.mem_t.append(tt)
                self.wait = []
        self.K.append((t, q, s)); return q

    def too_far(self, t, q, jpg=b""):
        """Is this further up than you could have climbed? Then it's a skip, or the tower data has a wrong picture there. The color of the floor tells
        which. Without colors the way it ends does: back where you'd be if you had just kept climbing means there never was a skip. -> don't use this view"""
        if self.edge: self.leap, self.loft, self.low = [], None, []; return False
        k = self.known(1); a, p = k[-1] if k else (self.zero, 0.0)
        if self.loft:                                    # up there, but not sure yet
            t0, a0, p0 = self.loft
            if q >= p - 4 or t - a > 6 and not self.low: self.low = []
            else: return self.landed(t, q, a0, p0, a)
            if t - t0 > 45: self.skipped.append((p0, self.first, False)); self.loft = None
        self.reach = max(self.reach, p); L = self.leap
        if q <= self.reach + PACE[1] + PACE[0] * (t - a):
            if len(L) < 6 or L[-1][0] - L[0][0] < 1.5 or t - L[-1][0] > 8: self.leap, self.low = [], []; return False
            return self.landed(t, q, a, p, L[-1][0])
        self.low = []; self.leap = L = [x for x in L if t - x[0] < 40] + [(t, q, self.floor_says(p, q, jpg))]
        L = [x for x in L if abs((x[1] - q) - (x[0] - t)) <= 1.8 + .5 * (t - x[0])]; yes, no = (sum(x[2] == v for x in L) for v in (1, -1))
        old = any(abs(p - x[0]) < 5 and abs(L[0][1] - x[1]) < 6 for x in self.skips); sure = yes >= 2 and yes > 3 * no
        if not (no < 2 and old and len(L) >= 3 or sure and len(L) >= 5 or not no and len(L) >= 12 and t - L[0][0] > 4): return True
        if sure: self.skipped.append((p, L[0][1], True))
        else: self.loft, self.first = (L[0][0], a, p), L[0][1]
        self.leap = []; self.reach = q; self.K += [(x[0], x[1], SURE) for x in L[:-1] if not self.K or x[0] > self.K[-1][0]]; self.wait = []       # you were up there since the first of those
        return False

    def landed(self, t, q, a, p, left):
        """Lower again after being somewhere you couldn't have climbed to. You were at p at the time a, the last view from up there was at the time left"""
        self.low = [x for x in self.low if abs((x[1] - q) - (x[0] - t)) <= 1.8 + .5 * (t - x[0])] + [(t, q, SURE)]
        if len(self.low) < 3: return True
        t1, q1, _ = self.low[0]; L, low = self.leap, self.low[:-1]; rate = (q1 - p) / max(.5, t1 - a); wrong = t1 - a > 2 and (.7 < rate < 1.4 or .4 < rate < 1.9 and t1 - left < 1)
        t0, up = (self.loft[0], self.first) if self.loft else (L[0][0], L[0][1]); old = any(abs(p - x[0]) < 5 and abs(up - x[1]) < 6 for x in self.skips)
        early = not wrong and not old and left - t0 < 30 and up > PACE[1] + PACE[0] * (t0 - self.zero) + 6      # too soon for the timer. Seen like this twice it's a skip, see Store.skip
        if early: self.guessed.append((p, up)); wrong = True
        red = sum(x[2] == -1 for x in L) >= 2 and not any(x[2] == 1 for x in L)
        if self.loft:
            if wrong:                                    # take it all back
                self.odd.append(([x[1] for x in self.K if x[0] >= t0], False)) if not early else None; self.K = [x for x in self.K if x[0] < t0]
                self.keep, self.settled, self.base, self.at, self.mark, self.found = [], 0, 0, 0, None, []
            else: self.skipped.append((p, self.first, False))
        elif red or wrong: self.odd.append(([x[1] for x in L], red)) if red or not early else None
        else:                                            # a real one, and you fell before that was clear
            x = [x for x in L if abs((x[1] - L[-1][1]) - (x[0] - L[-1][0])) <= 1.8 + .5 * (L[-1][0] - x[0])]
            if len(x) >= 6: self.K += [(b, c, SURE) for b, c, _ in x if not self.K or b > self.K[-1][0]]; self.skipped.append((p, x[0][1], False))
        self.K += [x for x in low if not self.K or x[0] > self.K[-1][0]]; self.wait = []; self.leap, self.low, self.loft = [], [], None; self.reach = max(p, q)
        return False

    def floor_says(self, p, q, jpg):
        """You were at p and this looks like q: 1 = it has the color of that floor, -1 = of a lower one, 0 = can't tell"""
        n = min(len(self.starts), len(self.F)) if self.F is not None else 0; k = bisect.bisect_right(self.starts[:n], q) - 1
        s = shares(jpg, self.F) if k > 0 else None
        if s is None: return 0
        own = max(s[k:k + 2]); lo = [s[i] for i in range(k) if differ(self.F[i], self.F[k])]; low = max(lo, default=0)
        m = max(0, bisect.bisect_right(self.starts[:n], p) - 1); up = max(s[m + 1:k + 2], default=0)
        if m < k and up > .025 and up > 4 * max(s[:m + 1]): return 1      # floors above the one you were on
        return -1 if low > .12 and low > 4 * own else 0

    def lost_ground(self, t, go, route, jpg):
        """Nothing looks familiar though you were on ground it knows: you fell to a ledge that isn't part of the climb. That's told straight away
        when the colors are those of a lower floor, or when it lasts. Where you landed is a guess until something familiar comes by."""
        k = self.known(1)
        if not k or k[-1][1] < 3: return
        a, p = k[-1]
        if not self.gone or self.gone[0] != a: self.gone = (a, [], [])
        _, moved, seen = self.gone; moved.append(go is not False)
        if self.loose and self.loose[0][0] >= a - 1.5 or t - a > 40: return
        if jpg and self.starts and t - a > .5:
            T_, h = route.tints(self.starts), tint(jpg)
            if h is not None:
                s = [-1 if x is None else float(x @ h) for x in T_]; at = max(0, bisect.bisect_right(self.starts, p + 1) - 1); lo = max(s[:at], default=-1); i = max((j for j in range(at) if s[j] >= lo - .04), default=0); seen.append(i if i < at and s[i] > .7 and s[at] >= 0 and s[i] - s[at] > .3 else -1)
        if t - a < 1.8 or any(lo <= p <= hi for lo, hi in self.nets): return
        low = seen[-1] if len(seen) >= 2 and seen[-1] >= 0 and seen[-1] == seen[-2] else None
        if low is None and (t - a < LOST or sum(moved) < 3): return
        self.fails(); top = self.cur if self.cur and self.cur[1] >= p and a - self.cur[0] < 4 else (a, p)
        if self.told and abs(self.told[-1][0] - top[0]) < 1.5: return
        i = max(0, bisect.bisect_right(self.starts, p + 1) - 1) if self.starts else 0; to = self.starts[low] if low is not None else self.starts[i] if self.starts and p - self.starts[i] >= BIG else 0.0
        if not self.played(*top): return
        f = (top[0], top[1], min(t, a + 2.5), float(to)); self.loose = (f, low is not None); self.told.append(f); self.fast.append(f)

    def settle(self):
        """Something is familiar again after such a fall: was it one?"""
        k = self.known(12); f, sure = self.loose
        if len(k) < 3 or k[-3][0] <= f[2]: return
        if min(x[1] for x in k[-3:]) >= f[1] - SMALL and k[-3][0] - f[0] < max(6, (f[1] - f[3]) * .5 if sure else 12): self.undo.append(f); self.told.remove(f)      # you were still up there
        elif min(x[1] for x in k[-3:]) < f[1] - SMALL: g = f[:2] + (k[-3][0], min(x[1] for x in k[-3:])); self.more.append((f, g)); self.told[self.told.index(f)] = g
        self.loose = None

    def beyond(self, t, feat):
        """You were at the top of everything it knows and nothing looks familiar: you're on new ground. It counts the
        climbing time from there and remembers what it sees, until something looks familiar again."""
        if not self.hold: self.up += t - self.edge[0]
        elif t - self.active < 1 and float(self.hold[-1][1].thumb @ feat.thumb) < STILL: self.up += min(1.0, t - self.hold[-1][0])      # standing still or looking around isn't climbing
        self.hold.append((t, feat, self.up))
        if t - self.edge[0] < 6: return
        while t - self.hold[0][0] > FALL:                # the last few seconds wait: if you're falling they're not climbing
            a, f, q = self.hold.pop(0); self.K.append((a, q, SURE)); self.mem.put(q, f); self.mem_t.append(a); self.new = True

    def astray(self, t, probe, route):
        """On what looks like new ground: is it a place you only get to by falling? Then the climb ended when you fell, and nothing
        counts until something familiar comes by. Those places are known from earlier falls, with how long after the fall they came."""
        if self.lost and t - self.lost > 15: self.lost, self.hits = None, []; self.edge = (t, self.up, SURE); self.hold = [(t, probe.f, self.up)]      # must have been a mix-up
        for v in (route.off, self.off):
            i, s = v.find(probe, None, 6)
            if s >= SURE: self.hits = [h for h in self.hits if t - h[0] < 8] + [(t, t - v.pos[i])]; break
        else: return
        if self.lost: self.lost = t; return
        if len(self.hits) < 3: return
        fell = max(self.edge[0], min(float(np.median([h[1] for h in self.hits])), self.hits[0][0] - .4)); self.lost = t
        for a, f, q in self.hold:
            if a <= fell: self.K.append((a, q, SURE)); self.mem.put(q, f); self.mem_t.append(a); self.new = True
        while self.K and self.K[-1][0] > fell: self.K.pop()
        n = bisect.bisect_right(self.mem_t, fell); m = self.mem; del self.mem_t[n:], m.pos[n:], m.feats[n:], m.jpgs[n:]; m._T = None
        self.up = self.K[-1][1] if self.K else self.edge[1]; self.hold, self.got = [], []
        self.keep, self.settled, self.base, self.at, self.mark, self.found = [], 0, 0, 0, None, []      # look at it all again

    def detour(self, f):
        """Unknown views between a fall from well-known ground and being back on the route -> [(seconds since the fall, view)]"""
        if f[1] - f[3] < BIG or f[1] > self.sure_to - 6: return []
        return [(t - f[0], v) for t, v in self.dark if f[0] + 1 < t < min(f[2], f[0] + 40)]

    def known(self, tail=None):
        """Neighbours have to agree, one-off mismatches are dropped. -> [(t, position)]
        A point is settled once five more came after it, only the newest few are looked at again."""
        K = self.K; n = len(K); done = max(self.settled, n - 5)
        for a in range(self.settled, done):
            if self._agrees(a): self.keep.append(K[a][:2])
        self.settled = done
        out = self.keep + [K[a][:2] for a in range(done, n) if self._agrees(a)]
        return out[-tail:] if tail else out

    def _agrees(self, a):
        K = self.K; t, q, s = K[a]; sup = 0; need = 1 if s >= 40 else 2
        for b in range(max(0, a - 5), min(len(K), a + 6)):
            if b == a: continue
            t2, q2, _ = K[b]; d = abs(t2 - t)
            if d <= 7 and abs((q2 - q) - (t2 - t)) <= 1.8 + .5 * d:
                sup += 1
                if sup >= need: return True
        return False

    def fails(self, over=False, tail=None):
        """-> [(t, position, landed time, landed position)]. Picks up where the last call left off."""
        self.known(1); K = self.K; new = self.keep[self.base:]; fixed = len(new)
        new += [K[a][:2] for a in range(self.settled, len(K)) if self._agrees(a)]
        cur, out = self.mark, list(self.found); a = 0; held = False
        for a, (t, q) in enumerate(new):
            # everything a decision looks at is settled and old: never look at this point again
            if not held and a + 6 < fixed and self.now - t > 12: self.mark, self.found, self.at = cur, list(out), a
            else: held = True
            if cur is None or q >= cur[1]:
                # nobody climbs 10 seconds of tower in one second: ignore unless later views agree
                if cur and q - cur[1] > 3 + 2 * (t - cur[0]) and sum(x[1] > q - 2 for x in new[a:a + 6]) < 5: continue
                cur = (t, q); continue
            if cur[1] - q < SMALL: continue
            nxt = [x for x in new[a:a + 4] if x[0] - t < 7]
            if len(nxt) < 3:
                if over or self.now - t > 7: continue
                break
            low = min(x[1] for x in nxt); under = sum(cur[1] - x[1] >= SMALL * .8 for x in nxt[:3])
            if under < (3 if cur[1] - low >= BIG else 2): continue
            if cur[1] - low < BIG and self.new and low > self.sure_to: cur = (t, q); continue      # on brand new ground small steps back can't be told for sure
            if cur[1] - low < BIG:
                back = next((x[0] for x in new[a:] if x[1] >= cur[1] - .3), None)
                if back is None and not over and self.now - cur[0] < REDO_S + .5: break
                if back is not None and back - cur[0] < REDO_S: continue
            if any(lo <= low and cur[1] <= hi for lo, hi in self.nets): cur = (t, q); continue
            if not self.played(*cur, self.keep[max(0, self.base + a - 150):] + new[fixed:]): cur = (t, q); continue
            # landed on new ground and then dropped further without climbing: that's still the same fall
            if out and out[-1][3] > self.sure_to and cur[0] >= out[-1][2] and cur[1] - out[-1][3] < 3: out[-1] = out[-1][:2] + (t, low)
            else: out.append((cur[0], cur[1], t, low))
            cur = (t, q)
        self.base += self.at; self.at = 0
        self.cur = cur; return out

    def played(self, t, q, K=None):
        """Did it see you climb up to there? A few views that happen to look alike aren't a climb"""
        k = [a for a, p in (self.known(150) if K is None else K) if t - 20 < a <= t + .05 and q - 25 <= p <= q + 1]
        return len(k) >= PLAYED[0] and k[-1] - k[0] >= PLAYED[1]

    def new_fails(self):
        if self.loose: self.settle()
        out, self.fast = self.fast, []
        for f in self.fails():
            if f in self.done: continue
            self.done.add(f); same = [i for i, x in enumerate(self.told) if abs(f[2] - x[2]) <= 3 or abs(f[0] - x[0]) <= 1.5]
            if not same: self.told.append(f); out.append(f); [self.off.put(d, v) for d, v in self.detour(f)]
            elif self.told[same[-1]][3] > self.sure_to and f[3] < self.told[same[-1]][3] - 1: self.more.append((self.told[same[-1]], f)); self.told[same[-1]] = f      # it went further down
        return out

    def last_spot(self, route):
        """Where you were when the run ended."""
        self.fails(True, 900); k = solid(self.known(900))
        if not k: return self.now, 0.0
        t, q = self.cur if self.cur and any(abs(x - self.cur[0]) < .01 for x, _ in k) else k[-1]
        blind = self.now - k[-1][0]
        if q >= k[-1][1] - .1 and q > route.length - 4 and blind > 3 and self.edge and self.lost is None:   # above anything known
            q = max([q] + [u for a, _, u in self.hold if a <= self.now - 2.5]); t = self.now - 2.5
        return min(t + .4, self.now), q


    def strayed(self):
        """Did you fall somewhere beside the route and never come back? You were moving around for a while and nothing was familiar."""
        k = self.known(1); a = k[-1][0] if k else 0
        return bool(k) and (self.lost is not None or self.edge is None and self.active - a > 5 and sum(t > a for t, _ in self.dark) > 25)


# ---- keeping a finished run for later -----------------------------------
def save_run(path, fs, meta):
    """Store a run's views in one file so it can be learned from later, even after a restart. meta: anything json can hold."""
    v = Views()
    for f in fs: v.put(f["t"], f["feat"], f.get("jpg") or b"")
    tmp = str(path) + ".tmp.npz"
    np.savez(tmp, timer=np.array([f["timer"] if isinstance(f.get("timer"), float) else np.nan for f in fs]), go=np.array([{True: 1, False: 0}.get(f.get("go"), -1) for f in fs], np.int8), idle=np.array([f.get("idle") or 0 for f in fs], np.int8), meta=np.array(json.dumps(meta)), **v.pack(""))
    os.replace(tmp, path)


def load_run(path):
    """-> (views, meta) as given to save_run. Tower name strips aren't kept."""
    with np.load(path) as z: d = {k: z[k] for k in z.files}
    v = Views.unpack(d, "")
    go = d.get("go", np.full(len(v.pos), -1)); idle = d.get("idle", np.zeros(len(v.pos), np.int8))
    return [dict(t=t, timer=None if np.isnan(x) else float(x), feat=f, jpg=j, go=None if g < 0 else bool(g), idle=int(z)) for t, x, f, j, g, z in zip(v.pos, d["timer"], v.feats, v.jpgs, go, idle)], json.loads(str(d["meta"]))
