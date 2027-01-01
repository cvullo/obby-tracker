"""Local-only web server for the window. Listens on this computer and nowhere else."""
import base64, json, os, re, shutil, sys, threading, time, traceback, urllib.parse as up, uuid, webbrowser, subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import audio, badges, brain, desktop, map as maps, shaft, tiered, updater, vision
from .live import Live
from .store import Store, REASONS, DEFAULTS, QUALITY, FLAGS, ffmpeg

HERE = os.path.dirname(os.path.abspath(__file__))
VIDEO = (".mp4", ".mkv", ".mov", ".webm", ".avi")
job = dict(busy=False, name="", progress=0, msg="", error=None, done=0, last=None)
S: Store = None
L: Live = None
B: badges.Badges = None
FONTS = {"/font/" + x.split(".")[0]: x for x in ("ubuntu.ttf", "ubuntub.ttf", "fredoka.woff2", "luckiest.woff2", "comic.woff2")}
BOOT = uuid.uuid4().hex[:8]
PORT = 8765


def learn(frames, src, name, tid, fresh, kept, run=False):
    """Teach a tower, from a video or from what was seen live"""
    try:
        if frames is None: frames = vision.read_video(src, lambda f: job.update(progress=f * .7, msg="Watching the video"), S.is_tiered(tid))
        for i in range(1, min(75, len(frames))):         # the video started with the last seconds of another run
            a, b = frames[i - 1]["timer"], frames[i]["timer"]
            if isinstance(a, float) and isinstance(b, float) and b < a - 5 and b < 5: frames = frames[i:]; break
        L.hold = True; time.sleep(.1)
        while L.route_busy: job.update(msg="Finishing the last run first"); time.sleep(.5)
        got = S.teach(tid, frames, fresh, lambda f: job.update(progress=.7 + .3 * f, msg="Cutting out the tries that went back to a checkpoint")); job.update(last=dict(taught=got, name=name)); L.say("taught", got)
        if run and S.is_tiered(tid):
            try: S.ingest_tiered(src, name, tid, frames, kept, lambda f, m: job.update(msg=m)); job["last"]["run"] = True
            except ValueError as e: L.say("no run in it", e)
    except ValueError as e: job.update(error=str(e))
    except Exception as e: traceback.print_exc(); L.say("teaching failed", traceback.format_exc()); job.update(error=f"Something went wrong: {e}")
    finally:
        L.hold = False
        if src and not kept:
            try: os.remove(src)
            except OSError: pass
        job.update(busy=False, done=job["done"] + 1)


def teach(b, frames=None, src=None, name="", kept=True):
    tid = b.get("tower") or None
    if tid and tid not in S.db["towers"]: raise ValueError("Unknown tower.")
    with S.lock:
        if job["busy"]: raise ValueError("Already working on something. Wait for it to finish.")
        job.update(busy=True, name=name or "your all jump", progress=0, msg="Starting", error=None)
    threading.Thread(target=learn, args=(frames, src, name, tid, None if tid else dict(name=b.get("name"), short=b.get("short"), difficulty=b.get("difficulty"), floors=b.get("floors")), kept, str(b.get("run") or "") in ("1", "True")), daemon=True).start()


def analyze(src, name, tid, kept):
    try:
        frames = vision.read_video(src, lambda f: job.update(progress=f * .6, msg="Watching the recording"), S.is_tiered(tid))
        t, added = S.ingest(src, name, tid, frames, kept, lambda f, m: job.update(progress=.6 + .4 * f, msg=m))
        job.update(last=dict(tower=t, fails=len(added), name=name))
    except ValueError as e:
        job.update(error=str(e))
    except Exception as e:
        traceback.print_exc(); job.update(error=f"Something went wrong: {e}")
    finally:
        if not kept:
            try: os.remove(src)
            except OSError: pass
        job.update(busy=False, done=job["done"] + 1)


def start(src, name, tid, kept):
    with S.lock:
        if job["busy"]:
            raise ValueError("Already working on a recording. Wait for it to finish.")
        if name in S.db["files"]:
            raise ValueError("That recording was already added.")
        if tid and tid not in S.db["towers"]:
            raise ValueError("Unknown tower.")
        job.update(busy=True, name=name, progress=0, msg="Starting", error=None)
    threading.Thread(target=analyze, args=(src, name, tid, kept), daemon=True).start()


def folder_files():
    d = S.settings["folder"]; out = []
    if os.path.isdir(d):
        for sub in [d] + [os.path.join(d, x) for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))]:
            try:
                for x in os.listdir(sub):
                    if x.lower().endswith(VIDEO):
                        p = os.path.join(sub, x); st = os.stat(p)
                        out.append(dict(name=x, path=p, size=st.st_size, time=st.st_mtime, added=x in S.db["files"]))
            except OSError:
                pass
    return sorted(out, key=lambda f: -f["time"])[:40]


def scenes(own=None):
    """theme -> its background picture. One you picked yourself goes first."""
    out = {}
    for mine, d in ((False, os.path.join(HERE, "scenes")), (True, os.path.join(S.root, "scenes"))):
        if own in (None, mine) and os.path.isdir(d): out.update({x[:-4]: os.path.join(d, x) for x in os.listdir(d) if x.endswith(".jpg")})
    return out


def tops():
    """tower -> seconds of clean climbing at its top, or None when the top isn't known"""
    if hasattr(S, "tops"): return S.tops()
    return {t: S.route(t).length or None for t in S.db["towers"]}


def percent(x):
    """The same wording as pf() in app.html"""
    return "0%" if x <= 0 else "under 0.1%" if x < .1 else f"{x:.1f}".removesuffix(".0") + "%" if x < 9.95 else f"{min(99, int(x + .5))}%"


# -- clips: size, length and a still picture of each
CL = dict(info={}, names=None); STILL = threading.BoundedSemaphore(2)


def mp4_seconds(path):
    """How long a video is, from its header. Only a few bytes get read"""
    try:
        with open(path, "rb") as f:
            at, end = 0, os.path.getsize(path)
            while at + 8 <= end:
                f.seek(at); h = f.read(16); n, k = int.from_bytes(h[:4], "big"), h[4:8]; head = 8
                if n == 1: n, head = int.from_bytes(h[8:16], "big"), 16
                if n == 0: n = end - at
                if n < head: return 0
                if k == b"moov": end = at + n; at += head; continue
                if k == b"mvhd":
                    f.seek(at + head); b = f.read(32); num = lambda i, j: int.from_bytes(b[i:j], "big"); scale, dur = (num(20, 24), num(24, 32)) if b[0] else (num(12, 16), num(16, 20))
                    return round(dur / scale, 1) if scale else 0
                at += n
    except OSError: pass
    return 0


