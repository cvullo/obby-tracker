"""Keeps your movements from every run, compares fails with your successful tries, and keeps the guesses up to date."""
import glob, json, os, re, sys, time
import numpy as np
from . import guess, ways

SHOW = .30          # below this it says it isn't sure


def save_moves(root, rid, r, t0, piece=False):
    """piece: a few seconds around one moment, kept until the whole run has been read"""
    if piece: rid += "_p"
    d = os.path.join(root, "moves"); os.makedirs(d, exist_ok=True); k = r["keys"] if r["keys"].dtype == bool else r["keys"] >= guess.CUT; seen = guess.Moves(r["keys"], r["turn"], t0, r["fps"]).seen
    p = os.path.join(d, f"{rid}_{int(t0 * 10) % 10 ** 9}.npz"); tmp = p + ".tmp.npz"
    np.savez_compressed(tmp, keys=np.packbits(k, axis=0), n=len(k), fps=r["fps"], seen=seen, turn=np.float16(r["turn"]), t0=float(t0)); os.replace(tmp, p); return seen


class Library:
    """Everything recorded about how you moved, per run"""

    def __init__(self, root): self.root, self.have = root, {}

    def run(self, rid):
        fs = sorted(glob.glob(os.path.join(self.root, "moves", rid + "_*.npz")))
        fs = [f for f in fs if ".tmp" not in f]; kp = os.path.join(self.root, "moves", rid + ".json"); key = (tuple(fs), os.path.exists(kp) and os.path.getmtime(kp))
        if self.have.get(rid, (None,))[0] != key:
            out = []
            try: known = np.array(json.load(open(kp)), float).reshape(-1, 2)
            except (OSError, ValueError): known = np.zeros((0, 2))
            for f in fs:
                try:
                    with np.load(f) as z: k = np.unpackbits(z["keys"], axis=0, count=int(z["n"])).astype(bool); m = guess.Moves(k, z["turn"].astype(np.float32), float(z["t0"]), int(z["fps"])); m.seen = bool(z["seen"]); out.append((m, known[(known[:, 0] >= m.t0 - 1) & (known[:, 0] <= m.t0 + len(m.k) / guess.HZ + 1)]))
                except Exception: pass
            self.have[rid] = (key, out)
        return self.have[rid][1]


def tries(db, lib, f):
    """Every time you got past this spot: [(how many tries ago, movements, time)]"""
    p = f["pos"]; out = []; runs = sorted((r for r in db["runs"].values() if r["tower"] == f["tower"]), key=lambda r: -r["start"])
    bad = {}
    for x in db["fails"].values(): bad.setdefault(x["run"], []).append(x["t"]) if not x["hidden"] else None
    for r in runs:
        for m, K in lib.run(r["id"]):
            if not m.seen or len(K) < 2: continue
            T, Q = K[:, 0], K[:, 1]; w = min(.4, p); i = np.where((Q[:-1] <= p - w) & (Q[1:] > p - w) & (T[1:] - T[:-1] < 2.5))[0]; last = -9
            for j in i[::-1]:
                t = T[j] + (p - w - Q[j]) / max(1e-6, Q[j + 1] - Q[j]) * (T[j + 1] - T[j]) + w
                if abs(t - last) < 3 or (r["id"] == f["run"] and abs(t - f["t"]) < 3): continue
                on = (T > t) & (T < t + 6) & (Q > p + 1.2)
                if on.any() and not any(abs(b - t) < 2 for b in bad.get(r["id"], ())): out.append((len(out), m, t)); last = t
        if len(out) >= 40: break
    return out


def study(db, lib, f, own=None):
    """Compare one fail with your successful tries. -> what gets saved with it, or None if its movements weren't recorded"""
    m = own
    if m is None:
        c = [m for m, K in lib.run(f["run"]) if m.t0 <= f["t"] - 1 and f["t"] <= m.t0 + len(m.k) / guess.HZ + .5]
        if not c: return None
        m = c[0]
    if not m.seen: return dict(x=None, why=[], same=0, nokeys=True)
    x = m.cut(f["t"])
    if x is None: return None
    c = guess.compare(x, tries(db, lib, f)); return dict(x=[round(float(v), 3) for v in guess.features(x, c)], why=guess.say(c), same=c["n"], nokeys=False, did=guess.did(x))


