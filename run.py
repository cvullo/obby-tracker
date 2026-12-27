"""Starts Obby Tracker, installs anything new it needs, and restarts it by itself when its files are updated.
Waits until you're not in a run before restarting. Your data folder is never touched by an update."""
import glob, hashlib, os, py_compile, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__)); os.chdir(HERE)
MARK = os.path.join(HERE, ".venv", "installed"); HIDE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TAKE = "--takeover" in sys.argv                      # started by the tracker after an update, to replace the run.py from before it
if sys.stdout is None or TAKE:                       # opened with the icon: there's no text window, so it's written down instead
    os.makedirs("data", exist_ok=True); LOG = os.path.join("data", "app_log.txt")
    sys.stdout = sys.stderr = open(LOG, "w" if os.path.exists(LOG) and os.path.getsize(LOG) > 200000 else "a", encoding="utf8", buffering=1); OUT = dict(stdout=sys.stdout, stderr=sys.stdout, creationflags=HIDE)
else: OUT = {}


def files(): return sorted(glob.glob("obbytracker/*.py") + glob.glob("obbytracker/*.html") + glob.glob("obbytracker/*.npy") + glob.glob("obbytracker/*.json") + ["requirements.txt", "run.py"])
def stamp(): return [(f, os.path.getmtime(f), os.path.getsize(f)) for f in files()]


def install():
    want = hashlib.md5(open("requirements.txt", "rb").read()).hexdigest()
    if os.path.exists(MARK) and open(MARK).read() == want: return
    print("Installing what this version needs...", flush=True); py = os.path.join(os.path.dirname(sys.executable), "python.exe")
    if subprocess.call([py if os.path.exists(py) else sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", "requirements.txt"], **OUT) == 0 and os.path.isdir(".venv"):
        with open(MARK, "w") as f: f.write(want)


def good():
    try:
        for f in glob.glob("obbytracker/*.py") + ["run.py"]: py_compile.compile(f, doraise=True)
        return True
    except py_compile.PyCompileError as e:
        print("That update has a mistake in it, keeping the running version.\n", e, flush=True); return False


def start():
    from obbytracker import desktop
    return subprocess.Popen(desktop.host() + ["-c", "from obbytracker.server import main; main(window=False)"], env={**os.environ, "OBBY_RUN": desktop.CODE}, **OUT)


def main():
    from obbytracker import desktop
    live = desktop.live; claim = (lambda: desktop.claim("run")) if desktop.WIN else (lambda: True); own = claim()
    if TAKE:                                         # say it's ready, then wait until the old one has saved and stopped
        install(); go, gone = os.path.join("data", "handover.go"), 0
        with open(os.path.join("data", "handover.ready"), "w"): pass
        while not os.path.exists(go):
            gone = 0 if live() else gone + 1; time.sleep(.3)
            if gone > 25: return print("Nothing to take over from.")
    else:
        for _ in range(1200):
            if live():                               # already running, so just show it
                t = desktop.window(); return t and t.join()
            if own: break
            time.sleep(.5); own = claim()            # another one is just starting or stopping
        else: return
        install()
    now = stamp(); p = start(); quick = 0; over = []; stop = False
    for _ in range(60):
        if live() or p.poll() is not None: break
        time.sleep(.5)
    if TAKE and not live(): p.terminate(); return print("The new version didn't start, going back.")
    if not TAKE: desktop.window()
    else:
        time.sleep(3)                                # the old icon by the clock goes first
        if desktop.WIN and desktop.close_edge(): desktop.window()
    icon = desktop.tray(lambda: over.append(1))
    try:
        while not over:
            time.sleep(1); own = own or claim()
            if p.poll() is not None:
                if p.returncode in (0, 7): stop = p.returncode == 0; break               # Quit was pressed, or a newer version of this has taken over
                quick += 1
                if quick > 3: print("Obby Tracker keeps stopping."); break
                time.sleep(2); p = start(); continue
            new = stamp()
            if new == now: continue
            time.sleep(3)
            if stamp() != new: continue              # still being copied
            if not good(): now = new; continue
            if (live() or {}).get("busy"): continue  # never interrupt a run
            print("Updated. Restarting...", flush=True); p.terminate(); p.wait(); install(); now = stamp(); p = start(); quick = 0
    except KeyboardInterrupt: stop = True
    finally:
        if over:
            try: urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8765/api/quit", b"{}", {"X-Obby": "1"}), timeout=3); p.wait(8)
            except Exception: pass
        if p.poll() is None: p.terminate()
        if over or stop: desktop.close()
        if icon: icon.stop()


if __name__ == "__main__": main()