def clips():
    """fail -> [bytes, seconds] of its clip"""
    d = os.path.join(S.root, "clips"); info = CL["info"]; seen = {}
    try:
        for x in os.scandir(d):
            if x.name.endswith(".mp4"):
                n = x.stat().st_size; old = info.get(x.name); seen[x.name] = old if old and old[0] == n else [n, mp4_seconds(x.path)]
    except OSError: pass
    CL["info"] = seen
    if CL["names"] != (now := {(k, v[0]) for k, v in seen.items()}):       # still pictures of clips that are gone go too
        CL["names"] = now; keep = {f"{k[:-4]}_{n}.jpg" for k, n in now}; d = os.path.join(S.root, "posters")
        for x in os.listdir(d) if os.path.isdir(d) else ():
            if x.endswith(".jpg") and x not in keep:
                try: os.remove(os.path.join(d, x))
                except OSError: pass
    return {f["id"]: seen[f["clip"]] for f in S.db["fails"].values() if f["clip"] and f["clip"] in seen}


def poster(fid):
    """A small picture of the moment of the fail, made the first time it's asked for"""
    f = S.db["fails"][fid]; src = os.path.join(S.root, "clips", f["clip"] or "-"); d = os.path.join(S.root, "posters")
    if not os.path.exists(src): raise ValueError("That clip is gone.")
    p = os.path.join(d, f"{f['clip'][:-4]}_{os.path.getsize(src)}.jpg")
    if not os.path.exists(p):
        os.makedirs(d, exist_ok=True); tmp = p + uuid.uuid4().hex[:6] + ".tmp.jpg"
        with STILL:                                                        # never more than two at once
            for at in (f["clip_at"] or 0, 0):
                subprocess.run([ffmpeg(), "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", src, "-frames:v", "1", "-an", "-vf", "scale=480:-2", "-threads", "1", "-q:v", "5", tmp], capture_output=True, creationflags=FLAGS, timeout=30)
                if os.path.exists(tmp): os.replace(tmp, p); break
    if not os.path.exists(p): return picture(S.route(f["tower"]), f["pos"])
    with open(p, "rb") as h: return h.read()


def state():
    with S.lock:
        fails = S.fails_view(); floors = S.run_floors(); tw = {}
        for tid, t in S.db["towers"].items():
            r = S.route(tid); sc = S.scale(tid); pb, hand, best = S.pb(tid); 
            fl = [{**f, "auto": None if sc.auto[f["n"]] is None else round(sc.auto[f["n"]], 1), "worth": round(sc.value[f["n"]], 1),
                   "measured": sc.measured.get(f["n"]), "fails_n": sc.counts.get(f["n"], 0), "pun_now": sc.pun[f["n"]]} for f in t["floors"]]
            tw[tid] = {**t, "floors": fl, "length": round(r.length, 1), "own": round(r.own.end, 1), "guide": len(r.guide) > 0, "views": 0 if t.get("redo") else len(r.own) + len(r.guide), "redo": bool(t.get("redo")), "wrong": [] if t.get("redo") else S.wrong(tid),
                       "name_mark": bool(t["name_mark"]), "ready": S.ready(tid), "pb": dict(pos=round(pb, 1), hand=hand, best=round(best, 1)), "undo": S.undo_text(tid), "home": S.home(tid), "change": next((c["what"] for c in reversed(S.changes) if tid in c["tids"]), None),
                       "pts": dict(starts=sc.starts, base=sc.base, rate=sc.rate, top=[sc.value[n] for n in sc.ns], total=sc.total)}
            tw[tid].pop("ok_drops"); tw[tid].pop("checked", None); tw[tid].pop("odd", None); tw[tid].pop("maybe", None); tw[tid].pop("spots")
        runs = {k: {**{a: b for a, b in r.items() if a != "line"}, "fl": floors[k], "line_n": len(r["line"])} for k, r in S.db["runs"].items()}
        return dict(towers=tw, update=U.info(), practice=S.practice(), ways=S.db["ways"], beat=S.db["beat"], pruns={k: {**{a: b for a, b in r.items() if a != "line"}, "falls": S.falls(r), "line_n": len(r["line"])} for k, r in S.db["pruns"].items() if r["tower"] in S.db["towers"]}, flukes={t: [{**x, "pa": S.part(t, x["a"]), "pb": S.part(t, x["b"])} for x in S.flukes(t)] for t in S.db["towers"]}, tops=tops(), clips=clips(), sessions=S.db["sessions"], runs=runs, fails=fails, settings=S.settings, defaults=DEFAULTS, quality=QUALITY, taught=taught(),
                    reasons=REASONS, usage=S.usage_soon(), job=job, badges=B.info(), scenes={k: int(os.path.getmtime(v)) for k, v in scenes().items()}, own=list(scenes(True)), wiki=list(scenes(False)), version=S.version + B.version + (U.new or {}).get("build", 0))


def taught():
    """How the guesses are doing: how many reasons there are, and how often the guess was one you then picked"""
    F = S.db["fails"].values(); T = [f for f in F if f.get("told")]
    return dict(n=sum(1 for f in F if f.get("x") and not f["hidden"] and brain.reasons(f)), no=sum(map(brain.taught, F)), tested=len(T), right=sum(f["told"] in f["reasons"] for f in T))


def picture(r, pos):
    """The closest picture there is, from your own runs if possible, otherwise from the guide"""
    best = None
    for v, want, late in ((r.own, pos, 0), (r.guide, r.p2g(pos), .5)):
        i = min((i for i in range(len(v)) if v.jpgs[i]), key=lambda i: abs(v.pos[i] - want), default=None)
        if i is not None and (best is None or abs(v.pos[i] - want) + late < best[0]): best = (abs(v.pos[i] - want), v.jpgs[i])
    if best is None: raise ValueError("No picture of that spot yet.")
    return best[1]