NOTE = (("Turned too early", r"turn\w* .{0,12}(early|soon)|(early|soon)\w* turn"), ("Turned too late", r"turn\w* .{0,12}late|late\w* turn|didn'?t turn"), ("Wrong angle", r"angle"),
        ("Jumped too early", r"jump\w* .{0,12}(early|soon)|early jump"), ("Jumped too late", r"jump\w* .{0,12}late|late jump|didn'?t jump|walked off"), ("Hit my head", r"\bhead"), ("Lodge", r"\blodge"), ("Truss", r"\btruss"), ("Client object", r"client.?object|\bplatform|button|conveyor|\bvine|fad(e|ed|ing)\b|honey"))


def reasons(f):
    """What you said it was: the reasons you picked, otherwise what your note says"""
    return f["reasons"] or [r for r, p in NOTE if re.search(p, f.get("note", "").lower())]


def taught(f): return f["hidden"] and not f.get("auto") and not f.get("same_drop")


try:
    with open(os.path.join(os.path.dirname(__file__), "training.json"), encoding="utf8") as _f: TRAINING = json.load(_f)      # fails somebody already explained, so the guesses don't start from nothing
except (OSError, ValueError): TRAINING = []


def refit(db):
    """Learn from every reason and every 'not a fail' as they stand now, then guess again for the rest."""
    F = list(db["fails"].values()); R = {f["id"]: reasons(f) for f in F}
    T = guess.Teacher([(np.array(f["x"]), R[f["id"]], f["tower"], f["pos"]) for f in F if f.get("x") and R[f["id"]] and not f["hidden"]]
                      + [(np.array(e["x"]), e["reasons"], e["tower"], e["pos"]) for e in TRAINING if e["id"] not in db["fails"] and len(e["x"]) == len(guess.FEATS)])
    N = guess.NotFail([f for f in F if taught(f)], [f for f in F if not f["hidden"] and (R[f["id"]] or f.get("sure"))])
    for f in F:
        if f.get("x"):
            p = T.guess(np.array(f["x"]), f["tower"], f["pos"]); o = np.argsort(-p)[:3]; f["guess"] = [[guess.REASONS[i], round(float(p[i]), 2)] for i in o if p[i] >= SHOW]; f["rough"] = False
            if not f["guess"] and f.get("why"): f["guess"] = [[guess.REASONS[o[0]], round(float(p[o[0]]), 2)]]
            if not f["guess"] and not f.get("same") and f.get("did"): f["guess"] = [[guess.rough(f["did"]), .3]]; f["rough"] = True      # nothing to compare it with yet
        if R[f["id"]] or f.get("sure") or f.get("same_drop") or taught(f): f["maybe"] = 0; continue
        c = N.chance(f); f["maybe"] = round(c, 2) if c >= .5 else 0
        hide = c >= .88 and N.n >= 6 and not f["ended"] and f["pos"] - f["to"] < 6       # only small ones, and only once you've shown it enough
        if hide != bool(f.get("auto")): f["auto"] = hide; f["hidden"] = hide


def fill(root, db):
    """Fails from before it wrote down what you did around them"""
    lib = Library(root); n = 0
    for f in db["fails"].values():
        if not f.get("x") or f.get("did"): continue
        for m, _ in lib.run(f["run"]):
            x = m.cut(f["t"]) if m.t0 <= f["t"] - 1 and f["t"] <= m.t0 + len(m.k) / guess.HZ + .5 else None
            if x is not None: f["did"] = guess.did(x); n += 1; break
    if n: refit(db)
    return n


def told(f, before):
    """Your first reason for a fail is the test of the guess it had. -> kept for the guess record"""
    if not before and f["reasons"] and "told" not in f: g = f.get("guess"); f["told"] = g[0][0] if g else None


def big(f): return f["pos"] - f["to"] >= 8 or f["ended"]


