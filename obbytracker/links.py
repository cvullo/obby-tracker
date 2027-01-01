"""The same obby at another FPS, or in the other game: one map for both, everything you did in them apart.

The tower that owns the map has the files in routes/, the others point at it with "link". What belongs to the map is kept the same in all of them, so
everything else can go on reading its own tower. Changed something of the map in one? spread() gives it to the rest."""
import copy, json, os, uuid
from . import tiered, tracker

LAYOUT = "nets", "end", "jump_names", "skips", "maybe", "odd", "ok_drops", "lower", "redo", "go"     # of a tower
FLOOR = "n", "start", "g", "cp", "name", "color"                  # of a floor or stage. How hard it is stays with each of them
FILES = ".npz", ".guide.npz", ".geo.json"                         # the route, somebody else's full run, and what's built of it in 3D
FIT = .2                # two obbies have to recognize at least this much of each other before they can be the same one
AGAIN = 300             # practice this close to a session belongs to it


def kind(fps): fps = int(float(fps or 60)); return 60 if fps <= 60 else min(fps, 144)


def usual(fps):
    """What a measured FPS was most likely set to"""
    x = min((60, 75, 90, 100, 120, 144), key=lambda x: abs(x - fps)); return 144 if fps >= 144 else x if abs(x - fps) <= .06 * x else int(round(fps))