OV = dict(move=0.0, key=None, fail=None, proc=None)
RAMP = [(0, 37, 99, 235), (.15, 22, 163, 74), (.28, 240, 208, 30), (.4, 245, 130, 20), (.53, 220, 38, 38), (.67, 240, 80, 170), (.83, 122, 32, 190), (1, 4, 4, 7)]     # the importance colors


OVC = dict(abyss=('#142637', '#24504f', '#e9f5f5', '#a3c0c6'), misery=('#191614', '#5f4c39', '#f8efdd', '#bfb09a'), manor=('#38264a', '#9c6238', '#fff2dc', '#d6bccb'), starry=('#12124a', '#3b35a8', '#f3f1ff', '#aeb0e8'), horizon=('#2a1a1a', '#7d2b22', '#fdeeda', '#d3b09c'))      # card, edge, text, small text


def tier_color(t):
    """The TTO color of its tier, written like the floor colors"""
    return tiered.LIST["colors"].get(str(int(t.get("tier") or 0)), "")


def latest():
    """Your last fail, ready to be drawn on the overlay"""
    t = L.tid; key = (S.version, t)
    if OV["key"] == key: return OV["fail"]
    with S.lock: f = next((f for f in S.fails_view() if not f["hidden"] and (not t or f["tower"] == t)), None)
    out = None
    if f:
        x = min(1, max(0, (f["weight"] - 1) / 249)); i = next(i for i in range(1, len(RAMP)) if x <= RAMP[i][0]); a, b = RAMP[i - 1], RAMP[i]; k = (x - a[0]) / (b[0] - a[0])
        c = [round(a[j] + (b[j] - a[j]) * k) for j in (1, 2, 3)]; tw = S.db["towers"][f["tower"]]; mm = lambda s: f"{int(s // 60)}:{int(s % 60):02d}"
        ti = tw.get("game") == "tiered"; fc = next((q.get("color") for q in tw["floors"] if q["n"] == f["floor"]), None) or ti and tier_color(tw) or ((badges.TEA.get(badges.key(tw["name"])) or {}).get("fc") or [""] * 999)[f["floor"] - 1:][:1]; fc = fc if isinstance(fc, str) else (fc or [""])[0]
        q = [int(fc[j:j + 2], 16) / 255 for j in (0, 2, 4)] if fc else [.93, .95, .98]
        for _ in range(60):                                      # light enough to read
            if q[0] * .3 + q[1] * .59 + q[2] * .11 > .5: break
            q = [min(1, (v + .004) * 1.08) for v in q] if max(q) < .97 else [v + (1 - v) * .05 for v in q]
        lost = round(f["pos"] - f["to"]); top = tops().get(f["tower"]); pc = lambda k, v: f[k] if f.get(k) is not None else min(99.9, max(0, v) / top * 100) if top else None
        up, to = pc("pct", f["pos"]), pc("to_pct", f["to"]); down = f["floor_to"] < f["floor"]; much = None if up is None or to is None else percent(max(.05, up - to))
        gone = much or f"{lost}s"; what = f"Lost the run at {mm(f['timer'])}" if f["ended"] else f"Dropped to {S.stage(tw, f['floor_to']).replace('Floor', 'floor')}, lost {gone}" if down else f"Lost {gone}"
        k = f["spot_at"]
        if k > 1: what += f", {k}{'th' if k % 100 in (11, 12, 13) else {1: 'st', 2: 'nd', 3: 'rd'}.get(k % 10, 'th')} time here"
        why = ", ".join(f["reasons"]) or (("Maybe " if f.get("rough") or f["guess"][0][1] < .5 else "Probably ") + f["guess"][0][0].lower() if f.get("guess") else "")
        hx = lambda v: "#%02x%02x%02x" % tuple(v)
        out = dict(w=f["weight"], col=hx(c), ink="#17130a" if c[0] * .3 + c[1] * .59 + c[2] * .11 > 125 else "#ffffff", floor=S.stage(tw, f["floor"]), fcol=hx([round(v * 255) for v in q]),
                   spot=(f", {percent(up)}" if up is not None else "" if f["spot_name"] else f", {mm(f['pos'])} up") + (f"  {f['spot_name']}" if f["spot_name"] else ""), what=what, why=why, fluke=f"Fluke: {f['fluke']['a']} to {f['fluke']['b']}".replace("floor ", "") if f.get("fluke") else "")
    OV["key"], OV["fail"] = key, out; return out


def doing():
    """What the tracker is up to when there's more to say than your latest fail. -> (title, line under it, color) or None"""
    i = L.status; le = L.lesson; inf = L.info(); idle = inf["idle"] if L.run or L.prac else False; name = lambda: S.db["towers"][L.tid]["name"]
    if L.error: return "Problem", str(L.error)[:70], "bad"
    if le:
        n = round(len(le["fs"]) / 5); mm = f"{n // 60}:{n % 60:02d}"
        if L.learning: return "Learning the obby" if inf["lesson"]["ti"] else "Learning your all jump", f"{le['name']}, {mm} seen so far", "good"
        if inf["lesson"]["full"]: return "That's all it can remember", f"{le['name']}, {mm} seen. Open Obby Tracker and press Done", "bad"
        why = "Not while you're spectating" if i == "spectating" else f"Get back in the {'obby' if inf['lesson']['ti'] else 'tower'}, or press Done"
        return ("Not learning right now", f"{le['name']}, {mm} seen. {why}", "bad") if n else (f"Ready to learn {le['name']}", "Play it from the beginning to the end" if inf["lesson"]["ti"] else "Enter the tower in all jump mode", "mid")
    if job["busy"]: return "Working on " + job["name"], f"{job['msg']}, {round(job['progress'] * 100)}%", "mid"
    if i == "practice":
        if idle: return "AFK", "The clock's paused until you move", "dim"
        r = inf["prun"]
        if r:
            t = L.prac and L.prac["tower"] or L.tw.tid; top = tops().get(t); f = lambda x: percent(100 * x / top) if top else S.part(t, x)
            F = r["fails"]; n = len(F); best = r["top"] is None or r["b"] > r["top"] + .5
            line = f"Best from here {f(max(r['top'], r['b']))}, {nth(r['n'] + 1)} run" if r["n"] else "First run from here"
            if n: q, to, cp = F[-1]; last = "used noclip" if to is None else "back to checkpoint" if cp else f"fell {percent(max(.05, 100 * (q - to) / top))}" if top else f"fell {round(q - to)}s"
            if r["over"] == "top": return f"Got to the top from {f(r['a'])}", f"{nth(r['n'] + 1)} run from here", "good", f"{n or 'No'} fail{'s' * (n != 1)}"
            return f"{'Last run' if r['over'] else 'Practice'}: {f(r['a'])} to {f(r['b'])}", line, "dim" if r["over"] else "good" if best and r["n"] else "mid", f"{n} fail{'s' * (n != 1)}, last at {S.stage(S.db['towers'][t], S.floor(S.db['towers'][t], q)).replace('Floor', 'floor')}, {f(q)}: {last}" if n else "No fails"
        if inf["untracked"] is not None: return inf["untracked"] or "Unknown tower", "No data for this tower yet", "bad"
        t = L.prac and L.prac["tower"] or L.tw.tid; return (f"Practicing {S.db['towers'][t]['name']}", "A run starts when you climb", "mid") if t else ("Practice", "Working out which tower this is", "mid")
    if i == "spectating": return "Spectating", "Nothing counts while you watch", "dim"
    if i == "waiting" and L.tw.lost: return "Don't know this obby", "Pick it in Obby Tracker if it's a tiered you track", "dim"
    if i == "waiting": return "Not in a tower", "Saving your last run" if L.child is not None else "Go climb something", "dim"
    if i == "naming": return "New run", "Reading the tower's name", "mid"
    if i == "untaught": return L.unknown or "Unknown tower", "No data for this tower yet", "bad"
    if i == "starting": return "Starting", "Getting a picture of Roblox", "dim"
    if i == "tracking" and L.tid in S.db["towers"]:
        if idle: return "AFK", "The clock's paused until you move", "dim"
        if latest() is None: return "Tracking " + name(), "No fails yet. Don't choke", "good"


