"""The program's own window: a normal Windows window with the pages drawn inside it. It runs by itself, so the tracker can restart
without it closing. While it's minimised nothing in it is drawn. It never touches Roblox."""
import ctypes, json, logging, os, sys, threading, time
from . import desktop

DIR = os.path.join(os.environ.get("LOCALAPPDATA") or desktop.HOME, "ObbyTracker"); GEO = os.path.join(DIR, "window.json")
ID = "ObbyTracker.App"; SIZE, MIN = (1280, 860), (900, 600); BG = "#0e1220"
SPLASH = f"""<!doctype html><meta charset="utf-8"><style>html,body{{margin:0;height:100%;background:{BG};color:#eef1fb;font:15px "Segoe UI",sans-serif}}body{{display:grid;place-content:center;text-align:center;opacity:0;animation:a .3s .5s forwards}}
b{{font-size:20px;font-weight:600}}p{{margin:6px 0 0;color:#a3abc9}}@keyframes a{{to{{opacity:1}}}}</style><b id="t">Starting</b><p id="p">Obby Tracker will be here in a moment</p>
<script>setTimeout(()=>{{t.textContent="Not running";p.textContent="Open Obby Tracker again from its icon"}},90000)</script>"""


def clamp(g, areas, k=1.0):
    """Keeps the window on a screen that's there. g = (x, y, w, h) or None, areas = usable part of every screen (x, y, w, h), the main one first. k = size of a pixel (1.25 at 125%)"""
    over = lambda a: max(0, min(g[0] + g[2], a[0] + a[2]) - max(g[0], a[0])) * max(0, min(g[1] + g[3], a[1] + a[3]) - max(g[1], a[1]))
    a = max(areas, key=over) if g else areas[0]; mid = not g or not over(a); e = 0 if mid else int(10 * k)       # Windows' own invisible border may stick out a little
    w, h = (g[2], g[3]) if g else (round(SIZE[0] * k), round(SIZE[1] * k)); w, h = (max(round(m * k), min(v, s)) for v, m, s in ((w, MIN[0], a[2] + 2 * e), (h, MIN[1], a[3] + e)))
    if mid: return a[0] + max(0, a[2] - w) // 2, a[1] + max(0, a[3] - h) // 2, w, h
    return max(a[0] - e, min(g[0], a[0] + a[2] + e - w)), max(a[1], min(g[1], a[1] + a[3] + e - h)), w, h


def read():
    """-> (x, y, w, h) or None, maximised"""
    try:
        with open(GEO) as f: j = json.load(f)
        g = tuple(int(j[k]) for k in "xywh"); return (g if g[2] > 0 and g[3] > 0 else None), bool(j["max"])
    except (OSError, ValueError, KeyError, TypeError): return None, False


def write(g, big):
    try:
        with open(GEO + ".new", "w") as f: json.dump(dict(zip("xywh", g), max=big), f)
        os.replace(GEO + ".new", GEO)
    except OSError: pass


