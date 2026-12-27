"""Practice runs: like startpos runs in Geometry Dash. One starts wherever you begin climbing and ends when you use noclip, fall below
where it started, or stop practicing. They're kept apart from real runs in every way."""
import bisect, uuid
import numpy as np
from . import tracker

QUICK = 1.0          # noclip on for no longer than this can have been an accident
NEAR = 4.0           # starts this close together are the same start
SAME = .99           # how alike two pictures are when a checkpoint put you back: it restores the exact spot and camera. Falls onto the same ledge stay below .96
TOP = 4.0            # being this close to the top and then suddenly far below means the win pad sent you back to the start
BACK = 1.5           # falling this far below the start ends it


class Follow(tracker.Follow):
    """In practice you stand around, look about and work on single jumps, so not knowing a view isn't taken for a fall. Noclip and familiar ground tell"""
    def lost_ground(self, *a): pass


class Runs:
    """Feed it every picture while you're practicing. over(run, where you were [(time, position)], fails [(last seen climbing, back down, position)]) is called with each finished run."""

    def __init__(self, route, nets, starts, over, top=lambda p: "no", end=None, ok=lambda a, b: False, learn=None):
        """learn(views): new views from stretches you climbed, as [(position, view, picture)]. end: how far up the win pad is, if that's known. ok(from, to): did you say a drop like that isn't a fail?"""
        self.route, self.nets, self.starts, self.over, self.top, self.pad, self.ok = route, nets, starts, over, top, end, ok
        self.learn = learn; self.seen = []; self.spots = []; self.wait = False      # the last minute of pictures, and what it looked like after each fall
        self.run = None; self.clip = None; self.recent = []; self.timer = None; self.fresh()

    def fresh(self, frames=()):
        """A new try from here on"""
        self.run = dict(id=uuid.uuid4().hex[:8], fo=Follow(self.nets, self.starts), first=None, falls=[], clips=[], last=None, go=0, idle=None, cp=set(), look=[], land={}, blank=[])
        for f in frames: self.feed(self.run, f)

    def feed(self, r, f):
        q = r["fo"].step(f["t"], f["feat"], self.route, f.get("go"), f.get("idle"), f.get("jpg") or b""); r["last"] = f["t"]; r["go"] += bool(f.get("go"))
        if not self.seen or f["t"] > self.seen[-1][0]: self.seen = self.seen[-300:] + [(f["t"], q, f["feat"].thumb)]
        if q is None and self.learn and f.get("go") is not False and not f.get("idle") and len(f["feat"].des) >= 60: r["blank"] = r["blank"][-600:] + [f]
        if r["blank"] and f["t"] - r["blank"][0]["t"] > 12: self.new_ways(r, f["t"] - 6)
        if r["first"] is None:
            k = r["fo"].known(6)
            if len(k) >= 3: r["first"] = k[0]
        return q

    def new_ways(self, r, till=1e18):
        """Views it didn't know, between two spots it does: if you climbed from one to the other, that's how the jump looks done this way"""
        k = r["fo"].known(400); T = [x[0] for x in k]; out = []; keep = []
        for f in r["blank"]:
            if f["t"] > till: keep.append(f); continue
            i = bisect.bisect(T, f["t"])
            if not 0 < i < len(k): continue
            (a, p), (b, q) = k[i - 1], k[i]
            if b - a > 8 or q - p < .6 or not .25 < (q - p) / (b - a) < 2.2 or any(x[0] < b and x[2] > a for x in r["falls"]): continue
            out.append((p + (f["t"] - a) * (q - p) / (b - a), f["feat"], f.get("jpg") or b""))
        r["blank"] = keep
        if out: self.learn(out)

    @property
    def pos(self):
        k = self.run["fo"].known(1); return k[-1][1] if k else None

    @property
    def best(self): return self.peak(self.run)

    def peak(self, r):
        c = r["fo"].cur; return max([r["first"][1] if r["first"] else 0, r.get("top", (0, 0))[1]] + [x[1] for x in r["falls"]] + ([c[1]] if c else []))

    def step(self, f):
        self.recent = self.recent[-75:] + [f]; v = f.get("timer")
        if v == "lobby": return
        if self.wait:                                    # sent back to the start, the next one begins when you move
            if f.get("go") is False and not f.get("clip"): return
            self.wait = False; self.fresh()
        if isinstance(v, float):
            if self.timer is not None and v < self.timer - 1: self.end("reset"); self.fresh()       # started over
            self.timer = v
        if f.get("clip") or self.clip and f["t"] - self.clip["b"] < .7:
            c = self.clip
            if f.get("clip"):
                if c and "new" in c: self.settle(False); c = None              # again while still working out the last one
                if not c: self.clip = c = self.press(f["t"])
                c["b"] = f["t"]
                if c["b"] - c["a"] > QUICK and self.run: self.end("noclip", c); self.run = None
            return
        if self.clip:
            c = self.clip
            if self.run is None: self.clip = None; self.fresh([f]); return
            if "new" not in c: c["old"] = self.run; self.fresh(); c["new"] = self.run; c["got"] = []; self.run = c["old"]
            c["got"].append(f); self.feed(c["new"], f)
            if len(c["new"]["fo"].known(6)) >= 3 or f["t"] - c["b"] > 8: self.settle()
            return
        self.feed(self.run, f); self.fell()

    def press(self, t):
        """Noclip went on. Where were you, and were you falling?"""
        k = self.run["fo"].known(1); fs = [x for x in self.recent if t - 1.1 < x["t"] <= t]
        still = len(fs) > 2 and min(float(a["feat"].thumb @ b["feat"].thumb) for a, b in zip(fs, fs[1:])) > .97
        return dict(a=t, b=t, was=k[-1] if k else None, calm=bool(k) and (t - k[-1][0] <= .85 or still and t - k[-1][0] < 15))

    def settle(self, sure=True):
        """Was that an accident? Only if it was on very briefly, you weren't falling, and it put you no further than you'd have climbed anyway"""
        c, self.clip = self.clip, None; k = c["new"]["fo"].known(6) if sure else []; was = c["was"]
        if len(k) >= 3 and c["calm"] and was and self.run["first"] and -.6 <= k[0][1] - was[1] <= min(4, k[0][0] - was[0]) + .8:
            self.run["clips"].append([c["a"], round(c["b"] - c["a"] + .2, 1), round(was[1], 1)])
            for f in c["got"]: self.feed(self.run, f)
            self.fell(); return
        self.end("noclip", c); self.run = c["new"]

    def won(self, a, b):
        """Did you go from the win pad straight to far below it?"""
        return self.pad is not None and a >= self.pad - TOP and a - b > .4 * self.pad

    def checkpoints(self, now=None):
        """Which of the falls were you put back by a checkpoint? Then the picture right after is exactly one that was there before"""
        r = self.run
        for x in list(r["look"]):
            N = [(q, p) for a, q, p in self.seen if max(x[0] + .1, x[2] - 1.6) < a < x[2] + 1]; old = [p for a, q, p in self.seen if a < x[0] - .3] + [p for p, *_ in self.spots]
            top = np.array([p for a, q, p in self.seen if abs(a - x[0]) < .15])          # not what you were already looking at when you stood there
            A = np.array([p for q, p in N if q is not None and abs(q - x[3]) < 3 and abs(q - x[1]) > 1 or len(top) and float((top @ p).max()) < .97])
            if len(A) and old and x[0] not in r["cp"] and float((A @ np.array(old).T).max()) >= SAME:
                r["cp"].add(x[0])
                for p, run, at in self.spots:            # the first time back there was nothing to compare it with yet
                    if run is r and float((A @ p).max()) >= SAME: r["cp"].add(at)
            back = [y[3] for y in r["falls"] if y[0] in r["cp"] and y[3] is not None]        # a checkpoint that's known to be there, even if you moved before a picture was taken
            r["cp"].update(y[0] for y in r["falls"] if y[3] is not None and y[1] - y[3] > 1 and any(abs(y[3] - b) < 1 for b in back))
            if now is None or now > x[2] + 1: r["look"].remove(x); self.spots = self.spots[-200:] + [(p, r, x[0]) for p in A]

    def fell(self):
        r = self.run; fo = r["fo"]
        for x in fo.new_fails(): r["falls"].append(x); r["look"].append(x); r["land"][x[0]] = x[2]
        self.checkpoints(r["last"]); r["falls"] = [x for x in r["falls"] if x[0] in r["cp"] or x in r["look"] or x[3] is None or not self.ok(x[1], x[3])]
        while fo.more:
            a, b = fo.more.pop(); r["falls"] = [b if x[:2] == a[:2] else x for x in r["falls"]]
        if not r["falls"] or not r["first"]: return
        x = r["falls"][-1]
        if self.won(x[1], x[3]): r["falls"].pop(); r["top"] = x[:2]; self.end("top", dict(a=x[0], was=None, calm=False)); self.run = None; self.wait = True; return
        if x in r["look"] and x[0] not in r["cp"] and self.ok(x[1], x[3]): return      # wait and see whether that was a checkpoint
        if x[3] < r["first"][1] - BACK:                  # below where it started: what you climb from there is a new one
            self.end("fell"); self.fresh([f for f in self.recent if f["t"] >= x[2] - .1])

    def so_far(self):
        """The same as over() gets, for the run that's still going"""
        r = self.run
        return (r["fo"].known(), [(x[0], max(x[0], r["land"].get(x[0], x[0])), x[1]) for x in r["falls"]]) if r and r["first"] else ([], [])

    def look(self):
        """The run going on right now, as it would be saved. None if you haven't got going yet"""
        r = self.run
        return self.sum(r, "live") if r and r["first"] else None

    def end(self, why, c=None):
        r = self.run
        if not r or not r["first"]: return
        fo = r["fo"]; k = fo.known(); self.checkpoints(); r["falls"] = [x for x in r["falls"] if x[0] in r["cp"] or x[3] is None or not self.ok(x[1], x[3])]
        if why in ("noclip", "left", "reset") and self.pad and k and k[-1][1] >= self.pad - TOP and (c["a"] if c else r["last"]) - k[-1][0] > 2: why = "top"       # it doesn't know what the bottom looks like
        if why in ("noclip", "reset"):
            a, q = fo.cur[:2] if fo.cur else fo.last_spot(self.route); end = c["a"] if c else r["last"]
            done = r["falls"] and fo.cur and fo.cur[0] < r["falls"][-1][2] + 1.5       # that fall was already seen
            idle = c and c["calm"] and not done and k and q - r["first"][1] < 1.5       # only stood there and flew on
            if idle and not r["falls"]: return
            if not done: r["falls"].append((a, q, end, None if why == "noclip" else 0.0)); r["land"][a] = end
        s = self.sum(r, why, c["a"] if c else None)
        if s["best"] - s["from"] < 1.5 and (why == "left" or not s["falls"] or r["go"] < 3 or s["length"] < 1): return      # didn't try anything
        if why in ("left", "live") and self.top(s["best"]) == "yes": s["end"] = "top"
        if r["blank"]: self.new_ways(r)
        self.over(s, k, [(x[0], max(x[0], r["land"].get(x[0], x[0])), x[1]) for x in r["falls"]])

    def sum(self, r, why, till=None):
        p = self.peak(r); k = [x for x in r["fo"].known() if x[1] <= p + .5 and (till is None or x[0] <= till + .1)]; a = r["first"][0]; b = max(a, till or r["last"])
        return {"id": r["id"], "start": a, "length": round(b - a, 1), "from": round(r["first"][1], 1), "best": round(max(p, r["first"][1]), 1), "end": why,
                "line": [[round(t - a, 1), round(q, 1)] for t, q in (k[:1] + k[3:-1:max(3, len(k) // 150)] + k[-1:] if len(k) > 1 else k)], "falls": [[round(x[0] - a, 1), round(x[1], 1), None if x[3] is None else round(x[3], 1)] + ["cp"] * (x[0] in r["cp"]) for x in r["falls"]],
                "clips": [[round(x - a, 1), d, q] for x, d, q in r["clips"]]}
