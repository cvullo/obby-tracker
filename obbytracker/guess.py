"""Guesses why a fail happened.

1. Finds your successful tries at the same jump and lines each one up with the fail by the key presses leading into it.
2. Keeps only the tries done the same way (setups differ, and change over time), favouring recent ones.
3. Looks for what was different: jumped sooner or later, turned sooner or later or by another amount, moved a key...
4. Turns those differences into reasons. It starts out with sensible rules and shifts towards what you tell it.

The differences mean the same thing on every jump, so what it learns on one jump carries over to jumps it hasn't seen."""
import numpy as np

HZ = 60
W, A, S, D, FLIP, SHIFT, SPACE, LEFT, RIGHT = range(9)
CUT = np.array([228, 224, 226, 226, 215, 217, 221, 226, 226], np.float32)
BEFORE, AFTER = 4.0, 1.0            # seconds looked at around the moment it went wrong
REASONS = ["Turned too early", "Turned too late", "Wrong angle", "Jumped too early", "Jumped too late",
           "Early jump or bad turn", "Hit my head", "Lodge", "Truss", "Client object"]
FEATS = ["jump_early", "jump_late", "no_jump", "turn_early", "turn_late", "turn_less", "turn_more", "shift_early", "shift_late",
         "move_early", "move_late", "nothing_odd", "both", "hold", "climb", "first_jump", "first_turn", "first_shift"]


