"""Saved data: towers, sessions, runs, fails, clips. One JSON file plus a route file per tower."""
import bisect, copy, json, math, os, re, sys, threading, time, subprocess, datetime as dt, uuid, base64
import numpy as np, cv2
from . import badges, tiered, tracker, vision
from .links import Links

REASONS = ["Turned too early", "Turned too late", "Wrong angle", "Jumped too early", "Jumped too late",
           "Early jump or bad turn", "Hit my head", "Lodge", "Truss", "Client object", "Flung", "Misc", "Can't explain it"]
DEFAULTS = dict(folder=os.path.join(os.path.expanduser("~"), "Videos"), clip_min=30, clip_before=5, clip_after=3, limit_gb=5.0,
                clip_res=1080, clip_fps=30, clip_q="medium", snd_pc="default", snd_mic="off", vol_pc=100, vol_mic=100, guess=True, keys="auto",
                live=True, rate="tier", roblox="", auto_update=False, react=False, react_db=-22, react_after=5, theme="midnight", title_font="ubuntu", overlay=True, scenery=100, ov_status=True, ov_size="m", ov_alpha=90, ov_x=None, ov_y=None, w_pb=40, w_punish=40, w_rare=20, w_reach=30, w_newpb=25, w_mystery=15, w_height=100)
FORMAT = 2
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "towers.json"), encoding="utf8") as _f: TOWERS = json.load(_f)["towers"]
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


QUALITY = dict(low=3.0, medium=5.0, high=9.0, best=16.0)      # megabits a second at 1080p, 30 fps


def mbps(s):
    """Video size per second for these settings"""
    return QUALITY.get(s["clip_q"], 5.0) * (1 if s["clip_res"] >= 1080 else .5) * (1.5 if s["clip_fps"] >= 60 else 1)


def ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def years(d):
    """Roughly how long it takes to get good enough for a difficulty: a year to Catastrophic (11), a year and a quarter more
    to Unreal (13), and another year to mid-high Unreal (13.6)."""
    d = min(16.0, max(0.0, float(d)))
    return (d / 11) ** 2 if d < 11 else 1 + .24 / .84 * (math.exp(.84 * (d - 11)) - 1)


def points(d):
    """What a floor of this difficulty is worth. Baseline Catastrophic is 10 points, and every half year of progress doubles it."""
    return 10 * 2 ** (2 * (years(d) - 1)) * min(1.0, max(.02, d / 11)) ** 2


class Scale:
    """What every stretch of a tower is worth: harder, longer and more punishing floors count for more.
    Everything is in difficulty points."""

    def __init__(self, tower, end, measured, counts={}):
        """measured: what your fails on a floor cost on average, 0 to 99. counts: how many fails that is"""
        fl = sorted(tower["floors"], key=lambda f: f["n"])
        placed = [f for f in fl if f["start"] is not None]
        self.starts = [f["start"] for f in placed]; self.ns = [f["n"] for f in placed]
        ends = self.starts[1:] + [max(end, self.starts[-1] + 5)]
        auto = {f["n"]: e - s for f, s, e in zip(placed, self.starts, ends)}
        self.auto = {f["n"]: auto.get(f["n"]) if end > self.starts[-1] + 5 or f["n"] != self.ns[-1] else None for f in fl}
        typical = sum(auto.values()) / len(auto)
        length = {f["n"]: f.get("len") or auto.get(f["n"]) or typical for f in fl}
        mean = sum(length.values()) / len(length)
        td = tower.get("difficulty")
        self.value = {}; self.pun = {}
        for f in fl:
            d = f["diff"] if f["diff"] is not None else td
            hard = points(d) if d is not None else 10.0
            own, m, k = f.get("pun"), measured.get(f["n"]), counts.get(f["n"], 0)
            if tower.get("pun_auto") and m is not None and (own is not None or k < 3): pun = ((50 if own is None else own) * 3 + m * k) / (3 + k)      # from your number towards your fails, further with every fail
            else: pun = own if own is not None else m if m is not None and k >= 3 else 50
            self.pun[f["n"]] = round(pun)
            self.value[f["n"]] = hard * (length[f["n"]] / mean) ** .5 * (.6 + .8 * pun / 99)
        self.total = sum(self.value.values()) or 1; self.mean = self.total / len(fl)
        self.rate = [self.value[n] / max(1, auto[n]) for n in self.ns]
        self.base = []; t = 0
        for f in fl:
            if f["n"] in auto: self.base.append(t)
            t += self.value[f["n"]]

    def at(self, p):
        """Worth of everything below this spot"""
        i = max(0, bisect.bisect_right(self.starts, p) - 1)
        return self.base[i] + min(max(0, p - self.starts[i]) * self.rate[i], self.value[self.ns[i]])


FLUKE = .4              # how much of an average floor you have to get past your PB for it to be a fluke, in length or in difficulty

def floor_colors(t):
    """The colors the game gives this tower's floors, if they're known"""
    if t.get("game") == "tiered" or t.get("both"): return None
    n = sorted(f["n"] for f in t["floors"] if f["start"] is not None)
    if n != list(range(1, len(n) + 1)): return None      # with a gap in the marks they don't line up
    k = badges.key(t["name"]); g = (badges.TEA.get(k + "ctt") if t.get("game") == "ctt" else None) or badges.TEA.get(k)
    if g and (g["area"] == 5) != (t.get("game") == "ctt"): g = None       # the other game's version can look different
    return tracker.floor_lab(g.get("fc")) if g else None