def nth(k): return f"{k}{'th' if k % 100 in (11, 12, 13) else {1: 'st', 2: 'nd', 3: 'rd'}.get(k % 10, 'th')}"


def this_run():
    """The run going on: where you are, how far it got, and its fails"""
    r = L.run and S.db["runs"].get(L.run.get("id")); t = L.tid; p = L.pos
    if not r or L.status != "tracking" or t not in S.db["towers"]: return ""
    with S.lock: n = sum(f["run"] == r["id"] and not f["hidden"] for f in S.db["fails"].values())
    top = tops().get(t); f = lambda x: percent(100 * x / top) if top else S.part(t, x); best = max(r["best"], p or 0)
    return f"This run: got to {f(best)}, {n or 'no'} fail{'s' * (n != 1)}"


def ongoing():
    """You're past your old PB right now: from where, and how far you've got"""
    t = L.tid; key = (S.version, t)
    if OV.get("fk") != key:
        with S.lock: x = S.flukes(t)[:1] if t in S.db["towers"] else []
        OV["fk"], OV["fl"] = key, x[0] if x and x[0]["going"] and L.run and x[0]["run"] == L.run.get("id") else None
    x = OV["fl"]
    if not x or L.pos is None or L.pos < x["a"]: return ""
    return f"Past your PB: {S.part(t, x['a'])} to {S.part(t, x['b'])} so far".replace("floor ", "")


def overlay():
    s = S.settings; move = time.time() < OV["move"]; now = doing() if s["ov_status"] else None
    return dict(boot=BOOT, on=s["overlay"], show=bool(L.focused) and s["live"], move=move, size=s["ov_size"], alpha=min(1, max(.25, s["ov_alpha"] / 100)), x=s["ov_x"], y=s["ov_y"], fail=latest(), card=now, up="" if now or not s["ov_status"] else ongoing(), run="" if now or not s["ov_status"] else this_run(), look=OVC.get(s["theme"]))