class Moves:
    """One run's key presses (60 a second) and camera turning (30 a second). t0 = time of the first sample."""

    def __init__(self, keys, turn, t0, fps=60):
        k = keys if keys.dtype == bool else keys >= CUT
        self.seen = True if keys.dtype == bool else bool(np.median(keys, axis=0).min() > 175 and np.percentile(keys, 20, axis=0).max() < 246)
        if fps != HZ: k = np.repeat(k, HZ // fps, axis=0)
        self.k, self.t0 = k, t0
        y = np.sign(turn[:, 2]) * np.hypot(turn[:, 1], turn[:, 2]) * (np.abs(turn[:, 2]) > np.abs(turn[:, 1]) * .15)
        y = np.where(np.isfinite(y), y, 0); self.y = np.repeat(np.convolve(y, [.25, .5, .25], "same") / 2, 2)
        n = min(len(self.k), len(self.y)); self.k, self.y = self.k[:n], self.y[:n]

    def cut(self, t, before=BEFORE, after=AFTER):
        a = int(round((t - before - self.t0) * HZ)); n = int(round((before + after) * HZ)); b = min(len(self.k), a + n); c = max(0, a)
        if b - c < 1.5 * HZ: return None
        k, y = np.zeros((n, 9), bool), np.zeros(n); k[c - a:b - a] = self.k[c:b]; y[c - a:b - a] = self.y[c:b]
        return k, y


def downs(k): return np.where(k[1:] & ~k[:-1])[0] + 1


def turns(y):
    """Separate turns: [(start, middle, end, degrees)]"""
    out, i, n = [], 0, len(y); on = np.abs(y) > .9            # faster than ~55 degrees a second
    while i < n:
        if not on[i]: i += 1; continue
        j, sg = i, np.sign(y[i])
        while j + 1 < n and (np.sign(y[j + 1]) == sg and on[j + 1] or (j + 5 < n and any(on[j + 1:j + 6] & (np.sign(y[j + 1:j + 6]) == sg)) and abs(y[j + 1:j + 6].sum()) > .5 and np.sign(y[j + 1:j + 6].sum()) == sg)): j += 1
        d = float(y[i:j + 1].sum())
        if abs(d) >= 14:
            c = np.cumsum(np.abs(y[i:j + 1])); out.append((i, i + int(np.searchsorted(c, c[-1] / 2)), j, d))
        i = j + 1
    return out


def line_up(f, m, t, slack=1.6):
    """Best shift of a try so its keys match the run-up of the fail. -> (agreement 0..1, shifted keys, shifted turns)"""
    L = int((BEFORE + AFTER) * HZ); s = int(slack * HZ); big = m.cut(t, BEFORE + slack, AFTER + slack)
    if big is None: return None
    use = [W, A, S, D, SHIFT, SPACE]; end = int((BEFORE - .45) * HZ); fk = f[0][:end][:, use]; best = (-1, 0)
    # held keys and the last two seconds say the most: how you got there may differ, the jump itself is what counts
    wt = np.exp(np.linspace(-(end / HZ) / 1.1, 0, end))[:, None]; hot = wt * np.ones((1, len(use)))
    for o in range(0, 2 * s + 1, 2):
        g = big[0][o:o + end][:, use]; a = (hot * (g & fk)).sum() / max(1e-6, (hot * (g | fk)).sum())
        if a > best[0]: best = (a, o)
    a, o = best
    for q in (o - 1, o + 1):
        if 0 <= q <= 2 * s:
            g = big[0][q:q + end][:, use]; b = (hot * (g & fk)).sum() / max(1e-6, (hot * (g | fk)).sum())
            if b > a: a, o = b, q
    return a, big[0][o:o + L], big[1][o:o + L]


def spread(v, least): return max(least, 1.48 * np.median(np.abs(v - np.median(v)))) if len(v) > 2 else least * 1.4


def pair(a, b, w):
    """Match two lists of moments one to one, in order. -> [(index in a, index in b)]"""
    n, m = len(a), len(b); C = np.zeros((n + 1, m + 1)); P = {}
    for x in range(1, n + 1):
        for y in range(1, m + 1):
            d = abs(a[x - 1] - b[y - 1]); o = [(C[x - 1, y], 0), (C[x, y - 1], 1)]
            if d <= w: o.append((C[x - 1, y - 1] + 1 - .8 * d / w, 2))
            C[x, y], P[x, y] = max(o)
    out = []; x, y = n, m
    while x and y:
        q = P[x, y]
        if q == 2: out.append((x - 1, y - 1)); x -= 1; y -= 1
        elif q == 0: x -= 1
        else: y -= 1
    return out[::-1]


def compare(f, tries):
    """f = (keys, turns) of the fail, tries = [(age rank, Moves, time)]. -> dict of findings"""
    got = []
    for age, m, t in tries:
        x = line_up(f, m, t)
        if x: got.append((x[0] - .01 * min(age, 10), x))
    got.sort(key=lambda g: -g[0]); same = [g[1] for g in got if g[1][0] >= max(.5, (got[0][1][0] if got else 0) - .15)][:5]
    out = dict(n=len(same), match=round(float(np.mean([g[0] for g in same])), 2) if same else 0.0, diffs=[]); B = int(BEFORE * HZ)
    if not same: return out
    lo, hi = B - int(1.7 * HZ), B + int(.45 * HZ); add = out["diffs"].append
    fj = list(downs(f[0][:, SPACE])); J = [list(downs(s[1][:, SPACE])) for s in same]; PJ = [dict(pair(fj, q, .45 * HZ)) for q in J]
    def rel(x, y, k):
        """How much later x (fail) is than y (try k), counted from the last jump both of them made"""
        a = [q for q in fj if q < x - 3 and x - q < 1.9 * HZ and q in fj and fj.index(q) in PJ[k]]
        if not a: return (x - y) / HZ
        return ((x - a[-1]) - (y - J[k][PJ[k][fj.index(a[-1])]])) / HZ
    def note(name, x, v, least):
        if len(v) >= max(1, .6 * len(same)): v = np.array(v); add((name, x / HZ - BEFORE, float(np.median(v)), float(np.median(v) / spread(v, least))))
    for i, x in enumerate(fj):
        if lo <= x <= hi: note("jump", x, [rel(x, J[k][PJ[k][i]], k) for k in range(len(same)) if i in PJ[k]], .03)
    for i, x in enumerate(J[0]):                               # you usually jump here, this time you didn't
        if lo <= x <= B + .1 * HZ and i not in PJ[0].values() and sum(any(abs(q - x) < .25 * HZ for q in z) for z in J) >= .8 * len(J): add(("no_jump", x / HZ - BEFORE, 0.0, 3.0))
    for key, name, least in ((SHIFT, "shift", .06), (W, "move", .07), (A, "move", .07), (S, "move", .07), (D, "move", .07)):
        for up in ((False, True) if key != SHIFT else (False,)):
            g = lambda k: downs(~k[:, key] if up else k[:, key])
            mine = list(g(f[0])); T = [list(g(s[1])) for s in same]; PP = [dict(pair(mine, q, .4 * HZ)) for q in T]
            for i, x in enumerate(mine):
                if lo <= x <= hi: note(name, x, [rel(x, T[k][PP[k][i]], k) for k in range(len(same)) if i in PP[k]], least)
            if key == SHIFT:
                for i, x in enumerate(T[0]):
                    if lo <= x <= B + .1 * HZ and i not in PP[0].values() and sum(any(abs(q - x) < .25 * HZ for q in z) for z in T) >= .8 * len(T): add(("no_shift", x / HZ - BEFORE, 0.0, 3.0))
    # camera: how far round you were at the same moment after the same jump, compared with your other tries
    def after(y, a, n): return np.cumsum(y[a:a + n]) if a + n <= len(y) else None
    for i, x in enumerate(fj):
        ks = [k for k in range(len(same)) if i in PJ[k]]; n = int(.62 * HZ) if i + 1 >= len(fj) else int(min(.8 * HZ, max(.35 * HZ, fj[i + 1] - x)))
        if x > hi or x + n < lo or len(ks) < max(1, .6 * len(same)): continue
        lead = 9; me = after(f[1], max(0, x - lead), n + lead); Q = [after(same[k][2], max(0, J[k][PJ[k][i]] - lead), n + lead) for k in ks]
        if me is None or any(q is None for q in Q): continue
        Q = np.array(Q); mid = np.median(Q, axis=0); total = mid[-1]
        if abs(total) < 22 and abs(me[-1]) < 22: continue
        sg = np.sign(total if abs(total) >= 22 else me[-1]); at = x / HZ - BEFORE + n / HZ / 2
        add(("angle", at, float(sg * (me[-1] - total)), float(sg * (me[-1] - total) / spread(Q[:, -1], 13))))
        half = lambda c, goal: next((i for i, q in enumerate(c * sg) if q >= goal), None)
        if abs(total) >= 22:                                   # when did you get half way round?
            goal = min(abs(total), max(8, sg * me[-1])) / 2; a = half(me, goal); b = [half(q, goal) for q in Q]; b = [q for q in b if q is not None]
            if a is not None and len(b) >= max(1, .6 * len(ks)): b = np.array(b); d = (a - np.median(b)) / HZ; add(("turn", at, float(d), float(d / spread(b / HZ, .045))))
            elif a is None and b: add(("turn", at, .2, 2.5))
    return out


def features(f, cmp):
    z = dict.fromkeys(FEATS, 0.0); c = lambda x: float(np.clip((abs(x) - 1) / 2.5, 0, 1.2)); first = []; sure = float(np.clip((cmp["match"] - .35) / .35, .25, 1))
    for name, at, d, s in cmp["diffs"]:
        # what goes wrong first matters most: later differences are usually just you falling
        w = (1.0 if at < .12 else .45) * sure; v = c(s) * w
        if v <= 0: continue
        k = dict(jump="jump_early" if d < 0 else "jump_late", no_jump="no_jump", shift="shift_early" if d < 0 else "shift_late", no_shift="shift_late",
                 move="move_early" if d < 0 else "move_late", turn="turn_early" if d < 0 else "turn_late", angle="turn_less" if d < 0 else "turn_more")[name]
        z[k] = max(z[k], v)
        if v > .25: first.append((at, name))
    j, t = max(z["jump_early"], z["jump_late"]), max(z["turn_early"], z["turn_late"], z["turn_less"], z["turn_more"])
    z["both"] = min(z["jump_early"], t); z["nothing_odd"] = 1.0 if cmp["n"] and max(j, t, z["shift_early"], z["shift_late"]) < .2 else 0.0
    if first:
        n = min(first)[1]; z["first_jump"] = float("jump" in n); z["first_turn"] = float(n in ("turn", "angle")); z["first_shift"] = float("shift" in n)
    k, y = f; b = int(BEFORE * HZ); q = slice(b - int(1.6 * HZ), b)
    still = k[q].any(axis=0)
    z["hold"] = float(len(downs(k[q][:, SPACE])) == 0 and k[q][:, [W, A, S, D]].any(axis=1).mean() > .8 and np.abs(y[q]).sum() < 25)      # hanging on: lodges
    z["climb"] = float(k[q][:, W].mean() > .92 and len(downs(k[q][:, SPACE])) == 0 and np.abs(y[q]).sum() < 25)
    return np.array([z[n] for n in FEATS])


def _start():
    """Where it starts before you've taught it anything."""
    M = np.zeros((len(REASONS), len(FEATS) + 1)); f = {n: i for i, n in enumerate(FEATS)}; r = {n: i for i, n in enumerate(REASONS)}
    M[:, -1] = [-1.9, -1.9, -1.9, -1.9, -2.3, -2.0, -3.2, -3.0, -3.2, -3.4]
    for a, b, w in (("Turned too early", "turn_early", 2.8), ("Turned too early", "first_turn", .5), ("Turned too late", "turn_late", 2.8), ("Turned too late", "first_turn", .5), ("Turned too late", "turn_less", .4),
                    ("Wrong angle", "turn_less", 2.4), ("Wrong angle", "turn_more", 2.4), ("Jumped too early", "jump_early", 2.8), ("Jumped too early", "first_jump", .5), ("Jumped too late", "jump_late", 2.8), ("Jumped too late", "no_jump", 2.4),
                    ("Early jump or bad turn", "both", 2.6), ("Early jump or bad turn", "jump_early", .8), ("Early jump or bad turn", "nothing_odd", .5), ("Hit my head", "nothing_odd", .8),
                    ("Lodge", "hold", 2.2), ("Lodge", "shift_early", 1.0), ("Lodge", "shift_late", .5), ("Truss", "climb", 2.0)): M[r[a], f[b]] = w
    return M


START = _start(); PULL = 2.0                 # how strongly it holds on to the starting rules
sig = lambda x: 1 / (1 + np.exp(-np.clip(x, -30, 30)))


def fit(X, Y, start, pull, tries=12):
    """Logistic fit that starts from, and is held near, some starting weights"""
    w = start.copy(); P = np.full(len(w), float(pull)); P[-1] *= 2
    for _ in range(tries):
        p = sig(X @ w); d = np.linalg.solve((X * (p * (1 - p))[:, None]).T @ X + np.diag(P), X.T @ (p - Y) + P * (w - start)); w = w - d
        if np.abs(d).max() < 1e-3: break
    return w


class Teacher:
    """Learns from every reason you give. It's worked out again from all your current reasons each time,
    so changing a reason also undoes what the old one taught it."""

    def __init__(self, examples):
        """examples: [(features, [reasons], tower, position)]"""
        self.ex = [e for e in examples if any(r in REASONS for r in e[1])]; self.M = START.copy(); self.pull = PULL
        if not self.ex: return
        X = np.array([np.append(e[0], 1) for e in self.ex]); Y = np.array([[float(r in e[1]) for r in REASONS] for e in self.ex]); n = len(X)
        if n >= 12:                                # how far to trust your examples over the rules: whatever would have guessed your past reasons best
            part = np.arange(n) % min(n, 8); best = None
            for q in (1.0, 3.0, 10.0, 40.0):
                loss = 0
                for f in range(part.max() + 1):
                    a, b = part != f, part == f
                    for i in range(len(REASONS)):
                        z = np.clip(sig(X[b] @ fit(X[a], Y[a, i], START[i], q, 6)), 1e-3, 1 - 1e-3); loss -= (Y[b, i] * np.log(z) + (1 - Y[b, i]) * np.log(1 - z)).sum()
                if best is None or loss < best[0]: best = (loss, q)
            self.pull = best[1]
        self.M = np.array([fit(X, Y[:, i], START[i], self.pull) for i in range(len(REASONS))])

    def guess(self, x, tower=None, pos=None):
        p = sig(self.M @ np.append(x, 1)); near = [e for e in self.ex if e[2] == tower and abs(e[3] - pos) <= 3] if tower else []
        if near:                                  # what usually goes wrong at this very jump
            c = np.array([sum(r in e[1] for e in near) for r in REASONS], float); a = len(near) / (len(near) + 3.0); p = p * (1 - .5 * a) + .5 * a * c / len(near)
        return p


def did(f):
    """What you did around the fail, without anything to compare it with. -> {jump: seconds before it went wrong, turn: degrees after that jump} (None = didn't)"""
    k, y = f; b = int(BEFORE * HZ); J = [j for j in downs(k[:, SPACE]) if b - 1.2 * HZ <= j <= b + .25 * HZ]; j = J[-1] if J else None; a = (j if j is not None else b - int(.6 * HZ)) - 6
    T = [d for s, _, e, d in turns(y) if e >= a and s <= b + .3 * HZ]; return dict(jump=None if j is None else round((b - j) / HZ, 2), turn=round(max(map(abs, T))) if T else 0)


def rough(d):
    """A first guess from that alone, for jumps you haven't made yet. Only what your own reasons have shown to be likely"""
    if d["jump"] is None: return "Lodge" if d["turn"] < 40 else "Wrong angle"
    return "Turned too early" if d["turn"] >= 80 else "Wrong angle" if d["turn"] >= 25 else "Early jump or bad turn"


NF0 = np.array([1.2, 1.0, .3, -3.0, -2.6])


def nf_features(f):
    """Small drop, back up quickly, nothing done differently, ended the run"""
    x = f.get("x"); return np.array([np.exp(-(f["pos"] - f["to"]) / 2.5), np.exp(-f.get("back", 99) / 4), float(x[FEATS.index("nothing_odd")]) if x else 0.0, float(f["ended"]), 1.0])


class NotFail:
    """Learns what isn't a fail from the ones you mark, compared with the ones you gave a reason."""

    def __init__(self, yes, no):
        self.n = len(yes); self.w = NF0.copy()
        if yes: self.w = fit(np.array([nf_features(f) for f in yes + no]), np.array([1.0] * len(yes) + [0.0] * len(no)), NF0, 1.0)

    def chance(self, f): return float(sig(nf_features(f) @ self.w)) if self.n else 0.0


def say(cmp):
    """The differences in plain words, biggest and earliest first."""
    out = []; seen = set()
    for name, at, d, s in sorted(cmp["diffs"], key=lambda x: (x[1] > .12, -min(abs(x[3]), 6))):
        if abs(s) < 1.9 or name in seen or name == "move": continue
        seen.add(name); ms = f"{abs(d):.2f}s"
        out.append(dict(jump=f"jumped {ms} {'sooner' if d < 0 else 'later'} than usual", no_jump="didn't jump where you usually do", shift=f"pressed shift {ms} {'sooner' if d < 0 else 'later'}", no_shift="didn't press shift where you usually do",
                        turn=f"turned {ms} {'sooner' if d < 0 else 'later'}", angle=f"turned about {abs(d):.0f}° {'less' if d < 0 else 'more'}")[name])
    return out[:3]