class Store(Links):
    def __init__(self, root):
        self.root = root; self.lock = threading.RLock(); self.rivals = {}
        for d in ("clips", "routes"):
            os.makedirs(os.path.join(root, d), exist_ok=True)
        self.path = os.path.join(root, "data.json")
        self.db = dict(towers={}, sessions={}, runs={}, fails={}, files={}, settings={}, format=1 if os.path.exists(self.path) else FORMAT)
        if os.path.exists(self.path):
            with open(self.path, encoding="utf8") as f:
                self.db.update(json.load(f))
        self.db.setdefault("practice", {})           # time in practice or all jump mode: {id: dict(id, tower or None, name, session, start, length, idle, afk)}
        self.db.setdefault("beat", {})               # tiereds you said you've beaten: {name: when}
        self.db.setdefault("ways", {})               # {tower: the jumps you do in more than one way}, see ways.py
        self.db.setdefault("pruns", {})              # practice runs, see practice.py. Nothing that's about real runs ever looks in here
        for r in self.db["pruns"].values():
            if r["end"] == "live": r["end"] = "cut"
        self.routes = {}; self.version = 0
        for f in self.db["fails"].values():          # data from the first version
            if "reasons" not in f: f["reasons"] = [f.pop("reason")] if f.get("reason") else []
        for t in self.db["towers"].values():
            t.setdefault("nets", []); t.setdefault("name_mark", None); t.setdefault("pb", None)
        self.undo = {}; self.changes = []; self._use = (0, 0); self.files_clean()
        if self.db.get("format", 1) < 2: self.upgrade()
        p = os.path.join(root, "fix.json")           # corrections that came with an update, used once
        if os.path.exists(p):
            with open(p, encoding="utf8") as f: fix = json.load(f)
            for k in ("runs", "fails"):
                for i, x in fix.get(k, {}).items():
                    if i in self.db[k]: self.db[k][i].update(x)
            for k, d in fix.get("add", {}).items():
                for i, x in d.items(): self.db[k].setdefault(i, x)
            for i, x in fix.get("practice", {}).items(): self.db["practice"].setdefault(i, x)
            for i, x in fix.get("pruns", {}).items():
                if x is None: self.db["pruns"].pop(i, None)
                elif i in self.db["pruns"]: self.db["pruns"][i].update(x)
            self.save(); os.replace(p, p + ".done")
        self.join_pieces(); self.link_old()
        for f in self.db["fails"].values(): f.setdefault("same_drop", False)
        self.catch_up()

    def catch_up(self):
        """Fails whose movements are there but were never compared"""
        try:
            from . import brain
            lib = brain.Library(self.root); n = 0
            for f in self.db["fails"].values():
                if "x" not in f and lib.run(f["run"]):
                    x = brain.study(self.db, lib, f)
                    if x: f.update(x); n += 1
            if n: brain.refit(self.db); self.save()
        except Exception as e: print("guesses:", e)

    def upgrade(self):
        """From the 0-100 weights and free-text difficulties to importance 1-250 and numbers."""
        s = self.db["settings"]
        if "clip_min" in s: s["clip_min"] = min(250, round(s["clip_min"] * 2.5))
        for k in [k for k in s if k.startswith("w_")]: del s[k]
        for t in self.db["towers"].values():
            m = re.search(r"\d+(\.\d+)?", str(t.get("difficulty") or ""))
            t["difficulty"] = float(m[0]) if m else 13.0 if t["short"] == "ToRTE" or "Rebirth The End" in t["name"] else None
            for f in t["floors"]:
                if f["diff"] == 10: f["diff"] = None         # never set, so same as the tower
        self.db["format"] = FORMAT

    def save(self):
        with self.lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf8") as f:
                f.write(json.dumps(self.db, separators=(",", ":")))
            os.replace(tmp, self.path); self.version += 1

    @property
    def settings(self):
        return {**DEFAULTS, **self.db["settings"]}

    # -- towers
    def new_tower(self, name, short="", floors=10, game="tea"):
        tid = uuid.uuid4().hex[:8]
        self.db["towers"][tid] = dict(id=tid, name=name, short=short, game=game, difficulty=None, pb=None, spots={}, ok_drops=[], nets=[], name_mark=None,
                                      floors=[dict(n=i + 1, diff=None, start=0.0 if i == 0 else None) for i in range(floors)])
        return tid

    def new_tiered(self, name, fps=60, by="", stages=1, tier=None, link=None):
        """A tiered is a tower whose floors are its stages. tier: how hard you say it is, for when it isn't on the list.
        link: the one it shares its map with. None = the same obby at another FPS if you have that, "" = nothing"""
        name = str(name or "").strip()[:80]; fps = min(1000, max(30, int(float(fps or 60)))); e = next((e for e in tiered.LIST["obbies"] if name and tiered.key(e["name"]) == tiered.key(name)), {}); name = e.get("name", name); full = tiered.fps_name(name, fps)
        if not name: raise ValueError("Give the obby a name first.")
        old = next((i for i, t in self.db["towers"].items() if t.get("game") == "tiered" and tiered.key(t["name"]) == tiered.key(full)), None)
        if old: raise ValueError(f"You already have {self.db['towers'][old]['name']}.")
        if link and not self.is_tiered(link): raise ValueError("Unknown obby.")
        tid = self.new_tower(full, "", min(50, max(1, int(float(stages or 1)))), "tiered"); t = self.db["towers"][tid]; a, b, est = tiered.rated(name, fps)
        if tier not in (None, ""): a = min(25.99, max(1., float(tier))); b = tiered.to_tower(a); est = "d"
        t.update(base=name, fps=fps, by=str(by or e.get("by") or "")[:80], tier=a, difficulty=b, est=est, lower=False, end=None)
        L = [i for i in self.versions(tid) if i != tid]; o = link or (self.best(L) if link is None else None); x = self.db["towers"].get(o)
        if x:
            t["link"] = self.home(o); self.spread(t["link"])
            if t["tier"] is None and x.get("difficulty") is not None and x.get("base") and tiered.key(x["base"]) == tiered.key(name): t["difficulty"] = d = tiered.eased(x["difficulty"], x.get("fps"), fps); t["tier"] = tiered.to_tier(d); t["est"] = "td"
        elif L: t["apart"] = True
        self.save(); return tid

    def is_tiered(self, tid): return (self.db["towers"].get(tid) or {}).get("game") == "tiered"

    def stage(self, t, n):
        """What floor or stage n is called"""
        if t.get("game") != "tiered": return f"Floor {n}"
        return next((f.get("name") for f in t["floors"] if f["n"] == n), None) or f"Stage {n}"

    def climb(self, tid, sure=tracker.SURE):
        """Ready to follow you through a tiered"""
        t = self.db["towers"][tid]; return tiered.Climb(self.route(tid), [(f["start"], f.get("cp")) for f in t["floors"]], t.get("end"), t.get("lower"), sure)

    def route(self, tid):
        tid = self.home(tid)
        if tid not in self.routes:
            p = os.path.join(self.root, "routes", tid + ".npz")
            self.routes[tid] = tracker.Route.load(p) if os.path.exists(p) else tracker.Route()
        return self.routes[tid]

    def save_route(self, tid):
        r = self.route(tid); r.save(self.path_of(tid))
        for t in (self.db["towers"][i] for i in self.group(tid)):
            for f in t["floors"]:                      # floors marked on the guide move with it
                if f.get("g") is not None: f["start"] = round(r.g2p(f["g"]), 1)
            for n in t["nets"]:
                if n.get("g"): n["at"] = [round(r.g2p(x), 1) for x in n["g"]]

    # -- how far up the tower something is
    def tops(self):
        """-> {tower: seconds of climbing up to its top, or None while that isn't known}. Where your completed runs ended, otherwise the end of the route it was taught."""
        won = {}; out = {}
        for r in self.db["runs"].values():
            if r["end"] == "win" and r["best"] > 0: won.setdefault(r["tower"], []).append(r["best"])
        for tid, t in self.db["towers"].items():
            if t.get("game") == "tiered": end = min(t.get("end") or 1e9, self.route(tid).length); out[tid] = round(end, 1) if end > 5 else None; continue
            if tid in won: w = sorted(won[tid]); out[tid] = round((w[(len(w) - 1) // 2] + w[len(w) // 2]) / 2, 1); continue
            last = max(t["floors"], key=lambda f: f["n"])["start"] if t["floors"] else None; end = self.route(tid).length
            out[tid] = round(end, 1) if last is not None and end > last + 5 else None      # the last floor isn't marked or taught yet
        return out

    @staticmethod
    def share(pos, top): return None if not top else round(min(99.9, max(0.0, 100 * pos / top)), 1)

    def pct(self, tid, pos):
        """-> how far through the tower this is, 0 to 99.9, or None while it isn't known where the top is"""
        return self.share(pos, self.tops().get(tid))

    def practice(self):
        """Practice and all jump time with the tower it was in. While you're teaching a tower it only has a name, until it's learned"""
        T = {re.sub(r"\W", "", t["name"]).lower(): i for i, t in self.db["towers"].items()}
        return [{**p, "tower": p["tower"] if p["tower"] in self.db["towers"] else T.get(re.sub(r"\W", "", p.get("name") or "").lower())} for p in self.db["practice"].values()]

    def fine_drop(self, tid, a, b):
        """Did you say a drop from about here to about there isn't a fail?"""
        return any(abs(x - a) < 2.5 and abs(y - b) < 2.2 for x, y in self.db["towers"][tid]["ok_drops"])

    def falls(self, r):
        """The fails of a practice run, without what you said isn't one"""
        return [x for x in r["falls"] if x[2] is None or len(x) > 3 or not self.fine_drop(r["tower"], x[1], x[2])]

    def accident(self, i):
        """The noclip that ended this practice run was an accident: puts it together with what came after"""
        P = self.db["pruns"]; r = P[i]
        if r["end"] != "noclip": raise ValueError("Noclip didn't end that run.")
        gap = r["falls"].pop() if r["falls"] and r["falls"][-1][2] is None else [r["length"], r["best"], None]
        n = min((x for x in P.values() if x["prac"] == r["prac"] and x["start"] > r["start"]), key=lambda x: x["start"], default=None)
        if n and n["end"] == "live": raise ValueError("The next run is still going. Try again when it's over.")
        r["clips"].append([r["length"], round(min(9.9, n["start"] - r["start"] - r["length"]), 1) if n else 0, gap[1]]); r["end"] = "left"
        if n:
            d = round(n["start"] - r["start"], 1); mv = lambda L: [[round(x[0] + d, 1), *x[1:]] for x in L]
            for k in ("line", "falls", "clips"): r[k] = r[k] + mv(n[k])
            r["idle"], r["afk"] = tracker.spans((r.get("idle") or []) + [[a + d, b + d] for a, b in n.get("idle") or []], 0, d + n["length"])
            r["length"] = round(d + n["length"], 1); r["best"] = max(r["best"], n["best"]); r["from"] = min(r["from"], n["from"]); r["end"] = n["end"]; del P[n["id"]]

    @staticmethod
    def playtime(runs):
        """-> dict(time, afk, real = time without afk, unknown = how many runs have no afk time because they're from before it was measured)"""
        runs = list(runs); time_ = sum(r["length"] for r in runs); afk = sum(min(r["length"], r.get("afk") or 0) for r in runs)
        return dict(time=round(time_, 1), afk=round(afk, 1), real=round(time_ - afk, 1), unknown=sum(r.get("afk") is None for r in runs))

    def starts(self, tid): F = sorted((f["n"], f["start"]) for f in self.db["towers"][tid]["floors"] if f["start"] is not None); return [s for _, s in F]

    def nets(self, tid): return [n["at"] for n in self.db["towers"][tid]["nets"]]

    # -- which tower is this
    def mark(self, tid):
        m = self.db["towers"][tid]["name_mark"]
        return None if not m else np.frombuffer(base64.b64decode(m), np.int8).reshape(23, 240).astype(np.float32) / 127

    def set_mark(self, tid, m):
        self.db["towers"][tid]["name_mark"] = base64.b64encode(np.clip(m / np.abs(m).max() * 127, -127, 127).astype(np.int8).tobytes()).decode()

    def name_png(self, tid):
        m = np.clip(self.mark(tid), 0, None); m = (m / (np.percentile(m, 99.5) + 1e-6) * 255).clip(0, 255).astype(np.uint8)
        return cv2.imencode(".png", cv2.resize(m, (720, 69), interpolation=cv2.INTER_CUBIC))[1].tobytes()

    def of(self, game):
        """The towers of one game"""
        return [t for t, x in self.db["towers"].items() if x.get("game", "tea") == (game or "tea")]

    @staticmethod
    def game(fs):
        g = [f["game"] for f in fs if f.get("game")]; return "ctt" if g.count("ctt") * 2 > len(g) else "tea"

    def short(self, tid):
        """What the game writes under the timer in that tower"""
        t = self.db["towers"][tid]; g = t.get("game", "tea")
        return next((x["short"] for x in TOWERS if x["name"].lower() == t["name"].lower() and x.get("game", "tea") == g), "") or str(t.get("short") or "").strip()

    def by_letters(self, strips, feats, game=None):
        """The tower whose short name can be read under the timer. -> tower id or None"""
        if game == "ctt" or not strips: return None      # those letters aren't known
        A = [x for x in TOWERS if x.get("game", "tea") == "tea"]; best, bt = 0, None
        for t in self.of(game):
            s = self.short(t)
            if not s.isascii() or len(s) < 2: continue
            if s not in self.rivals: self.rivals[s] = vision.alike(s, {x["short"] for x in A})
            v = [vision.reads(x, s) for x in strips]; mid = sorted(v)[len(v) // 2]
            if mid > max(best, .66) and all(sum(vision.reads(x, r) >= a - .003 for x, a in zip(strips, v)) == 0 for r in self.rivals[s]): best, bt = mid, t      # no other name fits as well
        if bt and sum(x["short"] == self.short(bt) for x in A) > 1 and self.by_view(feats, [bt], .1) != bt: return None      # two towers are called that, so it has to look like this one too
        return bt

    def by_name(self, m, game=None):
        best, bt = 0, None
        for t in self.of(game):
            k = self.mark(t)
            if k is not None:
                x = vision.name_score(k / (np.linalg.norm(k) + 1e-6), m)
                if x > best: best, bt = x, t
        return bt if best >= vision.NAME_MATCH else None

    def by_view(self, feats, only=None, share=.1):
        probe = feats[::max(1, len(feats) // 40)]
        score = {t: sum(self.route(t).locate(p)[1] >= tracker.SURE for p in probe) for t in (self.db["towers"] if only is None else only)}
        top = max(score, key=score.get, default=None)
        return top if top and score[top] >= max(3, len(probe) * share) else None

    def identify(self, fs, create=True):
        """Tower name on screen first, then the views. -> tower id, making a new tower if it's a new name"""
        m = vision.read_name([f["strip"] for f in fs[5:400]]); g = self.game(fs)
        if m is not None:
            t = self.by_name(m, g)
            if t: return t
            nameless = [t for t in self.of(g) if not self.db["towers"][t]["name_mark"]]
            t = self.by_view([f["feat"] for f in fs], nameless, .4) if nameless else None
            if not t:
                if not create: return None
                t = self.new_tower("New tower", game=g)
            self.set_mark(t, m); return t
        return self.by_view([f["feat"] for f in fs], self.of(g))

    @staticmethod
    def floor(tower, pos):
        n = 1
        for f in tower["floors"]:
            if f["start"] is not None and f["start"] <= pos + .6:
                n = max(n, f["n"])
        return n

    # -- importance
    def scale(self, tid, fails=None):
        tw = self.db["towers"][tid]; got = {}
        for f in fails if fails is not None else self.live_fails(tid):
            got.setdefault(self.floor(tw, f["pos"]), []).append(f["pos"] - f["to"])
        st = [f["start"] for f in tw["floors"] if f["start"] is not None]
        end = max(self.route(tid).length, st[-1] + 5)
        typical = (end - st[0]) / len(st)
        # measured punishment: losing about one whole floor is around 63
        measured = {n: round(99 * (1 - math.exp(-sum(x) / len(x) / typical))) for n, x in got.items()}
        sc = Scale(tw, end, measured, {n: len(x) for n, x in got.items()}); sc.measured = measured; sc.counts = {n: len(x) for n, x in got.items()}; return sc

    def live_fails(self, tid): return [f for f in self.db["fails"].values() if f["tower"] == tid and not f["hidden"]]

    # -- finishing a tower
    def ready(self, tid):
        """A tower counts once its route is known and its floors are marked (or you said it's fine the way it is)"""
        t = self.db["towers"][tid]; r = self.route(tid)
        return len(r.own) + len(r.guide) > 0 and not t.get("redo") and (bool(t.get("go")) or all(f["start"] is not None for f in t["floors"]))

    def wrong(self, tid):
        """Is something off with what it knows about this tower? -> [dict(a, b, floor, like)], like = the floor it looks like, None when it only showed up in a run"""
        t, r = self.db["towers"][tid], self.route(tid); st = self.starts(tid); k = [len(r.own) // 50, *st]; have = t.get("checked")       # kept, so it isn't worked out again with every start
        if not have or have[0] != k: have = t["checked"] = [k, r.mixed(st, floor_colors(t))]
        out = list(have[1]); o = t.get("odd")
        if o and not out and (o.get("sure") or o.get("n", 1) >= 3): out = [dict(a=o["a"], b=o["b"], floor=max(1, bisect.bisect_right(st, o["a"] + .5)), like=None, secs=o["secs"], sure=bool(o.get("sure")))]
        return out

    def odd(self, tid, at, secs, sure, run):
        """A run matched places nobody could have been at yet. sure: the floor there had the color of a lower one. Otherwise it could be a skip, so it takes three runs"""
        t = self.db["towers"][tid]; t["skips"] = [x for x in t.get("skips", []) if x["sure"] or not min(at) - 6 < x["b"] < max(at) + 6]; t["maybe"] = [x for x in t.get("maybe", []) if not min(at) - 6 < x[1] < max(at) + 6]; o = t.get("odd") or {}; runs = list(dict.fromkeys(o.get("runs", []) + [run]))[-9:]
        t["odd"] = dict(a=round(min(at), 1), b=round(max(at), 1), secs=round(secs), sure=sure or bool(o.get("sure")), runs=runs, n=len(runs)); self.spread(tid); self.save()

    def skip(self, tid, a, b, sure):
        """You skipped from a to b. Next time that's believed right away"""
        self.db["towers"][tid]["maybe"] = [x for x in self.db["towers"][tid].get("maybe", []) if abs(x[0] - a) >= 5 or abs(x[1] - b) >= 6]
        L = self.db["towers"][tid].setdefault("skips", []); x = next((x for x in L if abs(x["a"] - a) < 5 and abs(x["b"] - b) < 6), None)
        if x: x["n"] += 1; x["sure"] = x["sure"] or sure
        else: L.append(dict(a=round(a, 1), b=round(b, 1), n=1, sure=sure))
        self.spread(tid); self.save()

    def maybe_skip(self, tid, a, b):
        """Could be a skip or wrong tower data. The second time it's a skip: with wrong data you'd have ended up back on pace by then, and odd() forgets it"""
        M = self.db["towers"][tid].setdefault("maybe", [])
        if any(abs(x[0] - a) < 5 and abs(x[1] - b) < 6 for x in M): return self.skip(tid, a, b, False)
        M.append([round(a, 1), round(b, 1)]); self.spread(tid); self.save()

    def follow(self, tid, zero):
        """Ready to follow a run in this tower. zero: when its timer was at 0"""
        t = self.db["towers"][tid]; w = tracker.Follow(self.nets(tid), self.starts(tid)); w.zero, w.F, w.skips = zero, floor_colors(t), [(x["a"], x["b"]) for x in t.get("skips", [])]; return w

    def redo(self, tid, on):
        """Throw a tower's data away and learn it again. The old data stays until the new climb is learned, so everything you marked can move over"""
        t = self.db["towers"][tid]
        if on: t["redo"] = True
        else: t.pop("redo", None)
        self.spread(tid)

    def moved(self, tid, old, new):
        """The tower was learned again: put floors, PB, runs and fails where they are on the new data. -> whether that worked"""
        f = old.onto(new)
        if not f: return False
        for i in self.group(tid): self.carry(i, f)
        self.undo.pop(self.home(tid), None); self.changes = []
        return True

    def impossible(self):
        """Fails and heights nobody could have reached that early in a run came from wrong tower data. They stop counting"""
        n = 0
        for r in self.db["runs"].values():
            more = sum(x["b"] - x["a"] for x in self.db["towers"].get(r["tower"], {}).get("skips", []) if x["sure"]); most = lambda s, more=more: more + tracker.PACE[1] + tracker.PACE[0] * max(0, s)
            keep = [x for x in r["line"] if x[1] <= most(x[0])]; F = [f for f in self.db["fails"].values() if f["run"] == r["id"]]; bad = [f for f in F if not f["hidden"] and f["pos"] > most(f["t"] - r["t0"])]
            for f in bad: f["hidden"] = True; n += 1
            if bad or len(keep) < len(r["line"]): r["line"] = keep; r["best"] = max([x[1] for x in keep] + [f["pos"] for f in F if not f["hidden"]], default=0)
        return n

    def at_top(self, tid, pos):
        """Were you at the top? "yes" is only said when an earlier completion showed where the top is, otherwise "maybe" or "no" """
        t = self.db["towers"][tid]; won = sorted(r["best"] for r in self.db["runs"].values() if r["tower"] == tid and r["end"] == "win")
        if won: top = won[len(won) // 2]; return "yes" if pos >= top - 12 else "maybe" if pos >= top - 40 else "no"
        last = t["floors"][-1]["start"]; end = self.route(tid).length
        return "maybe" if pos >= (last if last is not None else end * .85) - 15 or end and pos >= end * .9 else "no"

    def mark_win(self, rid, win, by=""):
        r = self.db["runs"][rid]; r.pop("ask", None)
        if win:
            if r["end"] != "win": r["was"] = r["end"]
            r["end"] = "win"; r["by"] = by
            for f in self.db["fails"].values():          # reaching the top isn't a fail
                if f["run"] == rid and f["ended"]: f["hidden"] = True; f["topped"] = True
        elif r["end"] == "win":
            r["end"] = r.pop("was", "left"); r.pop("by", None)
            for f in self.db["fails"].values():
                if f["run"] == rid and f.pop("topped", None): f["hidden"] = False

    def badge_won(self, name, since):
        """A badge turned up that wasn't there before: the run that got highest since then is the one that did it"""
        from .badges import key
        with self.lock:
            tid = next((i for i, t in self.db["towers"].items() if key(t["name"]) == key(name) and t.get("game") != "tiered"), None)
            c = [r for r in self.db["runs"].values() if r["tower"] == tid and r["end"] not in ("live", "practice") and r["start"] + r["length"] > max(since - 900, time.time() - 7 * 86400)]
            if tid and c and not any(r["end"] == "win" for r in c):
                r = max(c, key=lambda r: (r["best"], r["start"]))
                if r["best"] > .5 * self.route(tid).length: self.mark_win(r["id"], True, "badge"); self.save(); return r["id"]

    def pb(self, tid):
        """-> (position, set by hand?, best position any run has reached). A hand-set PB gives way once a later run beats it."""
        runs = [r for r in self.db["runs"].values() if r["tower"] == tid]
        best = max((r["best"] for r in runs), default=0); m = self.db["towers"][tid].get("pb")
        if not m: return best, False, best
        later = max((r["best"] for r in runs if r["start"] > m["at"]), default=0)
        return (later, False, best) if later > m["pos"] else (m["pos"], True, best)

    def new_pbs(self, tid, fails):
        """The highest fail of every run that got further than all runs before it"""
        top = {}
        for f in fails:
            if f["run"] not in top or f["pos"] > top[f["run"]]["pos"]: top[f["run"]] = f
        out, best = set(), 0; m = self.db["towers"][tid].get("pb")
        for r in sorted((r for r in self.db["runs"].values() if r["tower"] == tid), key=lambda r: r["start"]):
            f = top.get(r["id"]); bar = max(best, m["pos"]) if m and m["at"] < r["start"] else best
            if f and f["pos"] > bar + 1: out.add(f["id"])
            best = max(best, r["best"])
        return out

    def flukes(self, tid):
        """Every time you got past your PB: from the old one to how far you made it before falling back below it.
        -> [dict(run, a, b, when, fail = the fail it ended with, going)], newest first"""
        db = self.db; fs = {}; out = []; bar = cur = None; m = db["towers"][tid].get("pb"); sc = self.scale(tid); one = max(10, sum(x or 0 for x in sc.auto.values()) / max(1, len(sc.auto))); size = lambda a, b: max((b - a) / one, (sc.at(b) - sc.at(a)) / sc.mean)
        for f in db["fails"].values():
            if f["tower"] == tid: fs.setdefault(f["run"], []).append(f)
        for r in sorted((r for r in db["runs"].values() if r["tower"] == tid), key=lambda r: r["start"]):
            if m and m["at"] < r["start"]: bar, m = m["pos"], None
            ev = [(f["t"], f["pos"], f["to"], f) for f in sorted(fs.get(r["id"], []), key=lambda f: f["t"]) if not f["hidden"]] + [(9e18, r["best"], None, None)]
            for t, p, to, f in ev:
                end = f is None or f["ended"]
                if bar is not None and p > (cur["b"] if cur else bar):
                    if not cur: cur = dict(run=r["id"], a=bar)
                    cur.update(b=round(p, 1), when=f["when"] if f else r["start"] + r["length"], fail=f and f["id"])
                elif bar is None or not cur and p > bar: bar = p
                if cur and (end and r["end"] != "live" or f and to < cur["a"]): size(cur["a"], cur["b"]) >= FLUKE and out.append(dict(cur, going=False)); bar = cur["b"]; cur = None
            if cur: size(cur["a"], cur["b"]) >= FLUKE and out.append(dict(cur, going=True)); bar = cur["b"]; cur = None
        return out[::-1]

    def part(self, tid, pos):
        """'floor 2 mid': the floor, and whether that's its start, middle or end"""
        t = self.db["towers"][tid]; n = self.floor(t, pos); F = {f["n"]: f["start"] for f in t["floors"] if f["start"] is not None}; a = F.get(n, 0); b = min((s for s in F.values() if s > a), default=self.tops().get(tid) or a + 60)
        x = (pos - a) / max(1, b - a)
        if t.get("game") == "tiered": top = self.tops().get(tid); return f"{round(100 * min(1, pos / top))}%" if top and len(t["floors"]) == 1 else f"{self.stage(t, n)} {'start' if x < 1 / 3 else 'mid' if x < 2 / 3 else 'end'}"
        return f"floor {n} {'start' if x < 1 / 3 else 'mid' if x < 2 / 3 else 'end'}"

    def climbs(self, tid, fails):
        """-> function(position) giving (how many climbs got that far, how many climbs there were). A climb starts at the bottom or wherever a fall left you"""
        by = {}; up = []
        for f in fails: by.setdefault(f["run"], []).append(f)
        for r in self.db["runs"].values():
            if r["tower"] != tid: continue
            lo = 0.0; L = sorted(by.get(r["id"], []), key=lambda f: f["t"])
            for f in L:
                if f["pos"] > lo: up.append((lo, f["pos"]))
                lo = f["to"]
            top = (L[-1].get("later") or 0) if L else r["best"]
            if top > lo and not (L and L[-1]["ended"]): up.append((lo, top))
        n = lambda p: sum(a < p - .5 and b >= p - 1 for a, b in up)
        marks = sorted({min(3.0, b) for _, b in up} | {a + 3 for a, _ in up}); most = [(m, n(m)) for m in marks]
        def got(p): a = max(1, n(p)); return a, max([a] + [k for m, k in most if m <= p])
        return got

    def weigh(self, f, n, sc, pb, new, s, reach=(1, 1)):
        """-> importance 1-250 and the parts it came from (0-100)"""
        here = sc.at(f["pos"]); depth = min(1, here / sc.total)
        gap = max(0, sc.at(pb) - here) / sc.mean                       # how many average floors were left to the PB
        lost = 1 - math.exp(-max(0, here - sc.at(f["to"])) / sc.mean / .6)
        p = dict(pb=math.exp(-gap / .5), punish=.5 + .5 * lost if f["ended"] else lost, rare=n ** -.7,
                 newpb=1.0 if new else 0.0, mystery=1.0 if {"Can't explain it", "Flung"} & set(f["reasons"]) else 0.0, reach=1 - (reach[0] / (reach[1] + 1)) ** .6, height=depth)
        base = (s["w_pb"] + s["w_punish"] + s["w_rare"] + s["w_reach"]) or 1
        raw = (s["w_pb"] * p["pb"] + s["w_punish"] * p["punish"] + s["w_rare"] * p["rare"] + s["w_reach"] * p["reach"]) / base + (s["w_newpb"] * p["newpb"] + s["w_mystery"] * p["mystery"]) / 100
        raw *= 1 - min(1, s["w_height"] / 100) * (1 - (.25 + .75 * depth ** .45))
        return round(1 + 249 * min(1, raw)), {k: round(v * 100) for k, v in p.items()}

    def spots(self, tid, fails=None):
        """Groups fails that happened at the same place."""
        groups = []
        for f in sorted(self.live_fails(tid) if fails is None else fails, key=lambda f: f["pos"]):
            if groups and f["pos"] - groups[-1][0]["pos"] <= 3: groups[-1].append(f)
            else: groups.append([f])
        return groups

    def fails_view(self):
        out, s, by, tops = [], self.settings, {t: ([], []) for t in self.db["towers"]}, self.tops()
        for f in self.db["fails"].values(): by[f["tower"]][bool(f["hidden"])].append(f)
        for tid, (shown, hidden) in by.items():
            tw = self.db["towers"][tid]; fluke = {x["fail"]: dict(a=self.part(tid, x["a"]), b=self.part(tid, x["b"])) for x in self.flukes(tid) if x["fail"]} if shown else {}; far = lambda f: dict(pct=self.share(f["pos"], tops[tid]), to_pct=self.share(f["to"], tops[tid]))
            if shown:
                sc, pb, new, high = self.scale(tid, shown), self.pb(tid)[0], self.new_pbs(tid, shown), self.climbs(tid, shown)
                for g in self.spots(tid, shown):
                    key = min(g, key=lambda f: f["made"])["id"]
                    name = next((tw["spots"][f["id"]] for f in g if f["id"] in tw["spots"]), "")
                    turn = {f["id"]: i + 1 for i, f in enumerate(sorted(g, key=lambda f: (f["when"], f["t"])))}
                    for f in g:
                        got = high(f["pos"]); w, parts = self.weigh(f, len(g), sc, pb, f["id"] in new, s, got)
                        out.append({**f, "reach": got, "weight": w, "parts": parts, "newpb": f["id"] in new, "spot": key, "spot_n": len(g), "spot_at": turn[f["id"]], "spot_name": name, "fluke": fluke.get(f["id"]),
                                    "floor": self.floor(tw, f["pos"]), "floor_to": self.floor(tw, f["to"]), **far(f)})
            for f in hidden:
                out.append({**f, "weight": 0, "parts": {}, "newpb": False, "spot": f["id"], "spot_n": 1, "spot_name": "",
                            "floor": self.floor(tw, f["pos"]), "floor_to": self.floor(tw, f["to"]), **far(f)})
        return sorted(out, key=lambda f: f["when"], reverse=True)

    def run_floors(self):
        """run id -> {floor: [passed, not passed, fell below and got back, fell but stayed]}, for every run.
        A try at a floor starts when you get onto it and ends when you reach the next one, fall below it, or the run ends."""
        by = {}
        for f in self.db["fails"].values():
            if not f["hidden"]: by.setdefault(f["run"], []).append(f)
        out = {}
        for r in self.db["runs"].values():
            tw = self.db["towers"][r["tower"]]; R = {}; at = 1; over = False; after = r["best"]
            def row(n): return R.setdefault(n, [0, 0, 0, 0])
            def climb(at, to):
                for n in range(at, to): row(n)[0] += 1
                return max(at, to)
            for f in sorted(by.get(r["id"], ()), key=lambda f: f["t"]):
                a, b = self.floor(tw, f["pos"]), self.floor(tw, f["to"]); at = climb(at, a); after = f["later"]
                if f["ended"]: row(at)[1] += 1; over = True; break
                if b < a:
                    row(a)[1] += 1; at = b
                    if self.floor(tw, f["later"]) >= a: row(a)[2] += 1
                else: row(a)[3] += 1
            if not over:
                at = climb(at, self.floor(tw, after))
                if r["end"] == "win": at = climb(at, len(tw["floors"])); row(at)[0] += 1
                elif r["end"] in ("left", "reset"): row(at)[1] += 1
            out[r["id"]] = R
        return out

    # -- changes to a tower that can be taken back
    def remember(self, tid, what):
        t = self.db["towers"][tid]; u = self.undo.setdefault(self.home(tid), [])
        u.append((tid, what, copy.deepcopy({k: t.get(k) for k in ("floors", "nets", "pb", "difficulty", "pun_auto", "tier", "est", "end", "lower")}))); del u[:-30]

    def undo_last(self, tid):
        u = self.undo.get(self.home(tid))
        if not u: raise ValueError("There's nothing to undo.")
        i, _, old = u.pop()
        if i in self.db["towers"]: self.db["towers"][i].update(old); self.spread(i)

    def undo_text(self, tid):
        """What the undo button takes back. The ones that share a map share that too"""
        u = self.undo.get(self.home(tid)); return None if not u else u[-1][1] + ("" if u[-1][0] == tid or u[-1][0] not in self.db["towers"] else f", in {self.db['towers'][u[-1][0]]['name']}")

    def set_floor(self, tid, n, b):
        t, r = self.db["towers"][tid], self.route(tid); f = next(f for f in t["floors"] if f["n"] == n)
        num = lambda v, lo, hi: None if v is None or v == "" else min(hi, max(lo, float(v)))
        if "start" in b:
            st = num(b["start"], 0, 1e6)
            if n == 1: raise ValueError("The first one always starts at the beginning.")
            if st is not None:
                low = max((x["start"] for x in t["floors"] if x["n"] < n and x["start"] is not None), default=0)
                high = min((x["start"] for x in t["floors"] if x["n"] > n and x["start"] is not None), default=1e9)
                if st <= low + 1: raise ValueError(f"{self.stage(t, n)} has to start after the one before it.")
                if st >= high - 1: raise ValueError(f"{self.stage(t, n)} has to start before the one after it.")
            self.remember(tid, f"floor {n} start"); f["start"] = st
            f["g"] = r.p2g(st) if st is not None and len(r.guide) and st > r.own.end else None
        if "color" in b:                              # yours, or nothing to go back to the wiki's
            c = str(b["color"] or "").lower().lstrip("#")
            if c and not re.fullmatch(r"[0-9a-f]{6}", c): raise ValueError("That isn't a color.")
            self.remember(tid, f"floor {n} color"); f["color"] = c or None
        if "name" in b: self.remember(tid, "stage name"); f["name"] = str(b["name"] or "").strip()[:40] or None
        if "cp" in b: self.remember(tid, "checkpoint"); f["cp"] = bool(b["cp"])
        if "tier" in b: self.remember(tid, "stage difficulty"); f["tier"] = num(b["tier"], 1, 25.99); f["diff"] = None if f["tier"] is None else tiered.to_tower(f["tier"])
        elif "diff" in b and t.get("game") == "tiered": b = {**b}; d = num(b["diff"], .1, 20); f["tier"] = None if d is None else tiered.to_tier(d)
        for k, lo, hi, what in (("diff", .1, 20, "difficulty"), ("len", 1, 1e5, "length"), ("pun", 0, 99, "punishment")):
            if k in b: v = num(b[k], lo, hi); self.remember(tid, f"floor {n} {what}"); f[k] = v
        self.spread(tid)

    # -- clips and storage
    def usage(self):
        n = 0
        for d, _, fs in os.walk(self.root):
            for x in fs:
                if d.endswith("uploads"):
                    continue
                try: n += os.path.getsize(os.path.join(d, x))
                except OSError: pass
        self._use = (time.time(), n); return n

    def storage(self):
        """What takes up the space -> [dict(key, name, size, n, parts = [[name, size, how many]])], biggest first"""
        size = lambda p: os.path.getsize(p) if os.path.exists(p) else 0; D = {}; name = lambda t: self.db["towers"][t]["name"] if t in self.db["towers"] else "Deleted towers"
        clip = {f["clip"]: f for f in self.db["fails"].values() if f["clip"]}; run = {r["id"]: r["tower"] for r in self.db["runs"].values()}
        def add(k, part, n): g = D.setdefault(k, {}).setdefault(part, [0, 0]); g[0] += n; g[1] += 1
        for d, _, fs in os.walk(self.root):
            top = os.path.relpath(d, self.root).split(os.sep)[0]
            for x in fs:
                n = size(os.path.join(d, x)); tid = x.split(".")[0]
                if top == "clips": f = clip.get(x); add("clips", (name(f["tower"]) + (" (favorites)" if f["star"] else "")) if f else "Not used any more", n)
                elif top == "routes": add("towers", name(tid), n)
                elif top == "recent": add("copies", "Your last all jump" if x.startswith("lesson_") else "Your last runs", n)
                elif top == "pending": add("pending", name(run.get(x.split("_")[0])), n)
                elif top == "moves": add("moves", name(run.get(x.replace(".", "_").split("_")[0])), n)
                elif top == "uploads": add("uploads", "", n)
                else: add("rest", {"posters": "Pictures of clips", "scenes": "Your own backgrounds"}.get(top, "Runs, fails and settings"), n)
        out = [dict(key=k, size=sum(v[0] for v in g.values()), n=sum(v[1] for v in g.values()), parts=sorted(([p, *v] for p, v in g.items()), key=lambda p: -p[1])) for k, g in D.items()]
        return sorted(out, key=lambda g: -g["size"])

    def usage_soon(self):
        """Same, but not measured more than once every 20 seconds"""
        return self._use[1] if time.time() - self._use[0] < 20 else self.usage()

    def make_clip(self, fid, src=None):
        f = self.db["fails"][fid]; s = self.settings; src = src or f["src"]
        if not src or not os.path.exists(src):
            raise ValueError("The original recording isn't there any more, so a clip can't be made.")
        a = max(0, f["t"] - s["clip_before"]); dur = f["landed_t"] - a + s["clip_after"]
        dur = min(dur, s["clip_before"] + s["clip_after"] + 12)
        name = fid + ".mp4"; out = os.path.join(self.root, "clips", name)
        r = subprocess.run([ffmpeg(), "-v", "error", "-y", "-ss", f"{a:.2f}", "-t", f"{dur:.2f}", "-i", src, "-threads", "2", "-vf", f"scale=-2:'min({s['clip_res']},ih)'", "-r", str(s["clip_fps"]), "-c:v", "libx264",
                            "-preset", "veryfast", "-b:v", f"{mbps(s)}M", "-maxrate", f"{mbps(s) * 1.4}M", "-bufsize", f"{mbps(s) * 2}M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out],
                           capture_output=True, text=True, creationflags=FLAGS)
        if r.returncode:
            raise ValueError("The clip could not be made: " + r.stderr[-200:])
        with self.lock:
            f["clip"] = name; f["clip_at"] = round(f["t"] - a, 2)
        self.trim(keep=fid)

    def drop_clip(self, f):
        if f["star"]: return                         # favorites are never deleted, whoever asks
        try: os.remove(os.path.join(self.root, "clips", f["clip"]))
        except OSError: pass
        f["clip"] = None; self._use = (0, 0)

    def clear_clips(self, below, tid=None):
        """Delete every clip less important than this. Favorites stay. -> how many"""
        v = [f["id"] for f in self.fails_view() if f["clip"] and not f["star"] and f["weight"] < below and (not tid or f["tower"] == tid)]
        for i in v: self.drop_clip(self.db["fails"][i])
        return len(v)

    def trim(self, keep=None):
        """Over the limit: delete the least important clips first. Favorites are never deleted."""
        limit = self.settings["limit_gb"] * 1e9; used = self.usage()
        if used <= limit:
            return
        w = {f["id"]: f["weight"] for f in self.fails_view()}
        for f in sorted((f for f in self.db["fails"].values() if f["clip"] and not f["star"] and f["id"] != keep), key=lambda f: w.get(f["id"], 0)):
            p = os.path.join(self.root, "clips", f["clip"])
            used -= os.path.getsize(p) if os.path.exists(p) else 0
            self.drop_clip(f)
            if used <= limit:
                break

    # -- adding a recording
    @staticmethod
    def recorded_at(name, src):
        m = re.search(r"(20\d\d)-(\d\d)-(\d\d)[ _T](\d\d)[-.:](\d\d)[-.:](\d\d)", name)
        if m:
            try: return dt.datetime(*map(int, m.groups())).timestamp()
            except ValueError: pass
        return os.path.getmtime(src)

    def session(self, tid, start, new=False):
        prev = max((x for x in self.db["sessions"].values() if x["tower"] == tid and x["start"] <= start), key=lambda x: x["end"], default=None)
        if prev and prev["open"] and not new and 0 <= start - prev["end"] < 300: return prev["id"]
        sid = uuid.uuid4().hex[:8]; self.db["sessions"][sid] = dict(id=sid, tower=tid, start=start, end=start, open=True); return sid

    def add_fail(self, rid, sid, tid, x, base, off, ended=False, src=None, live=False):
        tw = self.db["towers"][tid]; t, pos, landed, to = x; fid = uuid.uuid4().hex[:8]
        skip = not ended and any(abs(a - pos) < 2.5 and abs(b - to) < 4 for a, b in tw["ok_drops"])
        self.db["fails"][fid] = dict(id=fid, run=rid, session=sid, tower=tid, t=round(t, 2), landed_t=round(landed, 2), timer=round(t - off, 2), when=base + t,
                                     pos=round(pos, 1), to=round(to, 1), later=0, ended=ended, reasons=[], note="", hidden=skip, same_drop=skip, star=False, clip=None, clip_at=0,
                                     src=src, live=live, made=time.time())
        return fid

    # -- how you moved
    def known_moves(self, rid, known):
        """Where you were at which time in this run, kept next to the movements. A later part of a run is added on."""
        d = os.path.join(self.root, "moves"); os.makedirs(d, exist_ok=True); p = os.path.join(d, rid + ".json"); known = [[round(float(a), 2), round(float(b), 2)] for a, b in known]
        if not known: return
        try: old = [x for x in json.load(open(p)) if x[0] < known[0][0] or x[0] > known[-1][0]]
        except (OSError, ValueError): old = []
        with open(p, "w") as f: json.dump(sorted(old + known), f)

    def run_moves(self, j, flags=None, started=lambda p: None):
        """Reads movements in a separate program and stores what came out. -> error text or None"""
        o = (self.db["practice"] if j.get("practice") else self.db["runs"]).get(j.get("rid")); j = dict(j, tid=o["tower"]) if o else j      # its session could be in another version by now
        self.save(); p = os.path.join(self.root, "moves", f"job_{uuid.uuid4().hex[:8]}.json"); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf8") as f: json.dump(j, f)
        try:
            from . import desktop
            c = subprocess.Popen(desktop.host() + ["-c", "import sys; from obbytracker.brain import job; job(*sys.argv[1:])", self.root, p], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 creationflags=FLAGS if flags is None else flags, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            started(c); out, err = c.communicate()
            if c.returncode: return err[-600:].decode(errors="replace") or "stopped"
            with self.lock:
                out = json.loads(out); self.db["ways"].update(out.pop("_ways", {}))
                for i, x in out.items():
                    if i in self.db["fails"]: self.db["fails"][i].update(x); x.get("flung") and self.was_flung(self.db["fails"][i])
                self.think(); self.save()
        finally:
            try: os.remove(p)
            except OSError: pass

    def was_flung(self, f):
        """The game threw you, so that's added to the reasons. It counts as unexplained. You can take it off like any other reason"""
        f["flung"] = f["flung_in"] = True
        if "Flung" not in f["reasons"]: f["reasons"] = [r for r in REASONS if r in f["reasons"] or r == "Flung"]

    def think(self):
        from . import brain
        brain.refit(self.db)

    def join_pieces(self):
        """One climb has one clock. Live runs with the same clock are pieces of the same run, so put them back together."""
        db = self.db; live = sorted((r for r in db["runs"].values() if r["file"] == "live"), key=lambda r: r["start"]); keep = []; n = 0
        for r in live:
            k = next((k for k in keep if k["tower"] == r["tower"] and abs(k["t0"] - r["t0"]) < 1.5), None)
            if not k: keep.append(r); continue
            k["line"] = sorted(k["line"] + r["line"], key=lambda x: x[0]); k["best"] = max(k["best"], r["best"]); k["length"] = max(k["length"], r["length"]); k["end"] = "win" if "win" in (k["end"], r["end"]) else "reset" if "reset" in (k["end"], r["end"]) else r["end"]
            if "idle" in k or "idle" in r: k["idle"], k["afk"] = tracker.spans(k.get("idle", []) + r.get("idle", []), 0, k["length"])
            for f in db["fails"].values():
                if f["run"] == r["id"]: f["run"], f["session"] = k["id"], k["session"]
            d = os.path.join(self.root, "moves")
            for x in os.listdir(d) if os.path.isdir(d) else ():
                if x.startswith(r["id"] + "_"): os.replace(os.path.join(d, x), os.path.join(d, k["id"] + x[len(r["id"]):]))
                elif x == r["id"] + ".json":
                    with open(os.path.join(d, x)) as f: old = json.load(f)
                    self.known_moves(k["id"], old); os.remove(os.path.join(d, x))
            S = db["sessions"].get(k["session"]); T = db["sessions"].get(r["session"])
            if S and T: S["end"] = max(S["end"], T["end"])
            del db["runs"][r["id"]]; n += 1
        for r in keep:
            if r["end"] == "live": r["end"] = "cut"           # the program closed during it
        used = {r["session"] for r in db["runs"].values()}
        for x in [x for x in db["sessions"] if x not in used]: del db["sessions"][x]
        for f in db["fails"].values():                        # did you get back up later in the run?
            if n and f.get("live") and f["run"] in db["runs"]:
                f["later"] = max([f["later"]] + [q for t, q in db["runs"][f["run"]]["line"] if t > f["timer"] + 1])
        return n

    def teach(self, tid, fs, fresh=None, tick=None):
        """Learn a tower from someone going through it with checkpoints. Nothing in it counts as a run or a fail.
        tid None = the tower on screen, or a new one set up with fresh = dict(name, difficulty, floors). -> dict about what was learned"""
        ti = self.is_tiered(tid); m = None if ti else vision.read_name([f["strip"] for f in fs if f.get("strip") is not None][5:400]); g = self.game(fs)
        if tid is None: tid = self.by_name(m, g) if m is not None else None
        again = bool(tid and self.db["towers"][tid].get("redo")); r = self.route(tid).copy() if tid and not again else tracker.Route(); had = r.own.end; back, secs = tracker.teach(r, fs, tick)
        if len(r.own) < 20 or secs < 5: raise ValueError("There wasn't enough climbing in that to learn from." if not had else "That didn't line up with what's already known about this tower. It has to start on a part that's already known, best at the " + ("beginning." if ti else "bottom."))
        if had and not self.wrong(tid):
            m2 = r.mixed(self.starts(tid), floor_colors(self.db["towers"][tid]))
            if m2: raise ValueError(f"That doesn't fit: part of floor {m2[0]['floor']} in it looks like floor {m2[0]['like']}. Nothing was changed. Do it again without falling to a lower floor.")
        with self.lock:
            new = tid is None; moved = None; r.trial = [] if r.own.end > had + 1 else r.trial
            if again:
                t = self.db["towers"][tid]; had_ = json.dumps(self.db)
                try: moved = self.moved(tid, self.route(tid), r)
                except Exception:                    # all of it moves or none of it
                    self.db = json.loads(had_); raise
                t.pop("redo"); t.pop("odd", None); t.pop("checked", None); self.impossible()
                if not moved:
                    for x in t["floors"]: x.pop("g", None); x["start"] = 0.0 if x["n"] == 1 else None
                try: os.remove(self.path_of(tid, ".guide.npz"))
                except OSError: pass
            if new:
                f = fresh or {}; tid = self.new_tower(str(f.get("name") or "New tower")[:80], str(f.get("short") or "").strip()[:20], floors=min(100, max(1, int(f.get("floors") or 10))), game=g); d = f.get("difficulty")
                self.db["towers"][tid]["difficulty"] = min(20., max(.1, float(d))) if d not in (None, "") else None
            elif fresh and fresh.get("name") and self.db["towers"][tid]["name"] == "New tower":       # it had already found this tower by itself
                tw = self.db["towers"][tid]; tw["name"] = str(fresh["name"])[:80]; tw["short"] = str(fresh.get("short") or tw["short"]).strip()[:20]
                if fresh.get("difficulty") not in (None, ""): tw["difficulty"] = min(20., max(.1, float(fresh["difficulty"])))
                n = min(100, max(1, int(fresh.get("floors") or 10))); tw["floors"] = tw["floors"][:n] + [dict(n=i + 1, diff=None, start=None) for i in range(len(tw["floors"]), n)]
            if m is not None and not self.db["towers"][tid]["name_mark"]: self.set_mark(tid, m)
            self.spread(tid); self.put_route(tid, r); out = dict(tower=tid, name=self.db["towers"][tid]["name"], back=back, secs=round(secs), had=round(had), now=round(r.own.end), new=new, again=again, moved=moved); self.db["taught"] = dict(out, at=time.time()); self.save()
        return out

    def finish_run(self, rid, known):
        """Fill in what's only known afterwards: best height, height line, and whether you got back up."""
        r = self.db["runs"][rid]; r["best"] = max([q for _, q in known] + [f["pos"] for f in self.db["fails"].values() if f["run"] == rid], default=0)
        r["line"] = [[round(t - r["t0"], 1), round(q, 1)] for t, q in known[::max(3, len(known) // 250)]]
        for f in self.db["fails"].values():
            if f["run"] == rid: f["back"] = round(next((t - f["t"] for t, q in known if t > f["landed_t"] and q >= f["pos"] - .3), 99.0), 1); f["later"] = round(max((q for t, q in known if t >= f["landed_t"]), default=0), 1)

    def ingest_tiered(self, src, name, tid, frames, kept, progress=lambda f, m: None):
        """A recording of a tiered: every run that starts at the beginning counts"""
        if not self.ready(tid): raise ValueError("Show it the obby first, then add this recording again.")
        start = self.recorded_at(name, src) if src else time.time(); rest = tracker.Idle(frames[0]["t"]); c = self.climb(tid); E = []
        for i, f in enumerate(frames):
            f["idle"] = rest.step(f["t"], f["feat"], f.get("go")); E += c.step(f)
            if i % 20 == 0: progress(.9 * i / len(frames), "Looking for runs")
        E += c.leave("cut"); added = []; sid = rid = None; runs = 0; done = []
        with self.lock:
            for e in E:
                if e[0] == "start":
                    sid = sid or self.session(tid, start + e[1]); rid = uuid.uuid4().hex[:8]; t0 = e[1]; runs += 1
                    self.db["runs"][rid] = dict(id=rid, session=sid, tower=tid, start=start + t0, t0=t0, length=0, end="cut", file=name, best=0, line=[], idle=[], afk=0.0)
                elif e[0] == "fail": added.append(self.add_fail(rid, sid, tid, e[1:5], start, t0, e[5], src if kept else None))
                elif e[0] == "end":
                    r = self.db["runs"][rid]; r["length"] = round(e[2] - t0, 2); r["idle"], r["afk"] = tracker.spans(rest.all(), t0, r["length"]); r["end"] = {"checkpoint": "reset", "noclip": "left", "win": "left"}.get(e[1], e[1]); self.finish_run(rid, e[4]); self.db["sessions"][sid]["end"] = start + e[2]
                    if e[1] == "win": e[3] and self.mark_win(rid, True, "top") or r.update(**({} if e[3] else {"ask": True}))
                    done.append((dict(rid=rid, tid=tid, src=src, start=t0, length=e[2] - t0 + 1.5, t0=t0, gentle=False), e[4]))
            if sid: self.db["sessions"][sid]["open"] = False
            if not runs: raise ValueError("It didn't see a run from the beginning in that.")
            self.db["files"][name] = dict(tower=tid, added=time.time(), fails=len(added)); self.save()
        for i, (j, known) in enumerate(done):
            if src: progress(.9 + .05 * i / len(done), "Reading your key presses and turns"); self.known_moves(j["rid"], known); self.run_moves(j)
        w = {f["id"]: f["weight"] for f in self.fails_view()}
        for fid in added:
            if src and w[fid] >= self.settings["clip_min"]: self.make_clip(fid, src)
        self.save(); return tid, added

    def ingest(self, src, name, tid, frames, kept, progress=lambda f, m: None):
        """Add a recording. tid None = read the tower from the screen, separately for every run in it."""
        if self.is_tiered(tid): return self.ingest_tiered(src, name, tid, frames, kept, progress)
        start = self.recorded_at(name, src)
        runs = [r for r in tracker.split_runs(frames) if r["end"] != "cut" or frames[r["i1"]]["t"] - frames[r["i0"]]["t"] > 5]
        if not runs:
            m = vision.Mode()
            if sum(m.step(f.get("blue")) for f in frames) > len(frames) * .3: raise ValueError("That's all practice or all jump mode, so there are no fails to count. Use Add a tower to learn the tower from it.")
            raise ValueError("No run timer was found. The timer at the top of the screen has to be visible, and Roblox has to fill the whole recording.")
        added, sid, prev_t, done = [], None, None, []
        for i, r in enumerate(runs):
            fs = frames[r["i0"]:r["i1"] + 1]
            progress(i / len(runs) * .9, "Working out the tower")
            t = tid or self.identify(fs, False) or prev_t
            if t is None or not self.ready(t): raise ValueError((f"{self.db['towers'][t]['name']} isn't set up yet." if t else "That tower has no data yet.") + " Teach it first with Add a tower and mark its floors, then add this recording again.")
            rest = tracker.Idle(r["off"] if fs[0]["t"] - r["off"] < 3 else fs[0]["t"])      # whether you were tabbed out can't be seen in a recording
            for f in fs: rest.step(f["t"], f["feat"], f.get("go"))
            idle, afk = tracker.spans(rest.all(), r["off"], fs[-1]["t"] - r["off"])
            for f in fs: f["idle"] = 2 * any(a <= f["t"] - r["off"] <= b for a, b in idle)
            progress((i + .2) / len(runs) * .9, "Learning the route")
            new = self.route(t).copy(); had = new.own.end; tracker.learn(new, fs, r["end"] == "reset")
            with self.lock: self.put_route(t, new)
            progress((i + .6) / len(runs) * .9, "Looking for fails")
            w = self.follow(t, r["off"])
            for f in fs: w.step(f["t"], f["feat"], new, f.get("go"), f["idle"], f.get("jpg") or b"")
            found = tracker.trust(w.fails(True), had)
            with self.lock:
                if sid is None or t != prev_t: sid = self.session(t, start + fs[0]["t"])
                rid = uuid.uuid4().hex[:8]; S = self.db["sessions"][sid]; S["end"] = start + fs[-1]["t"]
                self.db["runs"][rid] = dict(id=rid, session=sid, tower=t, start=start + fs[0]["t"], t0=r["off"], length=round(fs[-1]["t"] - r["off"], 2), end=r["end"], file=name, best=0, line=[], idle=idle, afk=min(afk, round(fs[-1]["t"] - r["off"], 2)))
                for x in found: added.append(self.add_fail(rid, sid, t, x, start, r["off"], src=src if kept else None))
                if r["end"] == "reset":
                    a, q = w.last_spot(new); added.append(self.add_fail(rid, sid, t, (a, q, fs[-1]["t"], 0.0), start, r["off"], True, src if kept else None))
                elif r["end"] == "left" and (w.strayed() or w.loose) and self.at_top(t, w.known()[-1][1]) == "no":      # fell, never got back to the route, left
                    a, q = w.last_spot(new); added.append(self.add_fail(rid, sid, t, (a, q, fs[-1]["t"], 0.0), start, r["off"], True, src if kept else None))
                elif w.loose: added.append(self.add_fail(rid, sid, t, w.loose[0], start, r["off"], src=src if kept else None))      # the recording stops before you're back anywhere it knows
                self.finish_run(rid, tracker.solid(w.known()))
                if r["end"] == "left":
                    top = self.at_top(t, w.known()[-1][1] if w.known() else 0)
                    if top == "no" and self.at_top(t, self.db["runs"][rid]["best"]) != "no": top = "maybe"
                    if top == "yes": self.mark_win(rid, True, "top")
                    elif top == "maybe": self.db["runs"][rid]["ask"] = True
                done.append((dict(rid=rid, tid=t, src=src, start=fs[0]["t"], length=fs[-1]["t"] - fs[0]["t"] + 1.5, t0=fs[0]["t"], gentle=False), w.known()))
                if r["end"] == "left": S["open"] = False; sid = None
            prev_t = t
        for i, (j, known) in enumerate(done):
            progress(.8 + .1 * i / len(done), "Reading your key presses and turns"); self.known_moves(j["rid"], known); self.run_moves(j)
        with self.lock:
            self.db["files"][name] = dict(tower=prev_t, added=time.time(), fails=len(added)); self.save()
        w = {f["id"]: f["weight"] for f in self.fails_view()}
        want = [f for f in added if w[f] >= self.settings["clip_min"] and not self.db["fails"][f]["hidden"]]
        for i, fid in enumerate(want):
            progress(.9 + .1 * i / len(want), f"Saving clip {i + 1} of {len(want)}"); self.make_clip(fid, src)
        self.save(); return prev_t, added
