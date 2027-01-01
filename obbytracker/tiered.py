"""Tiered obbies: short ones, each in a game of its own. They have no run timer, no name on screen and no floors, so everything comes from
recognizing the obby itself. A run starts at the beginning and ends when you're back there, back at a checkpoint of yours, or at the end.

Positions are seconds of clean climbing, the same as in towers. In the saved data a tiered is a tower whose game is "tiered" and whose floors are its stages."""
import json, os, re, threading, uuid
import numpy as np
from . import tracker

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tiered.json"), encoding="utf8") as _f: LIST = json.load(_f)
BEGIN = 3.0             # everything up to here is the beginning: walking to the first jump, or a checkpoint on it
HOP = .6                # the first jump is this far in. Having got there and then standing at the start again means you fell
DROP = 2.0              # losing less than this could just as well be a view that looks like one a bit lower
GOT = 1.5               # a try has to get this far to be one
SPAN = 4.0              # matches from the last few seconds have to agree with each other
SAME = .99              # as in practice.py: a checkpoint puts you back at exactly the same picture
TAPE = 900              # pictures in one of the files with the last runs, 3 minutes
BLIND = 8.0             # climbing for longer than this without seeing anything it knows: who knows what happened there

key = lambda s: re.sub(r"[\W_]", "", str(s).lower())


def fps_name(name, fps):
    """Stargazing at 60 is just Stargazing. Above that it gets its FPS behind it, and from 144 it's all 144+"""
    fps = int(fps or 60); return name if fps <= 60 else f"{name} ({'144+' if fps >= 144 else fps} fps)"


def to_tier(d):
    """What a rating on the tower scale is as a tier"""
    P, Q = zip(*LIST["scale"]); return round(float(np.interp(d, P, Q)) if d <= P[-1] else Q[-1] + (d - P[-1]) * 1.3, 2)


def to_tower(t):
    P, Q = zip(*LIST["scale"]); Q = list(np.maximum.accumulate(np.array(Q) + np.arange(len(Q)) * 1e-6)); return round(float(np.interp(t, Q, P)) if t <= Q[-1] else P[-1] + (t - Q[-1]) / 1.3, 2)


def rated(name, fps):
    """-> (tier, tower rating, which of those are estimates: t, d, both or none)"""
    fps = int(fps or 60); L = [e for e in LIST["obbies"] if key(e["name"]) == key(name)]; same = lambda a, b: min(a, 144) == min(b, 144)
    e = next((e for e in L if same(e["fps"], fps)), None)
    if e: return e["t"], e["d"], e.get("est", "")
    if not L: return None, None, ""
    e = min(L, key=lambda e: abs(e["fps"] - fps)); ease = lambda f: LIST["drop"] * (min(f, 144) - 60) / 84       # every bit of FPS above 60 makes it a little easier
    d = round(e["d"] + ease(e["fps"]) - ease(fps), 2); return to_tier(d), d, "td"


def eased(d, a, b):
    """How hard something rated d at a FPS is at b FPS"""
    ease = lambda f: LIST["drop"] * (max(60, min(f or 60, 144)) - 60) / 84; return round(d + ease(a) - ease(b), 2)


def agree(a, b):
    """Could you have been at a and then at b? (time, position)"""
    dt, dq = b[0] - a[0], b[1] - a[1]; return -1.2 <= dq <= 2.2 * dt + 1.5


