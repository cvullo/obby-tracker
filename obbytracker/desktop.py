"""The parts that make it a normal Windows app: shortcuts with its own icon, its window, the small icon by the clock, and swapping itself for a new version."""
import hashlib, json, os, subprocess, sys, threading, time, urllib.request, webbrowser

HERE = os.path.dirname(os.path.abspath(__file__)); HOME = os.path.dirname(HERE)
WIN = sys.platform == "win32"; HIDE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
QUIET = dict(cwd=HOME, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=HIDE)
URL = "http://127.0.0.1:8765/"; EXE = os.path.join(HOME, "Obby Tracker.exe"); ICON = os.path.join(HERE, "icon.ico")
NAME = "Local\\ObbyTracker."                         # what the program's own processes find each other by
VERSION = "2"
net = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def code():
    """Changes when the part that stays running through an update (run.py and this file) is a different version"""
    h = hashlib.md5()
    for p in (os.path.join(HOME, "run.py"), os.path.join(HERE, "desktop.py")):
        with open(p, "rb") as f: h.update(f.read())
    return h.hexdigest()


CODE = code()


def pythonw():
    p = os.path.join(os.path.dirname(sys.executable), "pythonw.exe"); return p if os.path.exists(p) else sys.executable


HOST = None


def host():
    """What runs Python: Obby Tracker.exe where that works, so Task Manager shows this program's name and icon, otherwise Python itself"""
    global HOST
    if HOST is None:
        HOST = [pythonw()]
        try:
            with open(EXE, "rb") as f: can = WIN and b"OBBYHOST1" in f.read()
            if can and subprocess.run([EXE, "--py", "--check"], timeout=15, **QUIET).returncode == 0: HOST = [EXE, "--py"]
        except (OSError, subprocess.SubprocessError): pass
    return HOST if WIN else [sys.executable]


def live():
    try:
        with net.open(URL + "api/live", timeout=3) as q: return json.load(q)
    except Exception: return None


def tell(*a):
    """Into the live log, by way of the tracker"""
    try: net.open(urllib.request.Request(URL + "api/window", json.dumps(dict(say=[str(x)[-1500:] for x in a])).encode(), {"X-Obby": "1"}), timeout=3).close()
    except Exception: print("window", *a, flush=True)


def exe_works():
    """Windows can refuse a program it doesn't know (or ask about one that was downloaded), and then the shortcuts are better off without it"""
    try: return os.path.exists(EXE) and not os.path.exists(EXE + ":Zone.Identifier") and subprocess.run([EXE, "--check"], timeout=20, **QUIET).returncode == 0
    except (OSError, subprocess.SubprocessError): return False


def shortcuts(root, say=print):
    """Puts Obby Tracker on the desktop, in the Start menu and in its own folder. Done once, so one you delete stays deleted."""
    done = os.path.join(root, "shortcut.txt")
    if not WIN or os.path.exists(done) and open(done).read() == VERSION: return
    q = lambda s: "'" + s.replace("'", "''") + "'"
    to, args = (EXE, "") if exe_works() else (pythonw(), '"' + os.path.join(HOME, "run.py") + '"')
    ps = "$ErrorActionPreference='Stop';$w=New-Object -ComObject WScript.Shell;" + \
         f"foreach($d in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'),{q(HOME)})){{$s=$w.CreateShortcut((Join-Path $d 'Obby Tracker.lnk'));" + \
         f"$s.TargetPath={q(to)};$s.Arguments={q(args)};$s.WorkingDirectory={q(HOME)};$s.IconLocation={q(ICON)};$s.Description='Tracks your fails and completions';$s.Save()}}"
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True, creationflags=HIDE)
    if r.returncode: return say("shortcuts not made", r.stderr[-300:])
    with open(done, "w") as f: f.write(VERSION)
    say("shortcuts made", to)


