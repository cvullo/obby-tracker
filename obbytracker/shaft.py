"""Where the climb really goes. Nearly everything in these obbies is built straight, and the camera never tilts sideways, so the edges in every
learned picture say which way you looked: how far down, and how far round up to a quarter turn. Things seen in two pictures say how many quarter
turns lie in between and which way you moved. Together with your keys and the walls of the tower that gives the whole climb at once.

Reading the pictures takes a minute or so for a big tower. That's done once, by its own lowest-priority program, and kept next to the route."""
import os, subprocess, sys, threading, time, zlib
import cv2, numpy as np

D = np.pi / 180; HALF = 23.0        # studs from the middle of a tower to where you can stand next to its walls
TALL = 50.0                         # studs per floor
PACE = 10.0                         # studs a second you get sideways while climbing, on average. Running is 16, but you also wait and go back
RATE = 1.0                          # studs a second you get up in a tiered, where nothing says how high it is
WIDE = np.cos(35 * D)               # how far something can seem to shift because you moved
BACK = 10.0                         # studs from the camera to you, more or less
GAPS = 1, 2, 3, 4, 6, 9             # how many pictures apart two pictures are compared
_jobs = {}; _lock = threading.Lock(); _seg = None
busy = lambda: False                # set by the server: is he playing? Then reading pictures waits


# -- one picture
def view(jpg):
    """The part without buttons and text -> (grey picture, focal length, middle, where your character isn't)"""
    im = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_GRAYSCALE)
    if im is None: return None
    h, w = im.shape
    if h / w > .54: k = w / 1920; x, y = int(140 * k), int(90 * k); im = im[y:int(840 * k), x:int(1620 * k)]; c = 960 * k - x, 540 * k - y      # older ones are of the whole screen
    else: k = w / 1480; c = 820 * k, 450 * k
    h, w = im.shape; q = w / 740; Y, X = np.mgrid[:h, :w]
    return cv2.createCLAHE(3, (8, 8)).apply(im), 540 / np.tan(35 * D) * k, c, ((X - 410 * q) / (70 * q)) ** 2 + ((Y - 262 * q) / (112 * q)) ** 2 > 1


def rays(p, f, c): return np.c_[(p[:, 0] - c[0]) / f, (p[:, 1] - c[1]) / f, np.ones(len(p))]


def axes(y, p):
    """The way the camera's right, down and ahead point in the world, for a turn to the right and a look down. World: x, down, z"""
    y, p = np.broadcast_arrays(y, p); a, b, c, d = np.cos(y), np.sin(y), np.cos(p), np.sin(p); z = np.stack([b * c, d, a * c], -1); x = np.stack([a, np.zeros_like(a), -b], -1); return np.stack([x, np.cross(z, x), z], -2)


def fits(N, L, y, p, sg): return (np.exp(-(np.abs(np.einsum("ni,...ij->...nj", N, axes(y, p))).min(-1) / sg) ** 2) * L).sum(-1)


def direction(g, f, c, free):
    """Turn (0 to 90) and look down that put the most edges along the three directions things are built in -> (turn, down, how sure)"""
    global _seg
    if _seg is None: _seg = cv2.createLineSegmentDetector(0)
    q = _seg.detect(g)[0]
    if q is None: return 0., 75 * D, 0.
    q = q.reshape(-1, 4); l = np.hypot(q[:, 0] - q[:, 2], q[:, 1] - q[:, 3]); m = ((q[:, :2] + q[:, 2:]) / 2).astype(int).clip(0, [g.shape[1] - 1, g.shape[0] - 1]); k = (l > 9) & free[m[:, 1], m[:, 0]]; k[np.argsort(-l * k)[120:]] = False; q, l = q[k], np.minimum(l[k], 70)
    if len(l) < 6: return 0., 75 * D, 0.
    n = np.cross(rays(q[:, :2], f, c), rays(q[:, 2:], f, c)); n /= np.linalg.norm(n, axis=1)[:, None] + 1e-12; less = lambda p: 1 - .25 * np.clip(45 - p / D, 0, 60) / 60      # straight down and straight ahead look the same. Nearly always you look down
    Y, P = np.arange(0, 90, 3) * D, np.arange(-45, 82, 3) * D; O = fits(n, l, Y[:, None], P[None], .05) * less(P); best = None
    for _ in range(3):
        i, j = np.unravel_index(O.argmax(), O.shape); y, p = Y[i], P[j]
        for st, sg in ((1, .03), (.35, .018), (.12, .01)): a, b = y + np.arange(-3, 4) * st * D, p + np.arange(-3, 4) * st * D; G = fits(n, l, a[:, None], b[None], sg); s, t = np.unravel_index(G.argmax(), G.shape); y, p = a[s], b[t]
        s = float(fits(n, l, y, p, .012) / l.sum() * less(p))
        if best is None or s > best[2]: best = float(y % (np.pi / 2)), float(min(p, 80 * D)), s
        d = np.abs(np.arange(30) - i); O[np.ix_(np.minimum(d, 30 - d) <= 4, np.abs(np.arange(len(P)) - j) <= 4)] = -1
    return best