def overlay_keeper(port):
    """Keeps the overlay's window running while it's turned on"""
    bad = 0; made = 0
    while True:
        p = OV["proc"]
        if S.settings["overlay"] and (p is None or p.poll() is not None) and bad < 4:
            if p is not None: bad = bad + 1 if time.time() - made < 60 else 1; err = p.stderr.read()[-400:].decode(errors="replace") if p.stderr else ""; L.say("overlay stopped", p.returncode, err)
            if bad < 4:
                made = time.time(); OV["proc"] = subprocess.Popen(desktop.host() + ["-c", "import sys; from obbytracker.overlay import main; main(int(sys.argv[1]), sys.argv[2])", str(port), BOOT], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                 cwd=os.path.dirname(HERE), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
        elif not S.settings["overlay"]:
            bad = 0
            if p and p.poll() is not None: OV["proc"] = None
        time.sleep(1)


def leave():
    """Quit was pressed: save what's going on, then stop"""
    time.sleep(.3); L.stop = True; desktop.close(); time.sleep(1.5); L.lesson_keep(True)
    with S.lock: S.save(); os._exit(0)


def calm(*tids):
    """Nothing may be using their maps while those change hands"""
    G = {i for t in tids for i in S.group(t)}; n = lambda t: bool(t) and t in G
    if n(L.tid) or n(L.tw.tid) or n((L.prac or {}).get("tower")): raise ValueError("You're in it right now. Leave it first.")
    if job["busy"] or n((L.lesson or {}).get("tid")): raise ValueError("It's being learned right now. Wait until that's done.")
    if L.route_busy or L.child is not None: raise ValueError("It's still learning from your last run. Try again in a minute.")


def new_ways(tids):
    """Runs went to another version, so the ways you do a jump are counted again in both"""
    from . import ways
    try:
        with S.lock: db = json.loads(json.dumps({k: S.db[k] for k in ("towers", "runs", "fails", "pruns")}))
        lib = brain.Library(S.root); got = {t: ways.jumps(db, lib, t) for t in tids if t in db["towers"]}
        with S.lock: S.db["ways"].update({t: v for t, v in got.items() if v or t in S.db["ways"]}); S.save()
    except Exception as e: L.say("ways not counted again", repr(e))


def post(path, b):
    db = S.db
    if path == "/api/analyze":
        ok = {f["path"] for f in folder_files()}
        if b["path"] not in ok:
            raise ValueError("That file isn't in your recordings folder.")
        return start(b["path"], os.path.basename(b["path"]), b.get("tower") or None, True)
    if path == "/api/teach":
        do = b.get("do")
        if do == "start":
            if b.get("tower") and b["tower"] not in db["towers"]: raise ValueError("Unknown tower.")
            if S.is_tiered(b.get("tower")): return L.lesson_start(b["tower"], None)
            if not b.get("tower") and not str(b.get("name") or "").strip(): raise ValueError("Give the new tower a name first.")
            if not b.get("tower") and not str(b.get("short") or "").strip(): raise ValueError("Fill in the short name too. It's what the game shows under the timer, like ToTW.")
            return L.lesson_start(b.get("tower") or None, {k: b.get(k) for k in ("name", "short", "difficulty", "floors")})
        if do == "cancel": return L.lesson_cancel()
        if do == "done":
            if job["busy"]: raise ValueError("Still working on something else. Try again in a moment.")
            x = L.lesson_stop(); return teach(dict(x["fresh"] or {}, tower=x["tid"]), x["fs"])
        if b["path"] not in {f["path"] for f in folder_files()}: raise ValueError("That file isn't in your recordings folder.")
        return teach(b, None, b["path"], os.path.basename(b["path"]))
    if path == "/api/badges":
        if "user" in b: B.set_user(b["user"]); db["settings"]["roblox"] = B.d["user"]; S.save()
        else: B.wake.set()
        return
    if path == "/api/overlay/at":
        with S.lock: db["settings"].update(ov_x=int(b["x"]), ov_y=int(b["y"])); S.save()
        return
    if path == "/api/update/install": return dict(version=U.install(lambda: not L.busy and not job["busy"]))
    if path == "/api/window": return L.say("window", *b["say"])
    if path == "/api/overlay/hello": return L.say("overlay on", b)
    if path == "/api/overlay/move": OV["move"] = time.time() + 180 if b.get("on") else 0; return
    if path == "/api/scene":
        k = re.sub(r"\W", "", str(b["theme"]))[:20]; d = os.path.join(S.root, "scenes"); f = os.path.join(d, k + ".jpg")
        if b.get("data"):
            x = base64.b64decode(b["data"])
            if x[:2] != b"\xff\xd8" or len(x) > 2e7: raise ValueError("That picture could not be used.")
            os.makedirs(d, exist_ok=True)
            with open(f, "wb") as h: h.write(x)
        elif os.path.exists(f): os.remove(f)
        S.version += 1; return
    if path == "/api/quit": threading.Thread(target=leave, daemon=True).start(); return
    if path == "/api/clip":                 # takes a while, so nothing else waits for it
        S.make_clip(b["id"]); return S.save()
    if path == "/api/link" and b.get("to"): calm(b["id"], b["to"]); S.compare(b["id"], b["to"])        # slow, so it's done before the lock
    if path == "/api/version":
        x = db["sessions"].get(b["ids"][0]) or db["practice"].get(b["ids"][0]); to = x and (b.get("to") or S.is_tiered(x["tower"]) and S.version_at(x["tower"], b["fps"]))
        if to: S.compare(x["tower"], to, False)
    with S.lock:
        if path == "/api/fail":
            f = db["fails"][b["id"]]; tw = db["towers"][f["tower"]]
            if "reasons" in b: had = f["reasons"]; f["reasons"] = [r for r in REASONS if r in b["reasons"]]; brain.told(f, had)
            if "sure" in b: f["sure"] = bool(b["sure"])
            if "note" in b: f["note"] = str(b["note"])[:500]
            if "star" in b: f["star"] = bool(b["star"])
            if "hidden" in b:
                f["hidden"] = bool(b["hidden"]); f["auto"] = f["same_drop"] = False; f["sure"] = not f["hidden"]; pair = [f["pos"], f["to"]]
                if not f["ended"]:
                    if f["hidden"]: tw["ok_drops"].append(pair)
                    elif pair in tw["ok_drops"]: tw["ok_drops"].remove(pair)
                    S.spread(tw["id"])
            if "spot_name" in b:
                g = next((g for g in S.spots(f["tower"]) if any(x["id"] == f["id"] for x in g)), [f])
                for x in g: tw["spots"].pop(x["id"], None)
                if b["spot_name"].strip(): tw["spots"][f["id"]] = b["spot_name"].strip()[:60]
            if any(k in b for k in ("reasons", "note", "hidden", "sure")): S.think()
        elif path == "/api/clip/delete":
            if "ids" in b:                          # several at once, from the Clips page. Favorites stay
                go = [f for f in (db["fails"].get(i) for i in b["ids"]) if f and f["clip"] and not f["star"]]
                for f in go: S.drop_clip(f)
                S.save(); return dict(deleted=len(go))
            f = db["fails"][b["id"]]
            if f["star"]: raise ValueError("Favorites can't be deleted. Take it out of your favorites first.")
            if f["clip"]: S.drop_clip(f)
        elif path == "/api/update/check": U.check()
        elif path == "/api/storage/clear":              # copies of things that are already learned
            if L.child is not None or job["busy"]: raise ValueError("It's still saving something. Try again in a minute.")
            d = os.path.join(S.root, "recent")
            for x in os.listdir(d) if os.path.isdir(d) else (): os.remove(os.path.join(d, x))
            S.usage()
        elif path == "/api/clips/clear":
            n = S.clear_clips(float(b["below"]), b.get("tower")); S.save(); return dict(deleted=n)
        elif path == "/api/prun":
            r = db["pruns"][b["id"]]
            if r["end"] == "live": raise ValueError("That run is still going.")
            if b.get("do") == "accident": S.accident(b["id"])
            elif b.get("do") == "delete": del db["pruns"][b["id"]]
            elif b.get("do") == "fine":                 # not a fail, here or in real runs, from now on
                x = S.falls(r)[int(b["i"])]
                if x[2] is None: raise ValueError("Noclip ended that run. Use the button for that.")
                if len(x) > 3: r["falls"].remove(x)
                else: db["towers"][r["tower"]]["ok_drops"].append([x[1], x[2]]); S.spread(r["tower"])
        elif path == "/api/run":
            if db["runs"][b["id"]]["end"] in ("live", "practice"): raise ValueError("That run can't be marked.")
            S.mark_win(b["id"], bool(b["win"]), "you")
        elif path == "/api/tower":
            t = db["towers"][b["id"]]
            if "redo" in b:
                if L.tid == t["id"]: raise ValueError("You're in this tower right now. Leave it first.")
                S.redo(t["id"], bool(b["redo"])); L.say("redo", t["name"], b["redo"])
            if "go" in b: t["go"] = bool(b["go"])
            if "pun_auto" in b: S.remember(t["id"], "punishment from fails"); t["pun_auto"] = bool(b["pun_auto"])
            for k in ("name", "short"):
                if k in b and "floor" not in b: t[k] = str(b[k])[:80]
            if "difficulty" in b:
                S.remember(t["id"], "tower difficulty"); t["difficulty"] = None if b["difficulty"] in (None, "") else min(20., max(.1, float(b["difficulty"])))
            if "floor" in b: S.set_floor(t["id"], int(b["floor"]), b)
            if "pb" in b:
                S.remember(t["id"], "PB"); t["pb"] = None if b["pb"] is None else dict(pos=max(0., float(b["pb"])), at=time.time())
            if "add_floor" in b and len(t["floors"]) < 100:
                S.remember(t["id"], "new floor"); t["floors"].append(dict(n=len(t["floors"]) + 1, diff=None, start=None))
            if "drop_floor" in b and len(t["floors"]) > 1: S.remember(t["id"], f"removed floor {len(t['floors'])}"); t["floors"].pop()
            if "net" in b:
                a, z = sorted(max(0., float(x)) for x in b["net"])
                if z - a < 1: raise ValueError("The end of the net has to be after its start.")
                r = S.route(t["id"]); new = dict(at=[a, z], g=[r.p2g(a), r.p2g(z)] if len(r.guide) and a > r.own.end else None, name=str(b.get("net_name") or "")[:60])
                S.remember(t["id"], "netted jump"); i = b.get("net_i")
                if i is None: t["nets"].append(new)
                else: t["nets"][int(i)] = new
            if "drop_net" in b: S.remember(t["id"], "removed net"); t["nets"].pop(int(b["drop_net"]))
            if "drop_skip" in b: t["skips"].pop(int(b["drop_skip"]))
            if "undo" in b: S.undo_last(t["id"])
            if t.get("game") == "tiered":
                if "tier" in b and "floor" not in b: S.remember(t["id"], "difficulty"); v = b["tier"]; t["tier"] = None if v in (None, "") else min(25.99, max(1., float(v))); t["difficulty"] = None if t["tier"] is None else tiered.to_tower(t["tier"]); t["est"] = "d"
                elif "difficulty" in b: t["tier"] = None if t["difficulty"] is None else tiered.to_tier(t["difficulty"]); t["est"] = "t"
                if "lower" in b: S.remember(t["id"], "falling lower"); t["lower"] = bool(b["lower"])
                if "end" in b: S.remember(t["id"], "where it ends"); t["end"] = None if b["end"] is None else max(3., float(b["end"]))
                if "delete" in b: calm(t["id"]); S.take_off(t["id"]); return S.save()
            if "undo" not in b: S.spread(t["id"])
        elif path == "/api/tiered/add": return dict(id=S.new_tiered(b.get("name"), b.get("fps"), b.get("by"), b.get("stages"), b.get("tier"), b.get("link")))
        elif path == "/api/link":                       # two that are the same obby
            calm(b["id"], *([b["to"]] if b.get("to") else []))
            if b.get("to"): S.connect(b["id"], b["to"])
            else: S.separate(b["id"])
        elif path == "/api/version":                    # the FPS a session was played at, or one run of it
            x = db["sessions"].get(b["ids"][0]) or db["practice"].get(b["ids"][0]); was = x and x["tower"]; on = L.sid in b["ids"] or bool(L.tw.p and L.tw.p["id"] in b["ids"]); run = b.get("run")
            if on and L.run and not L.run.get("tier") or L.prac and L.prac["id"] in b["ids"]: raise ValueError("You're still playing that. Change it when you're done.")
            to = b.get("to"); had = set(db["towers"]); there = to or was and S.is_tiered(was) and S.version_at(was, b["fps"])
            if on and not run and there and there in db["towers"] and S.home(there) != S.home(was): raise ValueError("You're still playing that. Change it when you're done.")
            if to: S.move(b["ids"], to, run)
            else: to = S.set_version(b["ids"], b["fps"], True, run)
            if to != was:
                for i in b["ids"]:
                    if not run and i in db["sessions"]: db["sessions"][i]["told"] = True
                L.tw.fps = None
                if on and not run: L.tw.now_in(to, True)
                threading.Thread(target=new_ways, args=([was, to],), daemon=True).start()
            S.save(); return dict(id=to, name=db["towers"][to]["name"], new=to not in had)
        elif path == "/api/undo":
            c = next((c for c in reversed(S.changes) if b["id"] in c["tids"]), None)
            if c and "moved" not in c["what"]: calm(*c["tids"])
            S.change_back(b["id"]); now = L.tw.tid and db["sessions"].get(L.sid)
            if now and now["tower"] != L.tw.tid: L.tw.now_in(now["tower"])
            threading.Thread(target=new_ways, args=(c["tids"],), daemon=True).start()
        elif path == "/api/tiered/beat":
            k = tiered.key(str(b["name"]))
            if b.get("on"): db["beat"][k] = time.time()
            else: db["beat"].pop(k, None)
        elif path == "/api/map/name":                   # kept by position: jump numbers can change as it learns more
            t = db["towers"][b["tower"]]; at = round(float(b["at"]), 1); n = str(b.get("name") or "").strip()[:40]
            t["jump_names"] = [x for x in t.get("jump_names", []) if abs(x["at"] - at) > .6] + ([dict(at=at, name=n)] if n else []); S.spread(t["id"])
        elif path == "/api/tiered/here":
            if b.get("id") and not (S.is_tiered(b["id"]) and S.ready(b["id"])): raise ValueError("Show it that obby first.")
            L.tw.choose(b.get("id") or None)
        elif path == "/api/tower/new":
            n = str(b.get("name") or "").strip()[:80]; o = b.get("link")
            if not o: S.new_tower(n or "New tower")
            else:                                       # the same tower in the other game: nothing to climb first
                if o not in db["towers"] or S.is_tiered(o): raise ValueError("Unknown tower.")
                if not n: raise ValueError("Give the new tower a name first.")
                if any(badges.key(t["name"]) == badges.key(n) for t in db["towers"].values()): raise ValueError(f"You already have {n}.")
                g = badges.TEA.get(badges.key(n)) or {}; i = S.new_tower(n, str(b.get("short") or "").strip()[:20], len(db["towers"][o]["floors"]), "ctt" if g.get("area") == 5 or "(CTT)" in n else "tea"); d = b.get("difficulty")
                t = db["towers"][i]; t["difficulty"] = min(20., max(.1, float(d))) if d not in (None, "") else None; t["link"] = S.home(o); S.spread(t["link"]); S.save(); return dict(id=i)
        elif path == "/api/settings":
            for k, v in b.items():
                if k == "folder": db["settings"][k] = str(v).strip().strip('"')
                elif k in ("live", "guess", "overlay", "ov_status", "react", "auto_update"): db["settings"][k] = bool(v)
                elif k == "ov_size": db["settings"][k] = v if v in ("s", "m", "l") else "m"
                elif k == "react_db": db["settings"][k] = min(0, max(-60, float(v)))
                elif k in ("ov_x", "ov_y"): db["settings"][k] = None if v is None else int(v)
                elif k == "rate": db["settings"][k] = "tower" if v == "tower" else "tier"
                elif k == "theme": db["settings"][k] = re.sub(r"\W", "", str(v))[:20]
                elif k == "title_font": db["settings"][k] = v if "/font/" + str(v) in FONTS else "ubuntu"
                elif k in ("snd_pc", "snd_mic"): db["settings"][k] = str(v)[:200]
                elif k == "keys": db["settings"][k] = v if v in ("auto", "screen", "keyboard") else "auto"
                elif k == "clip_q": db["settings"][k] = v if v in QUALITY else "medium"
                elif k == "clip_res": db["settings"][k] = 720 if int(v) < 1080 else 1080
                elif k == "clip_fps": db["settings"][k] = 60 if int(v) > 30 else 30
                elif k in ("clip_before", "clip_after"): db["settings"][k] = min(60, max(1, float(v)))
                elif k in ("vol_pc", "vol_mic"): db["settings"][k] = min(200, max(0, float(v)))
                elif k in DEFAULTS: db["settings"][k] = max(0, float(v))
            S.trim()
        else:
            raise KeyError(path)
        S.save()


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a): pass

    def send(self, code, body, ctype="application/json", extra=()):
        if not isinstance(body, bytes): body = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        if not extra: self.send_header("Cache-Control", "no-store")
        for k, v in extra: self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)

    def ok_host(self):
        return self.headers.get("Host", "").split(":")[0] in ("localhost", "127.0.0.1")

    def do_GET(self):
        if not self.ok_host(): return self.send(403, {})
        u = up.urlparse(self.path); p = up.unquote(u.path)
        try:
            if p == "/":
                with open(os.path.join(HERE, "app.html"), "rb") as f: return self.send(200, f.read(), "text/html; charset=utf-8")
            if p == "/api/state": return self.send(200, state())
            if p == "/api/overlay": return self.send(200, overlay())
            m = re.fullmatch(r"/scene/(\w+)", p)
            if m and m[1] in scenes():
                with open(scenes()[m[1]], "rb") as f: return self.send(200, f.read(), "image/jpeg", [("Cache-Control", "max-age=864000")])
            if p == "/map.js":
                with open(os.path.join(HERE, "map.js"), "rb") as f: return self.send(200, f.read(), "text/javascript; charset=utf-8")
            if p == "/api/map/geo":                         # what's been built of it in 3D so far
                t = up.parse_qs(u.query).get("tower", [""])[0]; g = S.path_of(t, ".geo.json") if t in S.db["towers"] else ""
                if t not in S.db["towers"] or not os.path.exists(g): return self.send(404, dict(error="Not built yet."))
                with open(g, encoding="utf8") as f: return self.send(200, json.load(f))
            if p == "/api/map":
                t = up.parse_qs(u.query).get("tower", [""])[0]
                return self.send(200, maps.build(S, t)) if t in S.db["towers"] else self.send(404, dict(error="Unknown tower."))
            if p == "/api/tiered": return self.send(200, tiered.LIST)
            if p == "/api/tea": return self.send(200, badges.GAME)
            if p in FONTS:
                with open(os.path.join(HERE, "scenes", FONTS[p]), "rb") as f: return self.send(200, f.read(), "font/" + FONTS[p].split(".")[1], [("Cache-Control", "max-age=864000")])
            if p == "/avatar.png":
                try:
                    with open(os.path.join(S.root, "avatar.png"), "rb") as f: return self.send(200, f.read(), "image/png")
                except OSError: return self.send(404, dict(error="No picture"))
            if p == "/icon.png":
                with open(os.path.join(HERE, "icon.png"), "rb") as f: return self.send(200, f.read(), "image/png")
            if p == "/api/files": return self.send(200, dict(files=folder_files(), ok=os.path.isdir(S.settings["folder"])))
            if p == "/api/storage":
                with S.lock: return self.send(200, dict(groups=S.storage(), limit=S.settings["limit_gb"] * 1e9))
            if p == "/api/lines":
                with S.lock: return self.send(200, {i: (S.db["runs"].get(i) or S.db["pruns"][i])["line"] for i in up.parse_qs(u.query).get("runs", [""])[0].split(",") if i in S.db["runs"] or i in S.db["pruns"]})
            if p == "/api/log":
                try:
                    with open(os.path.join(S.root, "live_log.txt"), encoding="utf8", errors="replace") as f: t = "".join(f.readlines()[-200:])
                except OSError: t = ""
                return self.send(200, dict(text=t))
            if p == "/api/job": return self.send(200, job)
            if p == "/api/mic": L.peek = time.time() + 6; return self.send(200, dict(on=bool(L.sound.p), db=L.sound.loudest()))
            if p == "/api/sound": return self.send(200, audio.devices())
            if p == "/api/live" and "peek" in u.query: L.peek = time.time() + 4
            if p == "/api/live": return self.send(200, dict(version=S.version + B.version, boot=BOOT, live=L.info(), job=job, busy=L.busy or job["busy"]))
            m = re.fullmatch(r"/name/(\w+)", p)
            if m and m[1] in S.db["towers"] and S.db["towers"][m[1]]["name_mark"]: return self.send(200, S.name_png(m[1]), "image/png")
            m = re.fullmatch(r"/route/(\w+)/([\d.]+)", p)
            if m and m[1] in S.db["towers"]:
                return self.send(200, picture(S.route(m[1]), float(m[2])), "image/jpeg", [("Cache-Control", "max-age=86400" if u.query else "no-store")])
            m = re.fullmatch(r"/poster/(\w+)", p)
            if m and m[1] in S.db["fails"]:
                try: return self.send(200, poster(m[1]), "image/jpeg", [("Cache-Control", "max-age=864000" if u.query else "no-store")])
                except (ValueError, OSError, subprocess.SubprocessError): return self.send(404, {})
            m = re.fullmatch(r"/clips/(\w+\.mp4)", p)
            if m: return self.clip(os.path.join(S.root, "clips", m[1]), "dl" in u.query)
            self.send(404, {})
        except (BrokenPipeError, ConnectionError): pass
        except Exception as e:
            self.send(500, dict(error=str(e)))

    def clip(self, path, dl):
        if not os.path.exists(path): return self.send(404, {})
        n = os.path.getsize(path); a, b, code = 0, n - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if m and (m[1] or m[2]):
            code = 206
            if m[1]: a = int(m[1]); b = min(n - 1, int(m[2])) if m[2] else n - 1
            else: a = max(0, n - int(m[2]))
            if a > b: return self.send(416, b"", extra=[("Content-Range", f"bytes */{n}")])
        self.send_response(code); self.send_header("Content-Type", "video/mp4"); self.send_header("Accept-Ranges", "bytes"); self.send_header("Content-Length", str(b - a + 1))
        if code == 206: self.send_header("Content-Range", f"bytes {a}-{b}/{n}")
        if dl: self.send_header("Content-Disposition", 'attachment; filename="fail-clip.mp4"')
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(a); left = b - a + 1
            while left:
                x = f.read(min(1 << 18, left))
                if not x: break
                self.wfile.write(x); left -= len(x)

    def do_PUT(self):  # a recording dropped onto the window
        n = int(self.headers.get("Content-Length", 0))
        if not self.ok_host() or self.headers.get("X-Obby") != "1":
            self.close_connection = True; return self.send(403, {})
        q = up.parse_qs(up.urlparse(self.path).query); name = os.path.basename(q.get("name", ["recording.mp4"])[0].replace("\\", "/"))
        d = os.path.join(S.root, "uploads"); os.makedirs(d, exist_ok=True); tmp = os.path.join(d, uuid.uuid4().hex + ".mp4")
        try:
            if job["busy"]:
                self.close_connection = True; raise ValueError("Already working on a recording. Wait for it to finish.")
            with open(tmp, "wb") as f:
                while n:
                    x = self.rfile.read(min(1 << 20, n))
                    if not x: raise ValueError("The upload stopped early.")
                    f.write(x); n -= len(x)
            if q.get("teach"): teach({k: q.get(k, [""])[0] for k in ("tower", "short", "difficulty", "floors", "run")} | dict(name=q.get("tname", [""])[0]), None, tmp, name, False)
            else: start(tmp, name, q.get("tower", [""])[0] or None, False)
            self.send(200, {})
        except ValueError as e:
            if os.path.exists(tmp): os.remove(tmp)
            self.send(400, dict(error=str(e)))

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if not self.ok_host() or self.headers.get("X-Obby") != "1": return self.send(403, {})
        try:
            self.send(200, post(self.path, json.loads(body or b"{}")) or {})
        except (ValueError, KeyError, TypeError) as e:
            self.send(400, dict(error=str(e) if isinstance(e, ValueError) else "That request didn't make sense."))