# -- the window. It runs by itself (window.py) and is told things through named Windows events, so it needs no port of its own
def kernel():
    import ctypes; from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True); H, D, B, N = w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR
    for f, r, a in (("CreateEventW", H, (ctypes.c_void_p, B, B, N)), ("OpenEventW", H, (D, B, N)), ("CreateMutexW", H, (ctypes.c_void_p, B, N)), ("SetEvent", B, (H,)), ("ResetEvent", B, (H,)), ("CloseHandle", B, (H,)),
                    ("WaitForSingleObject", D, (H, D)), ("WaitForMultipleObjects", D, (D, ctypes.c_void_p, B, D)), ("OpenProcess", H, (D, B, D)), ("QueryFullProcessImageNameW", B, (H, D, w.LPWSTR, ctypes.POINTER(D)))):
        getattr(k, f).restype = r; getattr(k, f).argtypes = a
    k.err = ctypes.get_last_error; return k


def claim(name):
    """-> a handle if nobody else has that name. It's kept until this process ends"""
    k = kernel(); h = k.CreateMutexW(None, False, NAME + name); taken = k.err() == 183
    if h and taken: k.CloseHandle(h)
    return None if taken else h or True


def signal(what, wait=0):
    """Tells the open window something. -> "none" if there isn't one, "ok" if it answered, "stuck" if it didn't in that time"""
    k = kernel(); have = lambda n: k.OpenEventW(0x100002, False, NAME + n); h, a = have(what), have("ok")
    if not h: return "none"
    if a: k.ResetEvent(a)
    k.SetEvent(h); ok = bool(a) and k.WaitForSingleObject(a, wait) == 0
    for x in (h, a): x and k.CloseHandle(x)
    if ok: return "ok"
    h = have(what)                                   # it may just have been closing
    if h: k.CloseHandle(h)
    return "stuck" if h else "none"


def edge():
    """Only if the program's own window can't be shown on this PC"""
    for v in ("ProgramFiles(x86)", "ProgramFiles"):
        p = os.path.join(os.environ.get(v, ""), "Microsoft", "Edge", "Application", "msedge.exe")
        if os.path.exists(p): return subprocess.Popen([p, f"--app={URL}", "--window-size=1280,860"])
    webbrowser.open(URL)


def watch(p):
    """If the window's process falls over while opening, there's still the old way"""
    try: r = p.wait(60)
    except subprocess.TimeoutExpired: return
    if r: tell("stopped while opening", hex(r & 0xffffffff), "using Edge"); edge()


def window():
    """Opens the window, or brings the open one to the front. -> the thread that makes sure it opened"""
    try:
        if not WIN: return edge() and None
        import ctypes; ctypes.windll.user32.AllowSetForegroundWindow(-1)          # so that it may come to the front
        r = signal("show", 4000)
        if r == "ok": return
        if r == "stuck": tell("doesn't answer, using Edge"); return edge() and None
        p = subprocess.Popen(host() + ["-c", "from obbytracker.window import main; main()"], **{**QUIET, "creationflags": HIDE | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)})
        t = threading.Thread(target=watch, args=(p,), daemon=True); t.start(); return t
    except Exception as e: tell("could not be opened, using Edge:", repr(e)); edge()


def close():
    """The program is quitting, so its window goes too"""
    try: return WIN and signal("close", 3000)
    except Exception as e: print("window not closed:", e, flush=True)