# -- two pictures
def same(G, C):
    """Details that are in both. G: how alike all of them are, C: the cosine between the directions they're in. Blocks look the same all over, so only what's in about the right place is looked at"""
    G = np.where(C > WIDE, G, -1); i = G.argmax(1); k = np.arange(len(G)); m = G[k, i]; ok = (G.argmax(0)[i] == k) & (m > .6); H = G.copy(); H[k, i] = -1; ok &= (1 - m) < .72 * (1 - H.max(1)); q = np.flatnonzero(ok); return q, i[q]


def moved(a, b, rng, near=.012):
    """Which way you moved, from the directions the same things are in from both places -> (direction, how many things agree)"""
    c = np.cross(a, b); far = np.linalg.norm(c, axis=1) > .02; w = np.flatnonzero(far)
    if len(w) < 4: return np.zeros(3), int((~far).sum())
    I = rng.choice(w, (80, 2)); T = np.cross(c[I[:, 0]], c[I[:, 1]]); l = np.linalg.norm(T, axis=1); T = T[l > 1e-4] / l[l > 1e-4][:, None]; T = np.r_[T, -T]
    if not len(T): return np.zeros(3), int((~far).sum())
    def ok(T): u, v = np.cross(T[:, None], a[None]), np.cross(T[:, None], b[None]); return (np.abs(T @ c.T) < near * np.maximum(np.linalg.norm(u, axis=2), .1)) & ((v * c).sum(2) > -1e-4) & ((u * c).sum(2) > -1e-4)       # in line with the move, and in front of you both times
    O = ok(T); k = O[:, far].sum(1).argmax(); t, o = T[k], O[k]
    for _ in range(2):
        q = o & far
        if q.sum() < 3: break
        v = np.linalg.eigh(c[q].T @ c[q])[1][:, 0]; v = v * (1 if v @ t >= 0 else -1); z = ok(v[None])[0]
        if (z & far).sum() >= q.sum(): t, o = v, z
    return t, int(o.sum())


