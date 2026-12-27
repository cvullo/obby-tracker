"""Looks for a newer version on the page it's published on, and installs it when you say so. Your data folder is never touched.
What's newest is in release/latest.json there: {version, build, file, sha256, notes}, with the file next to it."""
import hashlib, io, json, os, re, shutil, threading, time, urllib.request, zipfile
from . import version

HERE = os.path.dirname(os.path.abspath(__file__)); HOME = os.path.dirname(HERE)
PAGE = os.environ.get("OBBY_UPDATES") or "https://raw.githubusercontent.com/{}/main/release/"
TOP = {"run.py", "requirements.txt", "README.txt", "Start.bat", "Obby Tracker.exe"}; EVERY = 3 * 3600; MOST = 80_000_000


def get(url, most):
    q = urllib.request.Request(url, headers={"User-Agent": "ObbyTracker/" + version.VERSION, "Cache-Control": "no-cache"})
    with urllib.request.urlopen(q, timeout=30) as r: b = r.read(most + 1)
    if len(b) > most: raise ValueError("That update is bigger than it should be.")
    return b


def allowed(n):
    """Only the program's own files, never anything outside its folder or in your data"""
    p = n.split("/"); return n in TOP or p[0] == "obbytracker" and len(p) in (2, 3) and all(re.fullmatch(r"[\w. -]+", x) and x not in (".", "..") for x in p[1:]) and (len(p) == 2 or p[1] == "scenes")


class Updates:
    def __init__(self, root, say): self.root, self.say = root, say; self.new = None; self.at = 0; self.error = ""; self.busy = False; self.lock = threading.Lock()

    @property
    def on(self): return bool(version.REPO)

    def info(self): return dict(version=version.VERSION, on=self.on, new=self.new and dict(version=self.new["version"], notes=self.new["notes"]), checked=self.at, error=self.error, busy=self.busy)

    def check(self):
        """-> True if there's a newer version"""
        if not self.on: return False
        try:
            page = PAGE.format(version.REPO); j = json.loads(get(page + "latest.json", 2_000_000)); n = int(j["build"]); self.error = ""
            if not re.fullmatch(r"Obby-Tracker-b\d+\.zip", j["file"]) or not re.fullmatch(r"[0-9a-f]{64}", j["sha256"]): raise ValueError("latest.json isn't right")
            self.new = dict(version=str(j["version"]).lstrip("v")[:20], notes=str(j.get("notes") or "")[:4000], build=n, url=page + j["file"], sha=j["sha256"]) if n > version.BUILD else None
        except Exception as e: self.error = "Couldn't look for updates. Check your internet."; self.say("update check failed", repr(e)[:200])
        self.at = time.time(); return bool(self.new)

    def install(self, quiet=lambda: True):
        """Downloads the new version, checks it, keeps the old files, and puts the new ones in place. The program then restarts by itself"""
        with self.lock:
            n = self.new
            if not n: raise ValueError("You already have the newest version.")
            self.busy = True
            try:
                b = get(n["url"], MOST)
                if hashlib.sha256(b).hexdigest() != n["sha"]: raise ValueError("The download got damaged. Try again.")
                with zipfile.ZipFile(io.BytesIO(b)) as z:
                    F = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir() and i.file_size < MOST}
                F = {k.split("/", 1)[1] if k.startswith("Obby Tracker/") else k: v for k, v in F.items()}; bad = [k for k in F if not allowed(k)]
                if bad or "run.py" not in F or "obbytracker/server.py" not in F or f"BUILD = {n['build']}" not in F.get("obbytracker/version.py", b"").decode("utf8", "replace"): raise ValueError("That update isn't put together right, so nothing was changed.")
                for k, v in F.items():
                    if k.endswith(".py"): compile(v, k, "exec")
                for _ in range(3600):                    # never in the middle of a run
                    if quiet(): break
                    time.sleep(1)
                F = {k: v for k, v in F.items() if not self.same(k, v)}; old = os.path.join(self.root, "old_version"); shutil.rmtree(old, ignore_errors=True)
                for k in F:
                    p = os.path.join(HOME, *k.split("/"))
                    if os.path.exists(p): q = os.path.join(old, *k.split("/")); os.makedirs(os.path.dirname(q), exist_ok=True); shutil.copy2(p, q)
                done = []
                try:
                    for k in sorted(F, key=lambda k: (k.startswith("obbytracker/") and k.endswith(".py"), k == "obbytracker/server.py")):
                        p = os.path.join(HOME, *k.split("/")); os.makedirs(os.path.dirname(p), exist_ok=True)
                        with open(p + ".new", "wb") as f: f.write(F[k])
                        try: os.replace(p + ".new", p); done.append(k)
                        except PermissionError:
                            if not k.endswith(".exe"): os.remove(p + ".new"); raise
                            try:                         # it's running right now. Windows still lets it be moved out of the way
                                if os.path.exists(p + ".old"): os.remove(p + ".old")
                                os.replace(p, p + ".old"); os.replace(p + ".new", p); done.append(k)
                            except OSError: os.path.exists(p + ".new") and os.remove(p + ".new")      # then the old one stays, it works too
                except Exception:
                    for k in done:                       # all or nothing
                        q = os.path.join(old, *k.split("/")); p = os.path.join(HOME, *k.split("/")); shutil.copy2(q, p) if os.path.exists(q) else os.remove(p)
                    raise
                self.say("updated to", n["version"], len(done), "files"); self.new = None; return n["version"]
            finally: self.busy = False

    def same(self, k, v):
        try:
            with open(os.path.join(HOME, *k.split("/")), "rb") as f: return f.read() == v
        except OSError: return False

    def loop(self, auto, quiet):
        time.sleep(20)
        while self.on:
            if self.check() and auto():
                try: self.install(quiet)
                except Exception as e: self.error = str(e); self.say("update failed", repr(e)[:200])
            time.sleep(EVERY)