def close_edge():
    """Closes the window that older versions opened in Edge. -> how many there were"""
    import ctypes; from ctypes import wintypes as w
    u = ctypes.WinDLL("user32"); k = kernel(); found = []; F = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    u.GetClassNameW.argtypes = u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]; u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    u.EnumWindows.argtypes = [F, w.LPARAM]; u.IsWindowVisible.argtypes = [w.HWND]; u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    def each(h, _):
        c, t, p, pid, n = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(600), w.DWORD(), w.DWORD(600)
        u.GetClassNameW(h, c, 64); u.GetWindowTextW(h, t, 64)
        if c.value == "Chrome_WidgetWin_1" and t.value == "Obby Tracker" and u.IsWindowVisible(h):
            u.GetWindowThreadProcessId(h, ctypes.byref(pid)); q = k.OpenProcess(0x1000, False, pid.value)
            if q:
                if k.QueryFullProcessImageNameW(q, 0, p, ctypes.byref(n)) and p.value.lower().endswith("\\msedge.exe"): found.append(h)
                k.CloseHandle(q)
        return True
    u.EnumWindows(F(each), 0)
    for h in found: u.PostMessageW(h, 0x10, 0, 0)
    return len(found)


def tray(quit):
    """The icon by the clock. -> the icon, or None if it can't be shown here"""
    try:
        import pystray
        from PIL import Image
        i = pystray.Icon("ObbyTracker", Image.open(os.path.join(HERE, "icon.png")), "Obby Tracker", pystray.Menu(
            pystray.MenuItem("Open", lambda *a: window(), default=True), pystray.MenuItem("Quit", lambda *a: quit())))
        i.run_detached(); return i
    except Exception as e: print("no icon by the clock:", e, flush=True)


# -- after an update, run.py itself is still the old version. The tracker (new version) notices, starts the new run.py, and steps aside
#    once that's ready. It waits in the background until the new tracker answers. If that doesn't happen it has the old run.py start it again.
handing = False


def kill(p):
    if not p: return
    if WIN: subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], **QUIET)
    if p.poll() is None: p.kill()


def handover(root, srv, L, S, settle=20):
    global handing
    mark, ready, go = (os.path.join(root, "handover" + x) for x in (".txt", ".ready", ".go")); p = None; was = os.environ.get("OBBY_RUN")
    time.sleep(settle); want = code()
    if not WIN or was == want or os.path.exists(mark) and open(mark).read() == want: return

    def tidy():
        for x in (ready, go):
            try: os.remove(x)
            except OSError: pass

    def calm(n):
        """Waits for n quiet seconds: not in a run, not in the game, nothing being worked on"""
        k = 0
        while k < n:
            if p and p.poll() is not None: raise RuntimeError(f"the new version stopped ({p.returncode})")
            j = live(); k = k + 1 if j and not j["busy"] and not j["live"]["focused"] and not j["live"]["learning"] and not L.route_busy else 0; time.sleep(1)
        return j["boot"]
    try:
        calm(5)
        with open(mark, "w") as f: f.write(want)     # one try for each version
        tidy()
        if os.path.exists(go): raise RuntimeError("can't write here")
        L.say("handing over to the new version"); p = subprocess.Popen(host() + [os.path.join(HOME, "run.py"), "--takeover"], **QUIET); end = time.time() + 180
        while not os.path.exists(ready):
            if p.poll() is not None or time.time() > end: raise RuntimeError("the new version didn't start")
            time.sleep(.3)
        boot = calm(2); handing = True
        for m in ("do_GET", "do_POST", "do_PUT"): setattr(srv.RequestHandlerClass, m, lambda s: setattr(s, "close_connection", True))
        srv.shutdown(); srv.server_close(); L.stop = True; time.sleep(1.5)
        S.lock.acquire(timeout=20); S.save()         # kept locked: from here on the data belongs to the new one
        with open(go, "w"): pass
        end = time.time() + 90
        while time.time() < end and p.poll() is None:
            j = live()
            if j and j["boot"] != boot: tidy(); L.say("handed over"); os._exit(7 if was else 0)          # the first version of this only knows 0
            time.sleep(.5)
        raise RuntimeError("the new version didn't answer")
    except Exception as e:
        L.say("handover failed", repr(e)); kill(p); tidy()
        if handing: os._exit(3)


def hold():
    """The tracker's main thread ends up here when its server stops"""
    if handing: threading.Event().wait()