def read(root, tid, rest=0.0, stop=lambda: False, say=lambda *a: None):
    """Reads every picture and pair that hasn't been yet and keeps the result"""
    from . import map as maps, tracker
    p = os.path.join(root, "routes", tid + ".npz")
    if not os.path.exists(p): return
    r = tracker.Route.load(p); X = [(q, j, zlib.crc32(j)) for q, j in maps.shown(r)]; V = maps.views(r); old = load(root, tid); pics, links = old; n = len(X); sift = cv2.SIFT_create(700, contrastThreshold=.01); have = {}; rng = np.random.default_rng(1); P = np.array([v[0] for v in V]); t0 = time.time(); changed = False
    def see(i):
        q = have.get(i)
        if q is None:
            v = view(X[i][1]); d = pics.get(X[i][2])
            if v is None: d, q = (0., 75 * D, 0.), (np.zeros((0, 3)), None)
            else:
                g, f, c, free = v; d = d or direction(g, f, c, free); k, s = sift.detectAndCompute(g, free.astype(np.uint8) * 255); a = rays(np.array([x.pt for x in k]).reshape(-1, 2), f, c); a /= np.linalg.norm(a, axis=1)[:, None]
                q = a @ axes(d[0], d[1]), None if s is None else s / (np.linalg.norm(s, axis=1)[:, None] + 1e-6)
            pics[X[i][2]] = d; have[i] = q; have.pop(i - max(GAPS) - 2, None)
        return q
    now = {x[2] for x in X}
    for k in [k for k in pics if k not in now]: del pics[k]; changed = True
    for k in [k for k in links if not (k[0] in now and k[1] in now)]: del links[k]; changed = True
    for j in range(n):
        if stop(): break
        t = time.time(); todo = [g for g in GAPS if g <= j and X[j][0] - X[j - g][0] < 8 and (X[j - g][2], X[j][2]) not in links]
        if X[j][2] not in pics: see(j); changed = True
        for g in todo:
            i = j - g; (a, da), (b, db) = see(i), see(j); o = np.zeros(18, np.float32); changed = True
            if da is not None and db is not None and min(len(da), len(db)) >= 10:
                H = da @ db.T; w = b
                for k in range(4):                       # w: turned round by a quarter more each time
                    w = w if not k else np.c_[w[:, 2], w[:, 1], -w[:, 0]]; q, e = same(H, a @ w.T)
                    if len(q) >= 6: T, m = moved(a[q], w[e], rng); o[k * 4:k * 4 + 4] = *T, m
            if g == 1:                                   # the smaller views in between say roughly how far you turned
                s, e = np.searchsorted(P, X[i][0] - .01), np.searchsorted(P, X[j][0] - .01); z = [maps.seen_turn(V[q][1], V[q + 1][1]) for q in range(s, min(e, s + 12))]; o[16:] = -sum(q[0] for q in z) * D, min((q[1] for q in z), default=0)
            links[X[i][2], X[j][2]] = o
        if changed and j % 60 == 59: keep(root, tid, pics, links); say(j, n, round(time.time() - t0))
        if rest and (todo or changed): time.sleep(rest * (time.time() - t))
    if changed: keep(root, tid, pics, links)


def name(root, tid): return os.path.join(root, "routes", tid + ".way.npz")


def keep(root, tid, pics, links):
    p = name(root, tid); tmp = p + ".tmp.npz"; K = list(links); np.savez(tmp, a=np.array(list(pics), np.uint32), b=np.array(list(pics.values()), np.float32).reshape(-1, 3), c=np.array(K, np.uint32).reshape(-1, 2), d=np.array([links[k] for k in K], np.float32).reshape(-1, 18)); os.replace(tmp, p)


def load(root, tid):
    """-> ({picture: (turn, down, sure)}, {(picture, picture): what links them})"""
    try:
        with np.load(name(root, tid)) as z: return {int(k): tuple(map(float, v)) for k, v in zip(z["a"], z["b"])}, {(int(a), int(b)): v for (a, b), v in zip(z["c"], z["d"])}
    except Exception: return {}, {}


def job(root, tid, rest="0"): cv2.setNumThreads(1); read(root, tid, float(rest))


def reading(tid): return bool(_jobs.get(tid))


def start(S, tid):
    """Reads the pictures in its own program, unless that's going on already. It waits while you play"""
    with _lock:
        if _jobs.get(tid): return
        _jobs[tid] = True
    def go():
        from . import desktop
        from .store import FLAGS
        try:
            bad = 0
            while bad < 2:
                while busy(): time.sleep(5)
                low = {} if os.name == "nt" else dict(preexec_fn=lambda: os.nice(15)); c = subprocess.Popen(desktop.host() + ["-c", "import sys; from obbytracker.shaft import job; job(*sys.argv[1:])", S.root, tid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), creationflags=FLAGS | getattr(subprocess, "IDLE_PRIORITY_CLASS", 0) & ~getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0), **low)
                while c.poll() is None:
                    time.sleep(1)
                    if busy(): c.kill(); c.wait(); break      # it goes on from what it had
                else:
                    if c.returncode: bad += 1; continue
                    break
        except OSError as e: print("map pictures:", e)
        finally: _jobs[tid] = bad >= 2 if "bad" in locals() else False      # if it can't be read, it isn't tried again until the next start
    threading.Thread(target=go, daemon=True).start()