class Links:
    """The part of Store that's about this"""

    def home(self, tid):
        """The tower whose map this one uses, mostly itself"""
        T = self.db["towers"]; h = (T.get(tid) or {}).get("link"); return h if h in T else tid

    def group(self, tid): h = self.home(tid); return [i for i in self.db["towers"] if self.home(i) == h]

    def spread(self, tid):
        """The map of this one changed, so it changes in the ones it's shared with"""
        T = self.db["towers"]; t = T[tid]; G = self.group(tid)
        for i in G:
            x = T[i]
            if len(G) > 1 and len({T[k].get("game", "tea") for k in G}) > 1: x["both"] = True      # the games color their floors differently
            else: x.pop("both", None)
            if i == tid: continue
            for k in LAYOUT:
                if k in t: x[k] = copy.deepcopy(t[k])
                else: x.pop(k, None)
            old = {f["n"]: f for f in x["floors"]}
            x["floors"] = [{"diff": None, **{k: v for k, v in old.get(f["n"], {}).items() if k not in FLOOR}, **{k: f[k] for k in FLOOR if k in f}} for f in t["floors"]]; x.pop("checked", None)

    def put_route(self, tid, r): self.routes[self.home(tid)] = r; self.save_route(tid)

    def path_of(self, tid, ext=".npz"): return os.path.join(self.root, "routes", self.home(tid) + ext)

    def link_old(self):
        """The same obby at two FPS from before they shared anything. Only where nothing has to be moved, the rest can be connected by hand"""
        T = self.db["towers"]; n = 0
        for i, t in list(T.items()):
            if t.get("link") and t["link"] not in T: t.pop("link")
            if t.get("game") != "tiered" or t.get("apart") or len(self.group(i)) > 1 or self.has(i): continue
            o = self.best([x for x in self.versions(i) if x != i and not T[x].get("apart")])
            if o and not t.get("redo"): t["link"] = self.home(o); self.spread(self.home(o)); n += 1
        return n

    def has(self, tid): return self.home(tid) in self.routes and self.route(tid).length > 0 or os.path.exists(self.path_of(tid))

    # -- versions
    def versions(self, tid):
        """This obby at every FPS you have it at, shared map or not"""
        T = self.db["towers"]; b = lambda t: tiered.key(t.get("base") or t["name"]); return [i for i, t in T.items() if t.get("game") == "tiered" and b(t) == b(T[tid])] if self.is_tiered(tid) else [tid]

    def version_at(self, tid, fps):
        T = self.db["towers"]; L = [i for i in dict.fromkeys(self.versions(tid) + self.group(tid)) if self.is_tiered(i) and kind(T[i].get("fps")) == kind(fps)]
        return tid if tid in L else next(iter(L), None)

    def best(self, L): return max(L, key=lambda i: (self.has(i), self.played(i)), default=None)

    def played(self, tid): return max((x["start"] for k in ("sessions", "practice") for x in self.db[k].values() if x["tower"] == tid), default=0)

    def which(self, tid, fps=None):
        """These look the same. The one at this FPS if it's known, otherwise the one you played last"""
        G = self.group(tid); at = [i for i in G if fps and kind(self.db["towers"][i].get("fps")) == kind(fps)]; return max(at or G, key=lambda i: (self.played(i), i == tid))

    # -- connecting and separating
    fit = None

    def order(self, a, b):
        """-> (whose map stays, whose goes). The longer one stays"""
        return (b, a) if self.has(b) and (not self.has(a) or self.route(b).length >= self.route(a).length) or not self.has(a) else (a, b)

    def compare(self, a, b, connect=True):
        """Does the slow part of connect() or move() ahead of time"""
        T = self.db["towers"]
        if a in T and b in T and self.home(a) != self.home(b) and self.is_tiered(a) == self.is_tiered(b) and self.has(a) and self.has(b) and (self.is_tiered(a) or len(T[a]["floors"]) == len(T[b]["floors"])):
            keep, go = self.order(a, b) if connect else (b, a); self.onto(go, keep)

    def onto(self, a, b):
        """Where places in a are in b -> function. ValueError if they don't look like the same obby. Takes seconds, so the answer is kept and can be asked for before anything gets locked"""
        old, new = self.route(a), self.route(b); A, B = (self.db["towers"][x]["name"] for x in (a, b)); hit = []; was = self.fit
        if was and was[0] is old and was[1] is new and was[2] == (len(old.own), len(new.own)): return was[3]
        f = old.onto(new)
        if f:
            o = old.own; P = range(0, len(o), max(1, len(o) // 80))
            for i in P: k, s = new.own.find(o.feats[i], f(o.pos[i]), 4); hit.append(k is not None and s >= tracker.SURE)
        if not hit or sum(hit) / len(hit) < FIT: raise ValueError(f"{A} and {B} don't look enough alike to be the same obby. Nothing was changed.")
        self.fit = (old, new, (len(old.own), len(new.own)), f); return f

    def shift(self, f, runs, pruns, fails):
        """Everything that happened in these, at the same places on another map"""
        to = lambda p: None if p is None else round(f(p), 1)
        for x in fails:
            for k in ("pos", "to", "later"):
                if x.get(k): x[k] = to(x[k])
        for r in runs + pruns: r["best"] = to(r["best"]) if r["best"] else 0; r["line"] = [[a, to(b)] for a, b in r["line"]]
        for r in pruns: r["from"] = to(r["from"]) if r["from"] else 0; r["falls"] = [[x[0], *map(to, x[1:3]), *x[3:]] for x in r["falls"]]
        for p in self.known_files(runs, pruns):
            try:
                with open(p) as h: L = json.load(h)
                with open(p, "w") as h: json.dump([[a, round(f(b), 2)] for a, b in L], h)
            except (OSError, ValueError): pass

    def known_files(self, runs, pruns): return [os.path.join(self.root, "moves", k + ".json") for k in {r["id"] for r in runs} | {r["prac"] for r in pruns}]

    def did(self, tid):
        """-> runs, practice runs and fails in it"""
        return [[x for x in self.db[k].values() if x["tower"] == tid] for k in ("runs", "pruns", "fails")]

    def connect(self, a, b):
        """a and b are the same obby: one map from now on. -> the tower that owns it"""
        T = self.db["towers"]; A, B = self.group(a), self.group(b); ti = self.is_tiered(a); what = "obby" if ti else "tower"
        if self.home(a) == self.home(b): raise ValueError("Those two share their map already.")
        if ti != self.is_tiered(b): raise ValueError("A tiered and a tower can't be the same.")
        if T[a].get("redo") or T[b].get("redo"): raise ValueError(f"One of them is being redone. Show it that {what} first.")
        if not ti and self.has(a) and self.has(b) and len(T[a]["floors"]) != len(T[b]["floors"]): raise ValueError("They don't have the same number of floors. Nothing was changed.")
        keep, go = self.order(a, b)
        f = self.onto(go, keep) if self.has(go) else None; old = self.home(go); new = self.home(keep); G = self.group(go); mine = lambda t: {k: copy.deepcopy(t[k]) for k in (*LAYOUT, "floors", "link", "apart", "pb", "both") if k in t}
        keepers = {i: mine(T[i]) for i in A + B}; D = {i: self.did(i) for i in G}; runs, pruns, fails = ([x for i in G for x in D[i][k]] for k in range(3)); files = {}; n = self.amount(A + B)
        was = [(x, {k: copy.deepcopy(x[k]) for k in ("pos", "to", "later", "best", "line", "from", "falls") if k in x}) for L in (runs, pruns, fails) for x in L] if f else []
        for p in self.known_files(runs, pruns) if f else ():
            try:
                with open(p, "rb") as h: files[p] = h.read()
            except OSError: pass
        for i in G:
            if f: self.carry(i, f)
            T[i]["link"] = new; T[i].pop("apart", None)
        for i in A + B: T[i].pop("apart", None)
        k, g = T[new], T[old]
        if f:                                            # what you marked on the one that goes isn't lost
            if sum(x["start"] is not None for x in g["floors"]) > sum(x["start"] is not None for x in k["floors"]): k["floors"] = [{**{"diff": None}, **{q: v for q, v in next((y for y in k["floors"] if y["n"] == x["n"]), {}).items() if q not in FLOOR}, **{q: x[q] for q in FLOOR if q in x}} for x in g["floors"]]
            k["jump_names"] = k.get("jump_names", []) + [x for x in g.get("jump_names", []) if all(abs(x["at"] - y["at"]) > .6 for y in k.get("jump_names", []))]
            k["ok_drops"] = k["ok_drops"] + [x for x in g["ok_drops"] if x not in k["ok_drops"]]; k["nets"] = k["nets"] or g["nets"]; k["end"] = k.get("end") or g.get("end")
            self.drop_learned(G)
        self.spread(new); self.files_away(old); [self.undo.pop(i, None) for i in A + B]
        def back():
            if self.amount(A + B) != n: raise ValueError("You've played it since. Use Separate instead.")
            self.files_back(old); self.routes.pop(old, None)
            for i, x in keepers.items():
                t = self.db["towers"][i]; [t.pop(k, None) for k in (*LAYOUT, "floors", "link", "apart", "pb", "both", "checked")]; t.update(x)
            for x, v in was: x.update(v)
            for p, v in files.items():
                with open(p, "wb") as h: h.write(v)
        self.changed("connected", A + B, back); return new

    def amount(self, L): return [sum(x["tower"] in L for x in self.db[k].values()) for k in ("runs", "pruns", "fails")]

    def carry(self, tid, f):
        """Puts all there is about one tower where it is on another map"""
        t = self.db["towers"][tid]; to = lambda p: None if p is None else round(f(p), 1)
        for x in t["floors"]:
            if x["start"] is not None: x["start"] = 0.0 if x["n"] == 1 else to(x["start"])
            x.pop("g", None)
        for x in t["nets"]: x["at"] = [to(v) for v in x["at"]]; x["g"] = None
        if t["pb"]: t["pb"]["pos"] = to(t["pb"]["pos"])
        if t.get("end"): t["end"] = to(t["end"])
        for x in t.get("jump_names", []): x["at"] = to(x["at"])
        t.pop("maybe", None); t["skips"] = [dict(x, a=to(x["a"]), b=to(x["b"])) for x in t.get("skips", []) if x["sure"]]
        t["ok_drops"] = [[to(a), to(b)] for a, b in t["ok_drops"]]; self.shift(f, *self.did(tid))

    def drop_learned(self, L):
        """What practice in these taught it and isn't saved yet still has the old places"""
        d = os.path.join(self.root, "pending"); P = {i for i, p in self.db["practice"].items() if p["tower"] in L}
        for x in os.listdir(d) if os.path.isdir(d) else ():
            if x.endswith(".npz") and x.split("_")[0] in P:
                try: os.remove(os.path.join(d, x))
                except OSError: pass

    def files_away(self, tid):
        """Its own files aren't used any more. They stay until the program closes, so it can be undone"""
        self.routes.pop(tid, None)
        for x in FILES:
            p = os.path.join(self.root, "routes", tid + x)
            if os.path.exists(p): os.replace(p, p + ".was")

    def files_back(self, tid):
        for x in FILES:
            p = os.path.join(self.root, "routes", tid + x)
            if os.path.exists(p + ".was"): os.replace(p + ".was", p)

    def files_clean(self):
        d = os.path.join(self.root, "routes")
        for x in os.listdir(d):
            if x.endswith(".was"):
                try: os.remove(os.path.join(d, x))
                except OSError: pass

    def files_copy(self, a, b, move=False):
        d = os.path.join(self.root, "routes")
        for x in FILES:
            p, q = os.path.join(d, a + x), os.path.join(d, b + x)
            if move:
                if os.path.exists(p): os.replace(p, q)
                continue
            try: os.remove(q)
            except OSError: pass
            if os.path.exists(p):
                with open(p, "rb") as f, open(q + ".tmp", "wb") as g:
                    while v := f.read(1 << 22): g.write(v)
                os.replace(q + ".tmp", q)

    def hand_over(self, tid, move):
        """The owner goes its own way: the next one gets the map, with or without leaving a copy. -> the new owner"""
        T = self.db["towers"]; L = [i for i in self.group(tid) if i != tid]; new = max(L, key=self.played)
        if move: r = self.routes.pop(tid, None); self.files_copy(tid, new, True); r is None or self.routes.__setitem__(new, r)
        else: self.files_copy(tid, new); self.routes.pop(new, None)
        for i in L: T[i]["link"] = new
        T[new].pop("link"); return new

    def separate(self, tid):
        """From now on this one has a map of its own. It starts out as a copy"""
        T = self.db["towers"]; G = self.group(tid); h = self.home(tid)
        if len(G) < 2: raise ValueError("It doesn't share its map with anything.")
        if self.has(h): self.save_route(h)
        if tid == h: self.hand_over(tid, False)
        else: self.files_copy(h, tid); self.routes.pop(tid, None); T[tid].pop("link")
        T[tid]["apart"] = True; [self.undo.pop(i, None) for i in G]; left = [i for i in G if i != tid]
        if len(left) == 1: T[left[0]]["apart"] = True
        self.spread(tid); self.spread(left[0])
        def back():
            o = self.home(left[0]); self.files_away(tid); T = self.db["towers"]; T[tid]["link"] = o; T[tid].pop("apart", None); [T[i].pop("apart", None) for i in left]; self.spread(o)
        self.changed("separated", G, back)

    def take_off(self, tid):
        """Delete one that has nothing in it"""
        T = self.db["towers"]; G = self.group(tid)
        if any(x["tower"] == tid for k in ("runs", "practice", "pruns") for x in self.db[k].values()) or len(G) < 2 and self.route(tid).length: raise ValueError("That one has data.")
        if len(G) > 1 and self.home(tid) == tid: self.hand_over(tid, True)
        del T[tid]; self.routes.pop(tid, None); self.undo.pop(tid, None); self.db["ways"].pop(tid, None); self.changes = [c for c in self.changes if tid not in c["tids"]]
        for i in G:
            if i != tid: self.spread(i); break

    # -- taking back what isn't about one tower's data
    def changed(self, what, tids, back): self.changes.append(dict(what=what, tids=list(tids), back=back)); del self.changes[:-20]

    def change_back(self, tid):
        """Takes back the last one that had to do with this tower"""
        c = next((c for c in reversed(self.changes) if tid in c["tids"]), None)
        if not c: raise ValueError("There's nothing to undo.")
        later = self.changes[self.changes.index(c) + 1:]
        if any(set(x["tids"]) & set(c["tids"]) for x in later): raise ValueError("Something was changed after that. Undo that first.")
        c["back"](); self.changes = [x for x in self.changes if x is not c]
        if "moved" not in c["what"]: [self.undo.pop(i, None) for i in c["tids"]]
        return c

    # -- which version you played
    def move(self, ids, to, run=None):
        """These sessions were in another version: everything in them goes there. ids: sessions, or practice that isn't in one. run: only this run of it"""
        db = self.db; T = db["towers"]; ids = [db["runs"][run]["session"]] if run else ids; L = [db["sessions"].get(i) or db["practice"].get(i) for i in ids]
        if not L or None in L: raise ValueError("That session isn't there any more.")
        if to not in T: raise ValueError("Unknown tower.")
        src = L[0]["tower"]
        if any(x["tower"] != src for x in L): raise ValueError("Those are from different obbies.")
        if src == to: raise ValueError("It's in that one already.")
        if to not in set(self.versions(src)) | set(self.group(src)): raise ValueError("That's a different obby.")
        if run:
            r = db["runs"][run]
            if r["end"] == "live": raise ValueError("That run is still going. Change it when it's over, or change the whole session.")
            s = L[0]; o = s.get("of"); new = o if o in db["sessions"] and db["sessions"][o]["tower"] == to else next((i for i, x in db["sessions"].items() if x.get("of") == s["id"] and x["tower"] == to), None)      # others of this session could be there already
            if not new and sum(x["session"] == s["id"] for x in db["runs"].values()) == 1: run = None       # that's all there is in it
        keys = "tower", "session", "pos", "to", "later", "best", "line", "from", "falls"; was = []; files = {}
        if run:
            new = new or uuid.uuid4().hex[:8]; made = new not in db["sessions"]; runs = [r]; fails = [f for f in db["fails"].values() if f["run"] == run]; prac = []; S = []; sid = set()
        else:
            S = [x for x in L if x["id"] in db["sessions"]]; sid = {x["id"] for x in S}; runs = [r for r in db["runs"].values() if r["session"] in sid]; R = {r["id"] for r in runs}; fails = [f for f in db["fails"].values() if f["run"] in R]
            near = lambda p: any(p["start"] < s["end"] + AGAIN and p["start"] + p["length"] > s["start"] - AGAIN for s in S)
            prac = [p for p in db["practice"].values() if p["tower"] == src and (p["id"] in ids or p["session"] in sid or p["session"] is None and near(p))]; new = None; made = False
        P = {p["id"] for p in prac}; pruns = [x for x in db["pruns"].values() if x["prac"] in P]
        far = self.onto(src, to) if self.home(src) != self.home(to) and self.has(src) and self.has(to) else None; J = S + prac + runs + pruns + fails
        if self.home(src) != self.home(to) and not self.has(to): raise ValueError(f"{T[to]['name']} has no map yet, so there's nowhere to put the runs. Show it that obby first, or connect the two in Obby data.")
        was = [(x, {k: copy.deepcopy(x[k]) for k in keys if k in x}) for x in J]
        if far:
            for p in self.known_files(runs, pruns):
                try:
                    with open(p, "rb") as h: files[p] = h.read()
                except OSError: pass
            self.shift(far, runs, pruns, fails)
        for x in J: self.into(x, to)
        names = {x["file"] for x in runs}; F = [x for k, x in db["files"].items() if k in names and x.get("tower") == src and all(y["tower"] == to for y in db["runs"].values() if y["file"] == k)]
        for x in F: x["tower"] = to
        if run:
            if made: db["sessions"][new] = dict(id=new, tower=to, start=r["start"], end=r["start"] + r["length"], open=False, of=s["id"])
            n = db["sessions"][new]; n["start"] = min(n["start"], r["start"]); n["end"] = max(n["end"], r["start"] + r["length"])
            for x in runs + fails: x["session"] = new
        gone = [x for x in db["sessions"].values() if run and x["id"] == s["id"] and not any(y["session"] == x["id"] for y in db["runs"].values())]
        for x in gone: del db["sessions"][x["id"]]
        def back():
            for x in gone: db["sessions"][x["id"]] = x
            for x, v in was: self.into(x, v["tower"]); x.update(v)
            for p, v in files.items():
                with open(p, "wb") as h: h.write(v)
            for x in F: x["tower"] = src
            for k in ("runs", "fails"):                  # and what came after it
                for x in db[k].values():
                    s = db["sessions"].get(x["session"])
                    if s and s["id"] in sid: self.into(x, s["tower"])
            if made and not any(x["session"] == new for x in db["runs"].values()): db["sessions"].pop(new, None)
        self.changed("moved a run" if run else "moved a session", [src, to], back); return to

    def into(self, x, to):
        """One run, fail, session or practice is in this tower now"""
        T = self.db["towers"]; a = T.get(x["tower"]); x["tower"] = to
        if a and "spots" in a and x["id"] in a["spots"] and a is not T[to]: T[to]["spots"][x["id"]] = a["spots"].pop(x["id"])

    def set_version(self, session, fps, told=False, run=None):
        """This session was played at this FPS. Makes that version of the obby if you don't have it yet. session: one id or several. told: you said so, and then
        measuring doesn't change it again. -> the tower it's in now"""
        ids = [session] if isinstance(session, str) else list(session); x = self.db["sessions"].get(ids[0]) or self.db["practice"].get(ids[0]) if ids else None
        with self.lock:
            if not x: raise ValueError("That session isn't there any more.")
            src = x["tower"]
            if not self.is_tiered(src): raise ValueError("Only tiereds have a version for every FPS.")
            fps = int(round(float(fps)))
            if not 30 <= fps <= 1000: raise ValueError("FPS has to be between 30 and 1000.")
            if x.get("told") and not told: return src
            if kind(self.db["towers"][src].get("fps")) != kind(fps):
                to = self.version_at(src, fps); made = None if to else self.version_make(src, fps)
                try: to = self.move(ids, to or made, run)
                except ValueError:
                    if made: self.take_off(made)
                    raise
                if made:
                    c = self.changes[-1]; back = c["back"]
                    def both():
                        back()
                        try: self.take_off(made)
                        except ValueError: pass
                    c["back"] = both
            else: to = src
            if told:
                for i in ids:
                    if i in self.db["sessions"] and not run: self.db["sessions"][i]["told"] = True
            self.save(); return to

    def version_make(self, tid, fps):
        t = self.db["towers"][tid]; return self.new_tiered(t.get("base") or t["name"], fps, t.get("by"), link=tid)