class Climb:
    """Follows you through one obby. step() gives back what happened:
    ("start", when, from)                                 a real run got going
    ("fail", when, position, landed, landed at, ended)    you fell in it
    ("end", why, when, sure, [(t, position)])             it's over: reset, checkpoint, noclip, win, left. sure: whether all of it was seen
    ("practice", run)                                     a practice run is over, looks like the ones from practice.py"""

    def __init__(self, route, stages=(), end=None, lower=False, sure=tracker.SURE):
        """stages: [(where it starts, has a checkpoint?)]. end: where the obby ends. lower: can you fall onto a lower part and go on from there?"""
        self.route, self.stages, self.lower, self.sure = route, list(stages), lower, sure; self.end_at = min(end or 1e9, route.length)
        self.raw = []; self.at = None; self.run = None; self.now = 0.0; self.out = []; self.blank = []; self.learned = []; self.seen = []; self.active = 0.0; self.tool = 0; self.hits = 0; self.moved = 0.0

    # -- one picture
    def step(self, f):
        t = f["t"]; dt = min(1.0, t - self.now) if self.now else 0; self.now = t; self.out = []; go = f.get("go") is not False and not f.get("idle")
        if go: self.active = t; self.moved += dt
        near = self.at[1] if self.at and t - self.at[0] < 3 else None; q, s = self.route.locate(f["feat"], near)
        if f.get("tool") and self.run and self.run["on"]: self.run["doubt"].add("tool")
        if q is not None and s >= self.sure:
            q = float(q); self.raw = [x for x in self.raw if t - x[0] <= SPAN] + [(t, q, s)]; self.match(t, q, s, f)
        elif go and len(f["feat"].des) >= 60: self.blank = self.blank[-60:] + [f]
        self.seen = self.seen[-400:] + [(t, q if s >= self.sure else None, f["feat"].thumb)]
        return self.out

    def group(self, t, q):
        """The matches that lead up to this one"""
        g = [(t, q)]
        for x in reversed(self.raw[:-1]):
            if agree(x, g[0]) and agree(x, (t, q)): g.insert(0, x[:2])
        return g

    def match(self, t, q, s, f):
        g = self.group(t, q); n = len(g); long = t - g[0][0]; a = self.at
        if a is None or t - a[0] > 60:                   # where are you to begin with?
            if n >= 3: self.hits += n; self.arrive(g, None)
            return
        if q <= .9 and self.run and self.again(t): return
        if q <= a[1] + 2.2 * (t - a[0]) + 1.5 and q >= self.peak() - DROP:
            if a[1] - q > 1.2 and n < 3: return
            self.fill(a, (t, q), n >= 3 and self.firm(a)); self.at = (t, q); self.hits += 1; return self.onward(t, q, n)
        if q > a[1]:                                     # further than you could have climbed
            old = [x for x in self.raw if x[0] >= g[0][0] and agree(a, x)]
            if n >= 6 and long >= 1.0 and not old: self.jumped(a, g)
            return
        deep = self.peak() - g[0][1]; still = [x for x in self.raw if x[0] > g[0][0] and x[1] > self.peak() - DROP and agree(a, x)]      # still seen where you were
        if not still and (n >= 4 and long >= .55 and deep >= 4 or n >= 6 and long >= 1.0 or n >= 3 and long >= .4 and g[0][1] <= BEGIN): self.fell(g)      # the beginning is where a fall usually takes you

    def again(self, t):
        """Did you fall on one of the first jumps? That's so little climbing that the rules for other falls don't see it. You were further along, out of sight for a moment, and then you set off from the start again"""
        r = self.run; p = r["peak"][1]; L = [x for x in self.raw if x[1] <= .9 and t - x[0] < 1.8]; up = [x[0] for x in self.raw if x[1] > L[0][1] + HOP - .1 and x[0] < L[0][0]] + [x[0] for x in r["K"] if x[1] > L[0][1] + HOP - .1 and x[0] < L[0][0]]
        if len(L) < 2 or L[0][1] > .5 or p - L[0][1] < HOP or not up or L[0][0] - max(up) < .8 or any(x[1] > .9 for x in self.raw if x[0] > L[0][0]): return False
        r["K"] = [x for x in r["K"] if x[0] < L[0][0]] or r["K"][:1]
        if not r["on"]:
            r["on"] = True
            if r["real"]: self.out.append(("start", r["t0"], r["first"]))
        self.fell([x[:2] for x in L]); return True

    def peak(self): return self.run["peak"][1] if self.run else self.at[1] if self.at else 0.0

    # -- what happened
    def arrive(self, g, was):
        """You're somewhere, and didn't climb there"""
        t, q = g[0]; early = was is None and BEGIN < q <= 6        # the first thing it recognized is just past the beginning, so you probably came from there
        r = dict(id=uuid.uuid4().hex[:8], real=early or self.at_begin(t, q, was), t0=t, first=q, peak=(t, q), K=list(g), doubt={"begin"} if early else set(), falls=[], on=False, last=g[-1])
        if r["real"] and was is not None: self.learned += [(max(0.0, q - (t - f["t"])), f["feat"], f.get("jpg") or b"") for f in self.blank if t - q - .3 < f["t"] < t]      # what it looked like on the way there from the beginning
        if r["real"] and was is not None: self.spot(t, q)
        self.run = r; self.at = g[-1]; self.blank = []
        for x in g: self.onward(x[0], x[1], 3, False)

    def spot(self, t, q):
        """What you see between coming back and the first place it knows: where you stand at the start. Falling looks different every time, so only
        what was there on two occasions is believed. These places are before 0"""
        o = self.route.off; new = [(q - (t - f["t"]), f["feat"], f.get("jpg") or b"") for f in self.blank if -1.5 < q - (t - f["t"]) < 0]; old = []
        for p, f, j in new:
            i, s = o.find(f, None, 8)
            if i is not None and s >= tracker.SURE: self.learned.append((p, f, j)); old.append(i)
        self.learned += [(o.pos[i], o.feats[i], o.jpgs[i]) for i in set(old)]
        for p, f, j in new: o.put(p, f, j)
        if len(o) > 240:
            v = tracker.Views(); [v.put(*x) for x in list(zip(o.pos, o.feats, o.jpgs))[-160:]]; self.route.off = v

    def at_begin(self, t, q, was):
        """Is this the beginning? Recognized a little late you could already be past it"""
        return q <= BEGIN or q <= 6 and was is not None and t - was >= q

    def onward(self, t, q, n, add=True):
        r = self.run
        if not r: return
        gap = t - r["last"][0]
        if r["on"] and gap > BLIND and r["real"] and q < self.end_at + 9 and self.moved_since(r["last"][0]) > BLIND: r["doubt"].add("blind")
        if add: r["K"].append((t, q))
        r["last"] = (t, q)
        if q > r["peak"][1] and (n >= 2 or q < r["peak"][1] + .5): r["peak"] = (t, q)       # one picture on its own could be a mix-up
        if not r["on"] and r["peak"][1] - r["first"] >= GOT:
            r["on"] = True; a, b = next(((a, b) for a, b in r["K"] if b - r["first"] >= .6), (t, q)); r["t0"] = max(r["t0"], a - (b - r["first"]) - .2); r["act"] = self.moved      # standing around before it doesn't count
            if r["real"]: self.out.append(("start", r["t0"], r["first"]))
        if r["on"] and q >= self.end_at - .6 and sum(x[1] >= self.end_at - .6 for x in r["K"][-5:]) >= 3: self.over("win", next(a for a, b in r["K"] if b >= self.end_at - .6)); self.run = None

    def moved_since(self, t):
        v = [x for x in self.seen if x[0] >= t]; return sum(min(1.0, b[0] - a[0]) for a, b in zip(v, v[1:]) if float(a[2] @ b[2]) < .995)

    def fell(self, g):
        r = self.run; t, q = g[0]; self.raw = [x for x in self.raw if x[0] >= t]
        if not r: return self.arrive(g, self.at[0])
        a, p = r["peak"]; a = max([x[0] for x in r["K"] if x[1] >= p - 1.2], default=a); begin = self.at_begin(t, q, a); mine = not begin and self.checkpoint(q); same = not begin and self.exact(t, q, a)
        if r["real"]:
            if not r["on"]: return self.arrive(g, a)
            if self.near_end(t): r["doubt"].add("end"); self.over("win", a); return self.arrive(g, a)
            if not begin and (mine or self.lower and not same):          # the obby's own checkpoint, or you landed lower and can go on
                self.out.append(("fail", a, p, t, q, False)); r["falls"].append([a, p, q]); r["peak"] = (t, q); r["K"] += g; r["last"] = self.at = g[-1]; self.blank = []; return
            self.out.append(("fail", a, p, t, 0.0, True)); self.over("reset" if begin else "checkpoint", t)
            return self.arrive(g, a)
        if r["on"]: r["falls"].append([a, p, q] + ["cp"] * (not begin))
        if begin or q < r["first"] - 1.5: self.over("reset" if begin else "fell", t); return self.arrive(g, a)
        r["top"] = max(r.get("top", 0), p); r["peak"] = (t, q); r["K"] += g; r["last"] = self.at = g[-1]; self.blank = []

    def checkpoint(self, q):
        """Does a stage you've reached with a checkpoint start here?"""
        return any(c and abs(q - s) <= 2.5 for s, c in self.stages if s is not None)

    def exact(self, t, q, before):
        A = [p for a, b, p in self.seen if t - .1 <= a <= t + .8]; B = [p for a, b, p in self.seen if a < before - .3]
        return bool(A and B) and float((np.array(A) @ np.array(B).T).max()) >= SAME

    def jumped(self, a, g):
        """Further up without climbing there: noclip, or back to a checkpoint that's higher up"""
        r = self.run; self.raw = [x for x in self.raw if x[0] >= g[0][0]]
        if r and r["on"]: self.over("noclip", a[0])
        self.run = None; self.arrive(g, None); self.run["real"] = False if g[0][1] > BEGIN else self.run["real"]

    def near_end(self, t):
        """You were about to finish, and then it didn't recognize anything for a while: falling back doesn't take that long, so you could have made it"""
        a, p = self.run["peak"]; return p >= self.end_at - 4 and t - a > 6

    def leave(self, why="left"):
        """It's out of sight: you left, or something else is in front"""
        self.out = []
        r = self.run
        if r and r["on"] and r["real"] and why != "cut" and self.near_end(self.now): r["doubt"].add("end"); self.over("win", r["peak"][0])
        elif r and r["on"]: self.over(why, self.now)
        self.run = self.at = None; self.raw = []; return self.out

    def over(self, why, t):
        r = self.run
        if not r["on"]: return
        if r["real"]: self.out.append(("end", why, t, not r["doubt"], r["K"])); return
        p = max(r.get("top", 0), r["peak"][1]); K = r["K"]; a = r["t0"]
        if why == "win": why = "top"
        elif why == "checkpoint": why = "fell"
        self.out.append(("practice", {"id": r["id"], "start": a, "length": round(max(.1, t - a), 1), "from": round(r["first"], 1), "best": round(p, 1), "end": why,
                         "line": [[round(x - a, 1), round(y, 1)] for x, y in K[::max(1, len(K) // 150)] if x >= a - .1], "falls": [[round(x[0] - a, 1), round(x[1], 1), round(x[2], 1), *x[3:]] for x in r["falls"]], "clips": []}))

    # -- getting better at it
    def firm(self, a):
        """Did other matches around then agree with that one?"""
        return sum(agree(x, a) if x[0] <= a[0] else agree(a, x) for x in self.raw if x[0] <= a[0] + .01) >= 3

    def fill(self, a, b, sure=True):
        """Views it didn't know between two places it did, with a normal climb in between: that's how those places look too"""
        dt, dq = b[0] - a[0], b[1] - a[1]
        if sure and self.blank and dt <= 4 and dq >= .3 and .4 < dq / dt < 1.8: self.learned += [(a[1] + (f["t"] - a[0]) * dq / dt, f["feat"], f.get("jpg") or b"") for f in self.blank if a[0] < f["t"] < b[0]]
        self.blank = []

    def known(self, tail=None):
        k = self.run["K"] if self.run else []; return k[-tail:] if tail else list(k)

    @property
    def pos(self): return self.at[1] if self.at else None


class Which:
    """Works out which of the obbies it knows you're in. Two can share a look, so it waits until one clearly fits"""

    def __init__(self, routes): self.routes = routes; self.got = {t: [] for t in routes}; self.turn = 0

    def step(self, t, feat):
        """-> the obby, or None as long as that isn't clear"""
        ids = list(self.routes)
        for tid in (ids if len(ids) <= 3 else [ids[(self.turn + i) % len(ids)] for i in range(3)]):
            q, s = self.routes[tid].locate(feat)
            if s >= tracker.SURE: self.got[tid] = [x for x in self.got[tid] if t - x[0] < 12] + [(t, float(q), s)]
        self.turn += 3; n = {k: max((sum(agree(a, x) if a[0] <= x[0] else agree(x, a) for a in v) for x in v), default=0) for k, v in self.got.items()}; L = sorted(n.values(), reverse=True) + [0]
        return max(n, key=n.get) if L[0] >= 4 and L[0] >= 2 * L[1] + 1 else None


class Past:
    """A run that's over, for what only needs to know where you were"""
    def __init__(self, K): self.K = list(K)
    def known(self, tail=None): return self.K[-tail:] if tail else list(self.K)


class Watch:
    """Live tracking in tiereds. L is the Live it belongs to. It takes over while there's no tower timer on screen"""

    def __init__(self, L): self.L = L; self.pick = None; self.clock = 0.0; self.p = None; self.tape = []; self.n = 0; self.fps = None; self.fresh()

    def fresh(self): self.tid = self.c = self.which = None; self.early = []; self.rest = None; self.since = None; self.lost = self.told = False

    def mine(self): S = self.L.S; return list({S.home(t): t for t in S.of("tiered") if S.ready(t)}.values())       # two that share a map look the same, so one of them is enough

    @property
    def lesson(self): le = self.L.lesson; return bool(le and self.L.S.is_tiered(le["tid"]))

    def on(self, t):
        """Is it this one's turn? t: now"""
        L = self.L; return t - self.clock > 5 and not (L.run and not L.run.get("tier")) and not L.prac and (self.lesson or not L.lesson and bool(self.mine()))

    def look(self, t):
        """How vision.look should see this picture. Looking for a timer at every size costs as much as all the rest, so in an obby it knows that's only done every few seconds"""
        self.n += 1; return 0 if not self.on(t) else 2 if self.tid and self.n % 15 else 1

    def choose(self, tid):
        """You said which one it is"""
        self.over(); self.pick = tid; self.L.say("told it's", tid and self.L.S.db["towers"][tid]["name"])

    def version(self, fps):
        """You're playing at this FPS, measured while you play. Call it as often as you like: it only does something when that's another version than the one
        it's counting for, and then the session goes there and this goes on in it. -> the obby it's in now"""
        from .links import usual
        L, S = self.L, self.L.S; self.fps = fps = usual(fps)
        if not self.tid or self.told: return self.tid
        with S.lock:
            to = S.version_at(self.tid, fps)
            if to and S.home(to) != S.home(self.tid): return self.tid       # with a map of its own it has to recognize that one by itself
            if S.db["sessions"].get(L.sid, {}).get("tower") == self.tid: to = S.set_version(L.sid, fps)
            elif self.p["id"] in S.db["practice"]: to = S.set_version(self.p["id"], fps)
            else: to = to or S.version_make(self.tid, fps)
            return self.now_in(to)

    def now_in(self, to, told=False):
        """The session going on is in another version now, with the same map. told: you said so"""
        L = self.L; self.told = self.told or told
        if self.tid and to != self.tid: L.say("now in", L.S.db["towers"][to]["name"]); self.tid = self.p["tower"] = L.tid = to; self.pick = self.pick and to
        return to

    def step(self, t, f):
        L, S = self.L, self.L.S
        if self.lesson: L.status = "practice"; L.timer = None; L.lesson_add(f); return
        if self.rest is None: self.rest = tracker.Idle(t); self.since = t; self.which = Which({i: S.route(i) for i in self.mine()})
        f["idle"] = self.rest.step(t, f["feat"], f.get("go"), L.away)
        if self.tid is None:
            self.early = self.early[-40:] + [f]; got = self.pick or self.which.step(t, f["feat"])
            if not got:
                if f["idle"]: self.since += .2
                self.lost = t - self.since > 25; L.status = "waiting"; L.timer = None; return
            if not self.pick: got = S.which(got, self.fps)
            self.tid = got; self.lost = False; self.c = S.climb(got, 16 if self.pick else tracker.SURE); L.say("in", S.db["towers"][got]["name"], "picked" if self.pick else "recognized")
            self.p = dict(id=uuid.uuid4().hex[:8], tower=got, start=t, last=t, secs=0.0)
            L.clear(); L.tid = got; L.rest = self.rest
            for x in self.early[-25:-1]: self.take(x)
        self.c.route = S.route(self.tid); self.take(f); p = self.p; self.tape.append(f)
        if len(self.tape) >= TAPE: self.keep()
        if self.c.learned and len(self.c.learned) >= 15: self.teach()
        if p["last"] - p.get("flushed", p["start"]) > 480: L.practice_flush(p)
        a = self.c.at[0] if self.c and self.c.at else self.p["start"]
        if not self.pick and f["idle"] == 0 and t - a > 75: L.say("lost sight of", self.tid); self.over()

    def take(self, f):
        L, c, t = self.L, self.c, f["t"]; p = self.p; d = min(1.0, max(0, t - p["last"])); p["last"] = t
        for e in c.step(f): self.event(e)
        r = c.run; real = not r or r["real"]; L.status = "tracking" if real else "practice"; L.pos = c.pos
        if L.run: L.last = (t, t - L.run["off"]); L.timer = L.last[1]; L.fo = c; round(t * 5) % 5 or L.tally()
        else: L.timer = None
        if r and r["on"] and not real and not f.get("idle"): p["secs"] += d

    def event(self, e):
        L, S = self.L, self.L.S; tid = self.tid
        if e[0] == "start":
            if L.sid is None or S.db["sessions"].get(L.sid, {}).get("tower") != tid: L.sid = S.session(tid, e[1])
            rid = uuid.uuid4().hex[:8]; L.run = dict(off=e[1], id=rid, sid=L.sid, tier=True); L.last = (max(e[1], self.p["last"]), 0.0); L.fo = self.c
            with S.lock: S.db["runs"][rid] = dict(id=rid, session=L.sid, tower=tid, start=e[1], t0=e[1], length=0, end="live", file="live", best=0, line=[], idle=[], afk=0.0); S.save()
            L.say("run", rid, "from", round(e[2], 1))
        elif e[0] == "fail" and L.run: L.fail(e[1:5], e[5])
        elif e[0] == "end" and L.run:
            why, t, sure, K = e[1:]; rid = L.run["id"]; L.last = (max(t, L.run["off"] + .1), 0.0); L.fo = Past(K); was = self.rest.t
            S.known_moves(rid, K); L.keep_moves(); L.close_run({"checkpoint": "reset", "noclip": "left", "win": "left"}.get(why, why)); self.rest.t = was; L.say("run over", rid, why, f"at {K[-1][1] if K else 0:.1f}", "" if sure else f"not sure: {why}")
            with S.lock:
                if why == "win" and sure: S.mark_win(rid, True, "top")
                elif why == "win": S.db["runs"][rid]["ask"] = True
                if why == "noclip": S.db["runs"][rid]["why"] = "noclip"
                S.save()
            L.run = None; L.fo = None
        elif e[0] == "practice":
            r, p = e[1], self.p
            if r["best"] - r["from"] < 1.5: return
            with S.lock:
                S.db["pruns"][r["id"]] = dict(r, tower=tid, prac=p["id"], start=round(r["start"], 1), idle=[], afk=0.0)
                S.db["practice"][p["id"]] = dict(id=p["id"], tower=tid, name=None, session=L.sid if S.db["sessions"].get(L.sid, {}).get("tower") == tid else None, start=round(p["start"], 1), length=round(max(p["secs"], r["length"]), 1), idle=[], afk=0.0); S.save()
            p["done"] = r; L.say("practice run", r["id"], f"{r['from']} to {r['best']}", r["end"], f"{r['length']}s")

    def keep(self):
        """The last few minutes of pictures go next to the last runs, so a mistake can be looked into. Only the newest few stay"""
        fs, self.tape = self.tape, []; L = self.L; d = os.path.join(L.S.root, "recent")
        if len(fs) < 50: return
        keys = L.keys.part(fs[0]["t"] - 1, fs[-1]["t"] + 1) if L.keys else []; meta = dict(kind="tiered", tid=self.tid, keys=[[round(a, 3), b] for a, b in keys])
        def go():
            try:
                os.makedirs(d, exist_ok=True); tracker.save_run(os.path.join(d, f"tier_{int(fs[0]['t'])}.npz"), fs, meta)
                for x in sorted(x for x in os.listdir(d) if x.startswith("tier_"))[:-6]: os.remove(os.path.join(d, x))
            except OSError as e: L.say("couldn't keep the last runs", e)
        threading.Thread(target=go, daemon=True).start()

    def teach(self):
        V, self.c.learned = self.c.learned, []; self.L.practice_learn(self.p, V)

    def prun(self):
        """The same as Live.prun, for the practice run going on in a tiered"""
        r = self.c and self.c.run; d = self.p and self.p.get("done")
        if r and not r["real"] and r["on"]: a, b, F, u, over = r["first"], max(r.get("top", 0), r["peak"][1]), [[x[1], x[2], len(x) > 3] for x in r["falls"]], r["id"], None
        elif d and not (r and r["real"]): a, b, F, u, over = d["from"], d["best"], [[x[1], x[2], len(x) > 3] for x in d["falls"]], d["id"], d["end"]
        else: return None
        old = [x for x in list(self.L.S.db["pruns"].values()) if x["tower"] == self.tid and x["id"] != u and abs(x["from"] - a) <= 4]
        return dict(a=a, b=max(a, b), over=over, fails=F, n=len(old), top=max((x["best"] for x in old), default=None))

    def over(self, why="left"):
        """Out of the obby: a tower's timer showed up, Roblox closed, or nothing has looked familiar for a while"""
        L = self.L
        if self.tid:
            for e in self.c.leave(why): self.event(e)
            self.keep(); self.teach(); self.p.get("learn") and L.practice_flush(self.p)
            if L.sid in L.S.db["sessions"] and why != "cut": L.S.db["sessions"][L.sid]["open"] = False
            L.sid = None; L.clear()
        self.fresh()