class Quiet(ThreadingHTTPServer):
    def handle_error(self, request, address):       # a closed window isn't a problem worth printing
        if not isinstance(sys.exc_info()[1], ConnectionError): super().handle_error(request, address)


def main(root=None, port=PORT, window=True, screen=None):
    global S, L, B, U
    root = root or os.path.join(os.path.dirname(HERE), "data")
    os.makedirs(root, exist_ok=True); S = Store(root)
    L = Live(S, screen); U = updater.Updates(root, L.say); L.B = B = badges.Badges(root, L.say, S.badge_won)
    if not B.d["user"] and S.settings["roblox"]: B.d["user"] = S.settings["roblox"]
    shutil.rmtree(os.path.join(root, "uploads"), ignore_errors=True)
    url = f"http://127.0.0.1:{port}/"
    try:
        srv = Quiet(("127.0.0.1", port), H)
    except OSError:
        print("Already running, opening it."); srv = None
    if srv:
        def fill():
            try:
                with S.lock:
                    if brain.fill(S.root, S.db): S.save()
            except Exception as e: L.say("couldn't look at older fails", repr(e))
        threading.Thread(target=fill, daemon=True).start()
        def older():
            """Looks for being flung in the clips from before it could tell, while you're not playing"""
            from . import moves
            time.sleep(15)
            with S.lock:
                X = [f for f in S.db["fails"].values() if f.get("flung") and not f.get("flung_in")]
                for f in X: S.was_flung(f)
                if X: S.save()
            for f in sorted((f for f in list(S.db["fails"].values()) if f["clip"] and "flung" not in f and brain.big(f)), key=lambda f: -f["when"])[:40]:
                while L.focused or L.child is not None: time.sleep(5)
                p = os.path.join(S.root, "clips", f["clip"] or "-")
                try: yes = moves.flung(p, f["clip_at"]) if os.path.exists(p) else None
                except Exception as e: L.say("couldn't look at a clip", repr(e)); return
                if yes is None: continue
                with S.lock:
                    f["flung"] = yes
                    if yes: S.was_flung(f); S.think(); L.say("flung", f["id"])
                    S.save()
        threading.Thread(target=older, daemon=True).start()
        threading.Thread(target=U.loop, args=(lambda: S.settings["auto_update"], lambda: not L.busy and not job["busy"]), daemon=True).start()
        shaft.busy = lambda: L.focused; L.begin(); threading.Thread(target=B.loop, args=(lambda: [badges.TEA[k]["name"] for k in (badges.key(t["name"]) for t in S.db["towers"].values() if t.get("game") != "tiered") if k in badges.TEA],), daemon=True).start()
        if sys.platform == "win32" or os.environ.get("OBBY_OVERLAY"): threading.Thread(target=overlay_keeper, args=(port,), daemon=True).start()
        for f, a in ((desktop.shortcuts, (root, L.say)), (desktop.handover, (root, srv, L, S))): threading.Thread(target=f, args=a, daemon=True).start()
    if window: desktop.window()
    if srv:
        print("Obby Tracker is running at", url, "\nKeep this window open. Close it to quit.", flush=True); srv.serve_forever(); desktop.hold()
