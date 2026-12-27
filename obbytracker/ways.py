"""The different ways you do the same jump, told apart by your keys and how you turn right around the jump, and how often each one works."""
import numpy as np
from . import guess
from .guess import HZ, W, A, S, D, FLIP, SHIFT, SPACE, LEFT, RIGHT

NAMES = "WASD"; WIDE = 2.0    # spots this close together (seconds of climbing) are the same jump
FAR = .55                     # how different two tries can be and still be the same way
LEAST = 3                     # tries before something counts as a way of doing it


def look(m, t):
    """What you did around the jump you made at about this time. -> numbers to compare, or None if there was no jump or it wasn't recorded"""
    a = int((t - m.t0) * HZ); J = [d for d in guess.downs(m.k[:, SPACE]) if a - 1.6 * HZ <= d <= a + .3 * HZ]
    if not J or not m.seen: return None
    j = int(J[-1])
    if j < HZ or j + int(.8 * HZ) > len(m.k): return None
    k, y = m.k, m.y; f = lambda x, a, b: x[j + int(a * HZ):j + int(b * HZ)]
    air = f(k, -.1, .5)[:, [W, A, S, D]].mean(0); run = f(k, -.8, -.15)[:, [W, A, S, D]].mean(0); tap = lambda c, a, b: float(f(k, a, b)[:, c].any())
    return np.array([*air, *(.6 * run), .7 * tap(SHIFT, -1, .4), .7 * tap(FLIP, -.6, .5), .5 * tap(LEFT, -.6, .5), .5 * tap(RIGHT, -.6, .5), .5 * np.clip(f(y, -.6, .1).sum() / 45, -1, 1), .6 * np.clip(f(y, .1, .8).sum() / 60, -1, 1)])


def apart(a, b): return float(np.sqrt(((a - b) ** 2).sum()))


def group(X):
    """Puts tries that were done alike together, closest first. -> lists of indexes, biggest first"""
    G = [[i] for i in range(len(X))]; D_ = np.array([[apart(a, b) for b in X] for a in X]) if X else np.zeros((0, 0))
    while len(G) > 1:
        d, i, j = min((float(D_[np.ix_(a, b)].mean()), i, j) for i, a in enumerate(G) for j, b in enumerate(G) if i < j)
        if d > FAR: break
        G[i] += G.pop(j)
    return sorted(G, key=len, reverse=True)


def name(X):
    """Says a way in words: the keys, then the camera"""
    v = np.median(X, axis=0); air = [n for n, x in zip(NAMES, v[:4]) if x > .45]; run = [n for n, x in zip(NAMES, v[4:8] / .6) if x > .3]; out = "+".join(air) or "No keys"
    if run and set(run) - set(air): out = "+".join(run) + ", then " + out
    t = v[12] / .5 * 45 + v[13] / .6 * 60; more = []
    if v[8] > .3: more.append("shift lock")
    if v[9] > .3: more.append("flip")
    if v[10] > .2 or v[11] > .2: more.append("camera keys")
    a, b = v[12] / .5 * 45, v[13] / .6 * 60; more.append(f"turning {'right' if t > 0 else 'left'}" if abs(t) >= 25 else f"turning {'right' if a > 0 else 'left'} and back" if min(abs(a), abs(b)) >= 15 and a * b < 0 else "hardly turning")
    return out + ", " + ", ".join(more)


def fails(db, tid):
    """[(which recording, time it was last known climbing, position)] of everything that counts as a fail in this tower, real and practice"""
    out = [(f["run"], f["t"], f["pos"]) for f in db["fails"].values() if f["tower"] == tid and not f["hidden"]]; ok = db["towers"][tid]["ok_drops"]
    for r in db.get("pruns", {}).values():
        if r["tower"] == tid: out += [(r["prac"], r["start"] + x[0], x[1]) for x in r["falls"] if x[2] is None or len(x) > 3 or not any(abs(a - x[1]) < 2.5 and abs(b - x[2]) < 2.2 for a, b in ok)]
    return out


