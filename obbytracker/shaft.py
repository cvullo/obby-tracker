"""Where the climb goes, as well as it can be told from pictures. Your keys say which way you moved from how you were looking, but the recordings
miss fast camera turns, so after a flick everything would go the wrong way. The learned views know those turns: what's in two of them says how far
the camera turned in between. Every view is compared with many others, and the turns that fit together the best are used.

Comparing them takes ten minutes or so for a big tower. That's done once, by its own lowest-priority program, and kept next to the route.
It's still a guess: checked against a floor where the real spots were known, every stretch was about 40 degrees off."""
import os, subprocess, sys, threading, time, zlib
import cv2, numpy as np

HALF = 33.0                         # studs from the middle of a tower to where you can stand next to its walls
TALL = 90.0                         # studs per floor. As high as the one floor that was measured
PACE = 9.0                          # studs a second you get sideways while climbing, on average. Running is 16, but you also wait and go back
FOCAL = 540 / np.tan(np.radians(35)) / 2; MID = 410, 225      # of the learned 740x375 views
DOWN = np.radians(np.arange(-20, 90, 5.0)); WIN = 3            # how far down you could be looking, and how much that changes between two views, in steps
BINS = 90                           # 4 degrees each
NEAR, MANY = 12, 340                # views this close together are always compared, and every view with all others of its floor, that many at most
SURE = 8                            # so many more details than this have to agree, or it's only chance
_jobs = {}; _lock = threading.Lock()
busy = lambda: False                # set by the server: is he playing? Then reading views waits
_A, _B = (x.ravel() for x in np.meshgrid(np.arange(len(DOWN)), np.arange(-WIN, WIN + 1), indexing="ij")); _ok = (_A + _B >= 0) & (_A + _B < len(DOWN)); _A, _B = _A[_ok], (_A + _B)[_ok]


def mark(f): return zlib.crc32(f.des[:60].tobytes())


def ways(p):
    """The directions of details, for every way you could be looking down -> (round to the right, down, how far from straight down)"""
    x, y = ((p - MID) / FOCAL).T; l = np.sqrt(x * x + y * y + 1); c, s = np.cos(DOWN)[:, None], np.sin(DOWN)[:, None]; X = np.broadcast_to(x / l, (len(DOWN), len(x))); Z = (c - y * s) / l; return np.arctan2(X, Z), (y * c + s) / l, np.hypot(X, Z)


def turned(a, b, bf):
    """How far the camera turned between two views -> (turn to the right, how many details agree, how many are in both)"""
    if min(len(a.des), len(b.des)) < 20: return 0., 0, 0
    m = [(q.queryIdx, q.trainIdx) for q in bf.match(a.des, b.des) if q.distance < 52]
    if len(m) < 7: return 0., 0, len(m)
    i, j = np.array(m).T; (x, u, w), (x2, u2, _) = ways(np.float32(a.pts[i])), ways(np.float32(b.pts[j])); k = len(i); d = x[_A] - x2[_B]; ok = (np.abs(u[_A] - u2[_B]) < .08) & (w[_A] > .08)
    h = (np.degrees(d) % 360 * BINS / 360).astype(int) % BINS; n = np.bincount((np.arange(len(_A))[:, None] * BINS + h)[ok], minlength=len(_A) * BINS).reshape(-1, BINS); n = n + np.roll(n, 1, 1) + np.roll(n, -1, 1); r, z = np.unravel_index(n.argmax(), n.shape)
    e = np.degrees(d[r]) % 360 * BINS / 360 - z - .5; e = (e + BINS / 2) % BINS - BINS / 2; q = ok[r] & (np.abs(e) < 1.6); t = np.average(np.exp(1j * d[r][q]), weights=w[_A[r]][q]) if q.any() else 1; return float(np.angle(t)), int(n[r, z]), k