def typed(r, src, t0, always=False):
    """Uses what was really pressed on the keyboard when the game's key display wasn't on screen (or always, if you want that)"""
    from . import keys
    if not len(r["keys"]) or not always and guess.Moves(r["keys"], r["turn"], t0, r["fps"]).seen: return r
    k = keys.load(str(src) + keys.EXT, t0, len(r["keys"]), r["fps"])
    return r if k is None else dict(r, keys=k)


def job(root, path):
    """Runs as its own lowest-priority program. Reads a finished run (or the moments around one fail) from its small video."""
    import cv2
    from . import moves
    cv2.setNumThreads(1)
    j = json.load(open(path, encoding="utf8")); db = json.load(open(os.path.join(root, "data.json"), encoding="utf8")); lib = Library(root); mark = [time.perf_counter()]
    def pause():
        d = time.perf_counter() - mark[0]
        if j.get("rest") and d > .02: time.sleep(d * j["rest"]); mark[0] = time.perf_counter()
    ui = j.get("ui") or db.get("ui", 1); game = (db["towers"].get(j.get("tid")) or {}).get("game", "tea"); mode = db["settings"].get("keys", "auto")
    def read(start, length, t0, **k):
        r = moves.read(j["src"], start, length, ui=ui, game=game, **k)
        if game == "tiered": x = typed(r, j["src"], t0, True); return x if x is not r else dict(r, keys=np.zeros((len(r["keys"]), 9), np.float32))      # no game key display there, so only the keyboard can tell
        return r if mode == "screen" else typed(r, j["src"], t0, mode == "keyboard")
    if j.get("practice"):                          # only the moments around your tries, the rest isn't needed
        for a, b in j["wins"]:
            r = read(max(0, a - j["t0"]), b - a, max(a, j["t0"]), pause=pause)
            if len(r["keys"]) > 60: save_moves(root, j["rid"], r, max(a, j["t0"]))
        return print(json.dumps({"_ways": {j["tid"]: ways.jumps(db, lib, j["tid"])}}))
    r = read(j.get("start"), j.get("length") or (7.6 if j.get("fail") else None), j["t0"], pause=pause if j.get("gentle", True) else None); out = {}
    if len(r["keys"]) > 60:
        if j.get("fail"):
            f = db["fails"].get(j["fail"]); s = study(db, lib, f, guess.Moves(r["keys"], r["turn"], j["t0"], r["fps"])) if f else None
            if s: out[j["fail"]] = s; save_moves(root, j["rid"], r, j["t0"], True)
            if f and big(f): out.setdefault(j["fail"], {})["flung"] = moves.flung(j["src"], f["t"] - j["t0"])
        elif "spot" in j:                          # you made a jump you had failed in this run: now there's something to compare those fails with
            save_moves(root, j["rid"], r, j["t0"], True)
            for f in db["fails"].values():
                if f["run"] == j["rid"] and abs(f["pos"] - j["spot"]) < 2 and not f["hidden"]:
                    s = study(db, lib, f); pause()
                    if s: out[f["id"]] = s
        else:
            save_moves(root, j["rid"], r, j["t0"]); drop_pieces(root, j["rid"], j["t0"], j["t0"] + len(r["keys"]) / r["fps"])
            for f in db["fails"].values():         # this run's fails, and older ones that had few tries to compare with
                if f["tower"] == j["tid"] and (f["run"] == j["rid"] or f.get("same", 0) < 4 or f["reasons"]):
                    s = study(db, lib, f); pause()
                    if s: out[f["id"]] = s
                    if f["run"] == j["rid"] and "flung" not in f and big(f) and f["t"] > j["t0"]: out.setdefault(f["id"], {})["flung"] = moves.flung(j["src"], f["t"] - j["t0"]); pause()
        if not j.get("fail") and "spot" not in j: out["_ways"] = {j["tid"]: ways.jumps(db, lib, j["tid"])}
    print(json.dumps(out))


def drop_pieces(root, rid, a, b):
    """The whole run is there now, so the moments kept from it while it was going on aren't needed"""
    for p in glob.glob(os.path.join(root, "moves", rid + "_p_*.npz")):
        try:
            with np.load(p) as z: t = float(z["t0"])
            if a - 2 <= t <= b + 2: os.remove(p)
        except (OSError, ValueError, KeyError): pass


if __name__ == "__main__": job(*sys.argv[1:])