class Win:
    """The few things that are asked of Windows directly"""
    def __init__(s):
        from ctypes import wintypes as w
        s.w = w; s.u = u = ctypes.WinDLL("user32"); P = ctypes.POINTER
        class PLACE(ctypes.Structure): _fields_ = [("length", w.UINT), ("flags", w.UINT), ("show", w.UINT), ("min", w.POINT), ("max", w.POINT), ("rc", w.RECT)]
        class MON(ctypes.Structure): _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]
        s.PLACE, s.MON = PLACE, MON; s.EACH = ctypes.WINFUNCTYPE(w.BOOL, w.HANDLE, w.HDC, P(w.RECT), w.LPARAM)
        for f, r, a in (("GetWindowPlacement", w.BOOL, (w.HWND, P(PLACE))), ("SetWindowPlacement", w.BOOL, (w.HWND, P(PLACE))), ("GetMonitorInfoW", w.BOOL, (w.HANDLE, P(MON))), ("MonitorFromRect", w.HANDLE, (P(w.RECT), w.DWORD)),
                        ("EnumDisplayMonitors", w.BOOL, (w.HDC, ctypes.c_void_p, s.EACH, w.LPARAM)), ("IsIconic", w.BOOL, (w.HWND,)), ("ShowWindow", w.BOOL, (w.HWND, ctypes.c_int)), ("SetForegroundWindow", w.BOOL, (w.HWND,)),
                        ("GetForegroundWindow", w.HWND, ()), ("SetWindowPos", w.BOOL, (w.HWND, w.HWND) + (ctypes.c_int,) * 4 + (w.UINT,)), ("SendMessageW", w.LPARAM, (w.HWND, w.UINT, w.WPARAM, w.LPARAM)),
                        ("SendMessageTimeoutW", w.LPARAM, (w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, ctypes.c_void_p)), ("LoadImageW", w.HANDLE, (w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT))):
            getattr(u, f).restype = r; getattr(u, f).argtypes = a

    def setup(s):
        """Sharp on big screens, its own place in the taskbar, no crash boxes"""
        for f in (lambda: ctypes.windll.shcore.SetProcessDpiAwareness(1), lambda: ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(ID)), lambda: ctypes.windll.kernel32.SetErrorMode(3)):
            try: f()
            except Exception: pass

    def scale(s):
        try: return s.u.GetDpiForSystem() / 96 or 1.0
        except AttributeError: return 1.0

    def mon(s, m):
        i = s.MON(); i.size = ctypes.sizeof(i); s.u.GetMonitorInfoW(m, ctypes.byref(i)); return i

    def areas(s):
        out = []
        def each(m, *_): i = s.mon(m); r = i.work; out.append((not i.flags & 1, (r.left, r.top, r.right - r.left, r.bottom - r.top))); return True
        s.u.EnumDisplayMonitors(None, None, s.EACH(each), 0); return [a for _, a in sorted(out)] or [(0, 0, 1920, 1040)]

    def place(s, h):
        """-> ((x, y, w, h) it has when it isn't maximised, maximised), also while it's minimised"""
        p = s.PLACE(); p.length = ctypes.sizeof(p); s.u.GetWindowPlacement(h, ctypes.byref(p)); r = p.rc
        i = s.mon(s.u.MonitorFromRect(ctypes.byref(r), 2)); dx, dy = i.work.left - i.all.left, i.work.top - i.all.top      # it leaves a taskbar at the left or top out
        return (r.left + dx, r.top + dy, r.right - r.left, r.bottom - r.top), p.show == 3 or p.show == 2 and bool(p.flags & 2)

    def front(s, h, hard=False):
        if s.u.IsIconic(h): s.u.ShowWindow(h, 9)
        s.u.SetForegroundWindow(h)
        if hard and s.u.GetForegroundWindow() != h:
            for a in (-1, -2): s.u.SetWindowPos(h, a, 0, 0, 0, 0, 0x43)

    def icon(s, h):
        for big, i in ((1, 11), (0, 49)):
            x = s.u.LoadImageW(None, desktop.ICON, 1, s.u.GetSystemMetrics(i), s.u.GetSystemMetrics(i + 1), 0x10)
            if x: s.u.SendMessageW(h, 0x80, big, x)

    def props(s, store):
        """What a pin in the taskbar opens"""
        class KEY(ctypes.Structure): _fields_ = [("id", ctypes.c_byte * 16), ("n", ctypes.c_uint)]
        class VAL(ctypes.Structure): _fields_ = [("t", ctypes.c_ushort), ("_", ctypes.c_ushort * 3), ("s", ctypes.c_wchar_p), ("__", ctypes.c_void_p)]
        import uuid; g = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3").bytes_le)
        run = f'"{desktop.EXE}"' if os.path.exists(desktop.EXE) else f'"{desktop.pythonw()}" "{os.path.join(desktop.HOME, "run.py")}"'
        vt = ctypes.cast(ctypes.cast(store, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p)); M = ctypes.WINFUNCTYPE
        put = M(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(vt[6]); out = []
        for n, v in ((2, run), (3, desktop.ICON + ",0"), (4, "Obby Tracker"), (5, ID)):
            a, b = KEY(g, n), VAL(31, s=v); out.append(put(store, ctypes.byref(a), ctypes.byref(b)))
        M(ctypes.c_long, ctypes.c_void_p)(vt[7])(store); return out

    def pin(s, h):
        import uuid; g = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99").bytes_le); p = ctypes.c_void_p()
        f = ctypes.WinDLL("shell32").SHGetPropertyStoreForWindow; f.argtypes = [s.w.HWND, ctypes.c_void_p, ctypes.c_void_p]; f.restype = ctypes.c_long
        if f(h, ctypes.byref(g), ctypes.byref(p)) == 0 and p.value: s.props(p.value)


def run(k, evs, st):
    import webview
    class Log(logging.Handler):
        def emit(self, r):
            t = self.format(r); bad = "WebView2 initialization failed" in t
            threading.Thread(target=fail if bad else desktop.tell, args=(st, t) if bad else (t,), daemon=True).start()
    logging.getLogger("pywebview").addHandler(Log(logging.WARNING))
    W = Win(); W.setup(); os.makedirs(DIR, exist_ok=True); z = W.scale(); g, big = read(); x, y, w, h = clamp(g, W.areas(), z); need = threading.Event()
    webview.settings["ALLOW_DOWNLOADS"] = True; webview.settings["ALLOW_FILE_URLS"] = False
    px = lambda v: (v + (.01 if v >= 0 else -.01)) / z                          # pywebview multiplies by the scale and cuts off the rest
    win = webview.create_window("Obby Tracker", html=SPLASH, x=px(x), y=px(y), width=px(w), height=px(h), min_size=MIN, maximized=big, background_color=BG, text_select=True)

    def safe(f):
        """A mistake in here must never close the window"""
        def go(*a):
            try: return f(*a)
            except Exception as e: threading.Thread(target=desktop.tell, args=("problem", f.__name__, repr(e)), daemon=True).start()
        return go

    def hook():                                      # the window is made but not shown yet
        n = win.native; H = st["hwnd"] = n.Handle.ToInt64(); v = n.browser.webview; low = [False]

        def ready(s, a):
            if not a.IsSuccess: return               # written down by pywebview, see Log
            o = s.CoreWebView2.Settings
            for x in ("IsZoomControlEnabled", "IsPinchZoomEnabled", "IsBuiltInErrorPageEnabled", "IsGeneralAutofillEnabled", "IsPasswordAutosaveEnabled"):
                try: setattr(o, x, False)
                except Exception: pass
            s.CoreWebView2.ContainsFullScreenElementChanged += safe(full)

        def shown(s, a):                             # something was loaded, or couldn't be
            if not st["ok"]: st["ok"] = True; need.set()
            elif st["page"] and not a.IsSuccess and str(a.WebErrorStatus) not in ("OperationCanceled", "ConnectionAborted"): st["page"] = False; need.set()

        def size(s, a):
            m = bool(W.u.IsIconic(H))
            if m != low[0]:
                low[0] = m; v.Visible = not m        # nothing is drawn while it's minimised
                if not m: v.Focus()

        def full(s, a):                              # a clip played over the whole screen
            on = s.ContainsFullScreenElement
            if on == n.is_fullscreen: return
            if on: p = st["place"] = W.PLACE(); p.length = ctypes.sizeof(p); W.u.GetWindowPlacement(H, ctypes.byref(p)); st["geo"] = W.place(H); n.toggle_fullscreen()
            else: n.toggle_fullscreen(); W.u.SetWindowPlacement(H, ctypes.byref(st["place"])); st["geo"] = None
        v.CoreWebView2InitializationCompleted += safe(ready); v.NavigationCompleted += safe(shown); n.Resize += safe(size)
        n.is_dark_theme = lambda: True; n.update_title_bar_theme()

    def seen():
        W.icon(st["hwnd"]); W.front(st["hwnd"])
        try: W.pin(st["hwnd"])
        except Exception as e: desktop.tell("pinning", repr(e))

    def leaving(): write(*(st["geo"] or W.place(st["hwnd"])))

    def keep():
        """Shows the pages as soon as the tracker answers. If they ever can't be loaded it's back to "Starting" until they can"""
        i = 0
        while True:
            need.wait(); need.clear()
            if i: win.load_html(SPLASH); time.sleep(1)
            while not desktop.live(): time.sleep(.5)
            i += 1; st["page"] = True; win.load_url(f"{desktop.URL}?{i}")

    def listen():
        """Open was pressed again, or the program is quitting"""
        hs = (ctypes.c_void_p * 2)(evs["show"], evs["close"])
        while True:
            r = k.WaitForMultipleObjects(2, hs, False, 0xffffffff); H = st["hwnd"]
            if r == 0:
                if H: W.front(H, True)
                if not H or W.u.SendMessageTimeoutW(H, 0, 0, 0, 2, 2500, ctypes.byref(ctypes.c_size_t())): k.SetEvent(evs["ok"])
            elif r == 1:
                k.SetEvent(evs["ok"]); threading.Timer(5, os._exit, (0,)).start()
                if H: threading.Thread(target=win.destroy, daemon=True).start()
                else: os._exit(0)
            else: return desktop.tell("can't be told anything", r)
    win.events.initialized += lambda renderer: renderer == "edgechromium"       # the other one is Internet Explorer
    win.events.before_show += safe(hook); win.events.shown += safe(seen); win.events.closing += safe(leaving)
    for f in (keep, listen): threading.Thread(target=safe(f), daemon=True).start()
    webview.start(private_mode=False, storage_path=DIR, icon=desktop.ICON, gui="edgechromium")
    if not st["hwnd"]: raise RuntimeError("the part of Windows that shows it (WebView2) is missing")


def fail(st, why):
    """It can't be shown here, so the old way it is. Written down so it can be fixed."""
    with st["lock"]:
        for _ in range(120):
            if desktop.live(): break
            time.sleep(.5)
        desktop.tell("could not be shown, using Edge:", why); desktop.edge(); os._exit(0)


def main():
    k = desktop.kernel(); evs = {}; st = dict(hwnd=None, ok=False, page=False, place=None, geo=None, lock=threading.Lock())
    evs["show"] = k.CreateEventW(None, False, False, desktop.NAME + "show")
    if k.err() == 183: desktop.signal("show", 4000); return                     # it's open already
    for n in ("close", "ok"): evs[n] = k.CreateEventW(None, False, False, desktop.NAME + n)
    late = threading.Timer(60, lambda: st["ok"] or fail(st, "nothing was shown for a minute")); late.daemon = True; late.start()
    try: run(k, evs, st)
    except BaseException as e: fail(st, repr(e))
    os._exit(0)                                      # nothing left to tidy up, and it's gone at once


if __name__ == "__main__": main()