def moments(db, tid, K, F):
    """The seconds of a practice run worth reading: around its fails, and around getting past spots you've failed before. -> [(from, to)]"""
    W = [(a - 3, min(b, a + 4) + 1.2) for a, b, p in F]; K = list(K); hard = sorted(p for *_, p in fails(db, tid)); spots = []
    for p in hard:
        if spots and p - spots[-1][0] <= WIDE: spots[-1][1] += 1
        else: spots.append([p, 1])
    for (a, p), (b, q) in zip(K, K[1:]):
        if b - a < 8 and any(n >= 2 and p <= s + 1 and q > s - 1 for s, n in spots): W.append((a - 2.4, b + 1.8))
    return W


def jumps(db, lib, tid):
    """Every jump in this tower you've done in at least two ways. -> [dict(pos, ways=[dict(name, n, made)], n, made)]"""
    bad = {}
    for rid, t, p in fails(db, tid): bad.setdefault(rid, []).append((t, p))
    ids = [r["id"] for r in db["runs"].values() if r["tower"] == tid] + list({r["prac"] for r in db.get("pruns", {}).values() if r["tower"] == tid}); J = []        # every jump recorded: position, time, what you did, did it work
    for rid in ids:
        for m, K in lib.run(rid):
            if not m.seen or len(K) < 2: continue
            T, Q = K[:, 0], K[:, 1]; B = sorted(bad.get(rid, ())); done = set(); ts = [m.t0 + d / HZ for d in guess.downs(m.k[:, SPACE])]
            for t, p in B:                               # the last jump before it went wrong
                back = min([x for x, q in zip(T, Q) if x > t and q < p - .8], default=t + 1.6); c = [x for x in ts if t - 1.6 < x < min(back, t + 2.5)]
                if c: x = look(m, c[-1]); done.update(y for y in ts if t - 3 < y < back + .2); x is not None and J.append((p, c[-1], x, 0))
            for t in ts:
                if t in done: continue
                i = int(np.searchsorted(T, t))
                if not 0 < i < len(T) or T[i] - T[i - 1] > 6 or Q[i] < Q[i - 1] - .5: continue
                q = float(np.interp(t, T, Q)); on = (T > t) & (T < t + 7) & (Q > q + 1.2)
                if not on.any() or any(0 < b - t < T[np.argmax(on)] - t + .5 for b, _ in B): continue
                x = look(m, t); x is not None and J.append((q, t, x, 1))
    spots = []
    for p in sorted(j[0] for j in J if not j[3]):
        if spots and p - spots[-1][0] <= WIDE: spots[-1].append(p)
        else: spots.append([p])
    out = []
    for s in spots:
        if len(s) < 2: continue
        p = float(np.median(s)); near = [j for j in J if (abs(j[0] - p) <= WIDE / 2 + .2 if not j[3] else -.6 <= j[0] - p <= .9)]; near.sort(key=lambda j: j[1]); one = []
        for j in near:                                   # one jump each time you came past
            if one and j[1] - one[-1][1] < 1.1 and j[3] == one[-1][3] == 1:
                if abs(j[0] - p) < abs(one[-1][0] - p): one[-1] = j
            else: one.append(j)
        one = one[-150:]; G = group([j[2] for j in one]); big = [g for g in G if len(g) >= LEAST]
        if len(big) < 2: continue
        names = [name([one[i][2] for i in g]) for g in big]
        out.append(dict(pos=round(p, 1), n=len(one), made=sum(j[3] for j in one), ways=[dict(name=x if names.count(x) == 1 else f"{x} ({names[:k].count(x) + 1})", n=len(g), made=sum(one[i][3] for i in g), last=max(one[i][1] for i in g)) for k, (g, x) in enumerate(zip(big, names))]))
    return out