# -- all of it together
def turns(C, pics, links):
    """C: the pictures in order -> the turn of every picture, quarter turns included"""
    n = len(C); base = np.array([pics[c][0] if c in pics else 0. for c in C]); E = {}; at = {c: i for i, c in enumerate(C)}
    for (a, b), o in links.items():
        i, j = at.get(a), at.get(b)
        if i is None or j is None or j <= i: continue
        v = o[3:16:4].astype(float); w = np.sort(v)[:3].mean(); e = np.clip((v - w) / np.sqrt(w + 1) - .5, 0, 8) * .7
        if j == i + 1: s = (12 if o[17] >= 10 else 25 if o[17] >= 5 else 65) * D; d = base[j] - base[i] + np.arange(4) * np.pi / 2 - o[16]; d = (d + np.pi) % (2 * np.pi) - np.pi; e = e + np.log(.9 * np.exp(-.5 * (d / s) ** 2) + .1)
        E[i, j] = e
    for i in range(n - 1):
        if (i, i + 1) not in E: d = base[i + 1] - base[i] + np.arange(4) * np.pi / 2; E[i, i + 1] = -.2 * np.abs((d + np.pi) % (2 * np.pi) - np.pi)
    if n < 3: return base, E, np.zeros(n, int)
    I = (np.arange(4)[None] - np.arange(4)[:, None]) % 4; Q = E[0, 1][I]; B = []
    for i in range(2, n): z = Q[:, :, None] + E[i - 1, i][I][None] + (E[i - 2, i][I][:, None, :] if (i - 2, i) in E else 0); B.append(z.argmax(0)); Q = z.max(0)
    a, b = np.unravel_index(Q.argmax(), Q.shape); K = [b, a]
    for q in B[::-1]: a, b = q[a, b], a; K.append(a)
    K = np.array(K[::-1])
    for _ in range(40):                                  # pictures further apart: does it all fit better with everything after some spot turned?
        G = np.zeros((n + 1, 4))
        for (i, j), e in E.items(): h = (K[j] - K[i]) % 4; g = e[(h + np.arange(4)) % 4] - e[h]; G[i + 1] += g; G[j + 1] -= g
        G = np.cumsum(G, 0)[:n]; i, d = np.unravel_index(G.argmax(), G.shape)
        if G[i, d] < .5: break
        K[i:] = (K[i:] + d) % 4
    return base + K * np.pi / 2, E, K