def parts(P, starts):
    """The views of each floor, as ranges. What you see stays the same on a floor: its walls and everything below"""
    e = sorted({0, len(P), *(int(np.searchsorted(P, s)) for s in starts)}); out = []
    for a, b in zip(e, e[1:]): k = max(1, -(-(b - a) // MANY)); c = np.linspace(a, b, k + 1).astype(int).tolist(); out += list(zip(c, c[1:]))
    return out


def want(V, starts):
    """V: [(position, mark)] -> which views are compared with each other"""
    M = [v[1] for v in V]; n = len(M); Z = {(i, i + g) for g in range(1, NEAR + 1) for i in range(n - g)}
    for a, b in parts([v[0] for v in V], starts): Z.update((i, j) for i in range(a, b) for j in range(i + 1, b))
    return list(dict.fromkeys((M[i], M[j]) for i, j in sorted(Z, key=lambda z: (z[1] - z[0], z[0])) if M[i] != M[j]))


def read(root, tid, rest=0.0, starts=(), stop=lambda: False, say=lambda *a: None):
    """Compares every two views that haven't been yet and keeps the result"""
    from . import map as maps, tracker
    p = os.path.join(root, "routes", tid + ".npz")
    if not os.path.exists(p): return
    V = maps.views(tracker.Route.load(p)); M = [mark(v[1]) for v in V]; F = {m: v[1] for m, v in zip(M, V)}; links = load(root, tid); W = want([(v[0], m) for v, m in zip(V, M)], starts); now = set(W); bf = cv2.BFMatcher(cv2.NORM_HAMMING, True); old = len(links); links = {k: v for k, v in links.items() if k in now}; todo = [w for w in W if w not in links]; t0 = t = time.time()
    for i, (a, b) in enumerate(todo):
        if stop(): break
        links[a, b] = turned(F[a], F[b], bf)
        if rest and i % 20 == 19: time.sleep(rest * (time.time() - t)); t = time.time()
        if i % 20000 == 19999: keep(root, tid, links); say(i, len(todo), round(time.time() - t0))
    if todo or old != len(links): keep(root, tid, links)


def name(root, tid): return os.path.join(root, "routes", tid + ".turns.npz")


def keep(root, tid, links):
    p = name(root, tid); tmp = p + ".tmp.npz"; v = np.array(list(links.values()), np.float32).reshape(-1, 3); v[v[:, 1] <= SURE + .08 * v[:, 2]] = 0; u, i = np.unique(np.array(list(links), np.uint32).reshape(-1, 2), return_inverse=True); i = i.reshape(-1, 2)      # most say nothing, and then only that is kept
    np.savez_compressed(tmp, m=u, a=i.astype(np.uint16 if len(u) < 65536 else np.uint32), b=v); os.replace(tmp, p)


def load(root, tid):
    """-> {(view, view): (turn, how many agree, how many are in both)}"""
    try:
        with np.load(name(root, tid)) as z: m = z["m"]; return dict(zip(map(tuple, m[z["a"]].tolist()), map(tuple, z["b"].tolist())))
    except Exception: return {}


def job(root, tid, rest="0", *starts): cv2.setNumThreads(1); read(root, tid, float(rest), [float(s) for s in starts])


def reading(tid): return bool(_jobs.get(tid))


def start(S, tid, starts=()):
    """Compares the views in its own program, unless that's going on already. It waits while you play"""
    with _lock:
        if _jobs.get(tid): return
        _jobs[tid] = True
    def go():
        from . import desktop
        from .store import FLAGS
        bad = 0
        try:
            while bad < 2:
                while busy(): time.sleep(5)
                low = {} if os.name == "nt" else dict(preexec_fn=lambda: os.nice(15)); c = subprocess.Popen(desktop.host() + ["-c", "import sys; from obbytracker.shaft import job; job(*sys.argv[1:])", S.root, tid, "0", *map(str, starts)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), creationflags=FLAGS | getattr(subprocess, "IDLE_PRIORITY_CLASS", 0) & ~getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0), **low)
                while c.poll() is None:
                    time.sleep(1)
                    if busy(): c.kill(); c.wait(); break      # it goes on from what it had
                else:
                    if c.returncode: bad += 1; continue
                    break
        except OSError as e: print("map turns:", e)
        finally: _jobs[tid] = bad >= 2                        # if it can't be read, it isn't tried again until the next start
    threading.Thread(target=go, daemon=True).start()


# -- all of it together
def settle(z, I, J, t, w):
    """Everything a bit at a time towards what most others say -> (turns, how much fits)"""
    n = len(z)
    for _ in range(40): u = w / (1 + (np.angle(z[J] * np.conj(z[I] * t)) / .25) ** 2) ** 2; a, b = u * z[I] * t, u * z[J] * np.conj(t); m = np.bincount(J, a.real, n) + np.bincount(I, b.real, n) + 1j * (np.bincount(J, a.imag, n) + np.bincount(I, b.imag, n)); l = np.abs(m); z = np.where(l > 1e-9, m / np.maximum(l, 1e-9), z)
    return z, float((w / (1 + (np.angle(z[J] * np.conj(z[I] * t)) / .25) ** 2)).sum() / w.sum())


def chained(I, J, Y, w, n):
    """From every view to every other one over the surest comparisons"""
    top = list(range(n)); near = [[] for _ in range(n)]
    def root(i):
        while top[i] != i: top[i] = top[top[i]]; i = top[i]
        return i
    for k in np.argsort(-w):
        a, b = root(I[k]), root(J[k])
        if a != b: top[a] = b; near[I[k]].append((J[k], Y[k])); near[J[k]].append((I[k], -Y[k]))
    y = np.zeros(n); seen = [False] * n; seen[0] = True; todo = [0]
    while todo:
        a = todo.pop()
        for b, d in near[a]:
            if not seen[b]: seen[b] = True; y[b] = y[a] + d; todo.append(b)
    return np.exp(1j * y)


def facing(V, links, known, starts):
    """V: [(position, mark)] of every view, known: the turn to the right that the recording has up to every view -> which way every view looked"""
    n = len(V); P = np.array([v[0] for v in V]); at = {}
    for i, v in enumerate(V): at.setdefault(v[1], i)
    E = [(at[a], at[b], *v) for (a, b), v in links.items() if v[1] and a in at and b in at]; E = np.array(E, float).reshape(-1, 5); I, J = E[:, :2].astype(int).T; Y = E[:, 2]; w = np.minimum(40., E[:, 3] - SURE - .08 * E[:, 4]); k = w > 0
    I, J = np.r_[I[k], np.arange(n - 1)], np.r_[J[k], np.arange(1, n)]; Y = np.r_[Y[k], np.diff(known)]; w = np.r_[w[k], np.full(n - 1, .05)]      # where no views fit together: what the recording said
    z = np.ones(n, complex); rng = np.random.default_rng(0)
    for a, b in parts(P, starts):                        # every floor for itself, from a few different beginnings. The one that fits most wins
        q = (I >= a) & (J < b); i, j, y, u, m = I[q] - a, J[q] - a, Y[q], w[q], b - a
        if m < 2: continue
        z[a:b] = max((settle(chained(i, j, y, u * np.exp(rng.normal(size=len(u)) * .7 * (r > 0)), m), i, j, np.exp(1j * y), u) for r in range(8)), key=lambda r: r[1])[0]
        if a:                                            # and turned so it fits the one before
            q = (I < a) & (J >= a) & (J < b); d = (w * z[I] * np.exp(1j * Y) * np.conj(z[J]))[q]
            if len(d):
                c = d[np.abs(np.angle(d[:, None] * np.conj(d[None]))).__lt__(.3).astype(float).dot(np.abs(d)).argmax()] if len(d) < 3000 else d.sum(); near = np.abs(np.angle(d * np.conj(c))) < .3; c = d[near].sum(); z[a:b] *= c / max(abs(c), 1e-9)
    return settle(z, I, J, np.exp(1j * Y), w)[0]


def solve(L, G, V, marks, tower, links, cell, starts=()):
    """L: how long the route is, G: what map.shape found, V: [(position, mark)] of the views, marks: [(position, height)] that are certain
    -> (positions, points with z up). In a tower the middle is at 0, 0"""
    n = len(G["turn"]); grid = np.arange(n + 1) * cell; turn = np.r_[0, np.cumsum(np.radians(G["turn"]))]; P = np.array([v[0] for v in V]); look = facing(V, links, -np.interp(P, grid, turn), starts)
    i = np.clip(np.searchsorted(P, grid[:-1] + cell / 2), 0, len(P) - 1); i = np.where((i > 0) & (np.abs(P[np.maximum(i - 1, 0)] - grid[:-1]) < np.abs(P[i] - grid[:-1])), i - 1, i); h = 1j * np.conj(look[i]); v = G["move"]; known = G["src"] == 2
    step = (v[:, 0] + 1j * v[:, 1]) * h; g = np.exp(-.5 * (np.arange(-15, 16) / 5) ** 2); g /= g.sum(); pad = np.pad(step, 15, "edge"); step = np.convolve(pad, g, "valid")      # a flick takes you around something, not off to the side
    far = np.abs(step); step = step * np.minimum(1, 16 * cell / np.maximum(far, 1e-9)); w = 1 / (.35 * np.abs(step) + .25) ** 2; m = n + 1; A = np.zeros((m, m)); R = np.zeros(m, complex); a = np.arange(n); A[a, a] += w; A[a + 1, a + 1] += w; A[a, a + 1] -= w; A[a + 1, a] -= w; np.add.at(R, a + 1, w * step); np.add.at(R, a, -w * step)
    A[np.diag_indices(m)] += 1 / (150 if tower else 400) ** 2; x = np.linalg.solve(A, R); x = np.c_[x.real, x.imag]; R = np.c_[R.real, R.imag]
    if tower:                                            # inside the walls. First gently, so it bends instead of sticking to them
        out = np.zeros((m, 2))
        for it in range(26):
            wall = np.clip(x, -HALF * .9, HALF * .9); out = np.maximum(out * .8, np.where(np.abs(x) > HALF * .9, .002 * 1.35 ** it, 0)); new = np.empty_like(x)
            for k in (0, 1): B = A.copy(); B[np.diag_indices(m)] += out[:, k]; new[:, k] = np.linalg.solve(B, R[:, k] + out[:, k] * wall[:, k])
            x = new
        x = np.clip(x, -HALF, HALF)
    # height: jumps take you up, and every floor fills its own height. Tiereds go along the ground, and nothing on the screen would say if one doesn't
    H = np.zeros(m)
    if tower and len(marks) > 1:
        up = .15 * cell * np.ones(n)
        for a_, b_, at_, sure in G["jumps"]: r = 1 if sure else max(1, (b_ - a_) / 1.25); lo, hi = (at_, at_ + .5) if sure else (a_, b_); up += r * np.maximum(0, np.minimum(grid[1:], hi) - np.maximum(grid[:-1], lo)) / max(.01, hi - lo)
        cum = np.r_[0, np.cumsum(up)]; marks = sorted(marks); mp = np.array([q[0] for q in marks]); H = np.interp(cum, np.interp(mp, grid, cum) + np.arange(len(mp)) * 1e-9, [q[1] for q in marks])
    return grid, np.c_[x, H]