def straighten(h, known, at, want, sure):
    """Your own turns drift. h: where you faced on every step (left is plus), at/want: the steps of pictures and which way those faced -> h, put in line with them"""
    out = h.copy(); e = np.flatnonzero(np.diff(np.r_[0, known.astype(np.int8), 0]))
    for a, b in zip(e[::2], e[1::2]):
        q = (at >= a) & (at < b); G = np.arange(0, 360, 4) * D
        if not q.any(): continue
        B = max(1, (b - a + 9) // 10); s = np.zeros((B, len(G)))       # every 2 seconds: how well each correction fits. Mostly only quarter turns are certain
        for i, w, c in zip(at[q], want[q], sure[q]): d = (h[i] + G - w + np.pi) % (2 * np.pi) - np.pi; f = (d + np.pi / 4) % (np.pi / 2) - np.pi / 4; s[min(B - 1, (i - a) // 10)] += min(1, c * 3) * (np.exp(-(f / (9 * D)) ** 2) + .25 * np.exp(-(d / (20 * D)) ** 2))
        m = np.abs((G[:, None] - G[None] + np.pi) % (2 * np.pi) - np.pi); cost = np.minimum(m / (18 * D), 2.5); S = s[0]; bk = []
        for v in s[1:]: z = S[:, None] - cost; k = z.argmax(0); bk.append(k); S = z.max(0) + v
        k = int(S.argmax()); W = [k]
        for v in bk[::-1]: k = int(v[k]); W.append(k)
        W = np.unwrap(G[W[::-1]]); out[a:b] += np.interp(np.arange(a, b), a + 5 + 10 * np.arange(B), W)
    return out


def solve(L, G, X, marks, tower, pics, links, cell):
    """L: how long the route is, G: what map.shape found, X: [(position, picture number)], marks: [(position, height)] that are certain
    -> (positions, points with z up). In a tower the middle is at 0, 0"""
    n = len(G["turn"]); near = []; X = [x for x in X if x[1] in pics and pics[x[1]][2] > .1]; C = [x[1] for x in X]
    N = sorted({round(float(p), 2) for p, _ in X if 0 <= p <= L} | {0.0, round(float(L), 2)} | {round(float(p), 2) for p, _ in marks if p <= L}); Z = [N[0]]
    for p in N[1:]:
        if p - Z[-1] < .15 and p < L: continue
        while p - Z[-1] > 1.3: Z.append(Z[-1] + .8)
        Z.append(p)
    P = np.array(Z); m = len(P); dt = np.maximum(np.diff(P), 1e-3); known = G["src"] == 2; h = np.pi / 2 + np.radians(np.r_[0, np.cumsum(G["turn"])[:-1]])
    Y, E, K = turns(C, pics, links) if C else (np.zeros(0), {}, []); pos = np.array([x[0] for x in X]); cells = np.minimum((pos / cell).astype(int), n - 1) if C else np.zeros(0, int); face = np.pi / 2 - Y
    if C: h = straighten(h, known, cells, face, np.array([pics[c][2] for c in C]))
    v = G["move"]; step = np.c_[v[:, 0] * np.cos(h) - v[:, 1] * np.sin(h), v[:, 0] * np.sin(h) + v[:, 1] * np.cos(h)]; way = np.r_[np.zeros((1, 2)), np.cumsum(step, 0)]; grid = np.arange(n + 1) * cell; W = np.stack([np.interp(P, grid, way[:, k]) for k in (0, 1)], 1); ck = np.r_[0, np.cumsum(known)]; share = np.diff(np.interp(P, grid, ck)) * cell / dt
    # every step: where it should go, and how sure that is
    T = []                                               # (from, to, direction, how far, weight, slack)
    idx = lambda p: int(np.abs(P - p).argmin())
    if C:
        node = [idx(p) for p in pos]; at = {c: i for i, c in enumerate(C)}
        for (a, b), o in links.items():
            i, j = at.get(a), at.get(b)
            if i is None or j is None or j <= i or node[j] <= node[i] or node[j] - node[i] > 8: continue
            k = (K[j] - K[i]) % 4; c = o[3:16:4]; t = o[k * 4:k * 4 + 3].astype(float)
            if c[k] < (8 if j - i < 3 else 12) or c[k] < 1.5 * np.partition(c, -2)[-2] or not t.any() or share[node[i]:node[j]].mean() > .5: continue
            a = -K[i] * np.pi / 2; x, z = t[0], t[2]; t = np.array([x * np.cos(a) - z * np.sin(a), x * np.sin(a) + z * np.cos(a), -t[1]])       # quarter turns to the right, seen from above
            T.append((node[i], node[j], t, min(1., c[k] / 40)))
    base = np.zeros((m - 1, 2)); wt = np.zeros(m - 1)
    for i in range(m - 1):
        if share[i] > .5: base[i] = W[i + 1] - W[i]; wt[i] = 1 / (1 + .3 * np.hypot(*base[i])) ** 2
    free = wt == 0; i = np.arange(m - 1); u = W[2:] - W[:-2]; f = (share[1:] > .9) & (share[:-1] > .9); pace = float(np.clip(np.median(np.hypot(*u[f].T) / (P[2:] - P[:-2])[f]), 5, PACE)) if f.sum() > 20 else PACE
    # a step nobody could measure goes on the way the ones around it went: you rarely turn back
    say = np.zeros((m - 1, 2)); say[~free] = base[~free] / np.maximum(np.hypot(*base[~free].T), .5)[:, None]
    for z in T: say[z[0]:z[1]] += z[2][:2] * z[3] * (1 if z[1] - z[0] < 3 else .5)
    wide = [np.stack([np.convolve(say[:, k], g, "same") for k in (0, 1)], 1) for sd in (.8, 2, 5) for g in [np.exp(-.5 * (np.arange(-16, 17) / sd) ** 2)]] if m > 34 else [say]
    u = sum(w * k for w, k in zip(wide, (1, .5, .15))); l = np.hypot(*u.T); u = np.where((l > 1e-3)[:, None], u / np.maximum(l, 1e-3)[:, None], [1.0, 0.0]); far = pace * dt; base = np.where(free[:, None], u * far[:, None], base); wl = np.where(free, 1 / (.5 * far + 1) ** 2, wt)
    x = np.r_[np.zeros((1, 2)), np.cumsum(base, 0)]; A0 = np.zeros((m, m))
    def tie(A, i, j, w): np.add.at(A, (i, i), w); np.add.at(A, (j, j), w); np.add.at(A, (i, j), -w); np.add.at(A, (j, i), -w)
    tie(A0, i, i + 1, wl); R0 = np.zeros((m, 2)); g = base * wl[:, None]; np.add.at(R0, i + 1, g); np.add.at(R0, i, -g)
    hang = None
    if C: f = np.interp(P, pos, np.unwrap(face)); hang = BACK * np.cos(np.interp(P, pos, [pics[c][1] for c in C]))[:, None] * np.stack([np.cos(f), np.sin(f)], 1)      # the camera swings around you when you turn
    for a, b, t, q in T:
        side = max(.2, float(np.hypot(*t[:2]))); far_ = min(pace * (P[b] - P[a]) * (.8 if b - a > 1 else 1), 9 * side / max(.1, abs(t[2]))); g = t[:2] / side * far_ + (hang[b] - hang[a]); w = q / (.35 * far_ + 1.5) ** 2; tie(A0, a, b, w); R0[b] += g * w; R0[a] -= g * w
    A0[np.diag_indices(m)] += 1 / 150 ** 2 if tower else 1 / 50 ** 2; x = np.linalg.solve(A0, R0); out = np.zeros((m, 2))
    for it in range(30 if tower else 0):                 # inside the walls. First gently, so it bends instead of sticking to them
        wall = np.clip(x, -HALF * .9, HALF * .9); out = np.maximum(out * .8, np.where(np.abs(x) > HALF * .9, .002 * 1.3 ** it, 0)); new = np.empty_like(x)
        for k in (0, 1): A = A0.copy(); A[np.diag_indices(m)] += out[:, k]; new[:, k] = np.linalg.solve(A, R0[:, k] + out[:, k] * wall[:, k])
        x = new
    if tower: x = np.clip(x, -HALF, HALF)
    # height: jumps and climbing take you up, and what the pictures say about it counts a bit. Every floor fills its own height
    up = np.zeros(m - 1)
    for a_, b_, at_, sure in G["jumps"]:
        r = 1 if sure else max(1, (b_ - a_) / 1.25); lo, hi = (at_, at_ + .5) if sure else (a_, b_); up += r * np.maximum(0, np.minimum(P[1:], hi) - np.maximum(P[:-1], lo)) / max(.01, hi - lo)
    up = up + .15 * dt; lean = np.zeros(m - 1); k_ = np.zeros(m - 1)
    for z in T: q = slice(z[0], z[1]); lean[q] += z[3] * np.clip(z[2][2], -.8, .9); k_[q] += z[3]
    up = up * np.exp(.9 * lean / np.maximum(k_, 1)); cum = np.r_[0, np.cumsum(up)]; H = np.zeros(m); marks = sorted(marks)
    if len(marks) > 1: mp = np.array([q[0] for q in marks]); H = np.interp(cum, np.interp(mp, P, cum) + np.arange(len(mp)) * 1e-9, [q[1] for q in marks])
    else: H = cum * RATE * L / max(cum[-1], 1e-6)
    return P, np.c_[x, H], dict(pace=pace, T=len(T), free=int(free.sum()), m=m, sure=np.mean([np.diff(np.partition(E[i, i + 1], -2)[-2:])[0] > 1.5 for i in range(len(C) - 1)]) if len(C) > 1 else 0)
