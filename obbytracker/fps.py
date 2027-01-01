"""How many FPS the game runs at. It decides which version of a tiered you're doing, and 144 or more plays differently from less.

Two ways, both only by looking:
- Some towers show "FPS: 237 / CAP: 240" in the top left corner. Reading that costs nothing worth mentioning.
- Anywhere else a second, tiny look at the window (64x36) runs for less than half a second at a very high speed, and the pictures that
  really changed are counted. Only while you're moving, every 20 seconds until it's sure and every few minutes after that.
A screen can't show more pictures than its own speed, so on a 60 Hz screen nothing above 60 can be told apart: that stays unknown."""
import os, re, subprocess, sys, tempfile, threading, time
import cv2, numpy as np
from .store import ffmpeg, FLAGS

WIN = sys.platform == "win32"; LOW = FLAGS | (0x4000 if WIN else 0)
TOP = 360                # looks this often a second. More than 240, so that one picture coming a little early isn't left out
SIZE = 64, 36
LONG = .5                # seconds of looking, of which the first bit doesn't count
SKIP = .08
CAPS = (30, 60, 75, 90, 100, 120)       # what games and people set it to. From 144 on it's all the same
EVERY, CALM = 20, 180    # seconds between looks while it isn't sure yet, and after
AVERAGE = 3.0            # processor time it may take for every second you play, in ms. It looks less often if that's not enough
WORST = 700              # one look that costs more processor time than this (ms) three times, and it's off for good


# -- the number on the screen
_font = {}


def _glyphs():
    """The letters as they look on the screen, three times as big"""
    if not _font:
        from PIL import Image, ImageDraw, ImageFont
        f = ImageFont.truetype(os.path.join(os.path.dirname(os.path.abspath(__file__)), "name-tower.ttf"), 144); k = 3 / 8
        def draw(s):
            im = Image.new("L", (int(f.getlength(s)) + 16, 150)); ImageDraw.Draw(im).text((8, 0), s, font=f, fill=255, stroke_width=2, stroke_fill=255); a = np.array(im)
            return cv2.resize(a, (round(a.shape[1] * k * .95), round(a.shape[0] * k)), interpolation=cv2.INTER_AREA)
        for s in ["FPS:", "CAP:"] + list("0123456789"): a = draw(s); _font[s] = a[12:54]
        _font["small"] = cv2.resize(_font["FPS:"], None, fx=1 / 3, fy=1 / 3, interpolation=cv2.INTER_AREA)
        _font["step"] = f.getlength("0") * k * .95; _font["gap"] = {s: f.getlength(s + " ") * k * .95 for s in ("FPS:", "CAP:")}
    return _font


def _number(g, word, x, y):
    F = _glyphs(); x += F["gap"][word]; n = ""
    for _ in range(4):
        w = F["0"].shape[1]; a, b = int(round(x)) - 3, max(0, y - 2); p = g[b:y + 44, max(0, a):a + w + 6]
        if p.shape[0] < 42 or p.shape[1] < w: break
        s = sorted(((float(cv2.matchTemplate(p, F[d], cv2.TM_CCOEFF_NORMED).max()), d) for d in "0123456789" if F[d].shape[1] <= p.shape[1]), reverse=True)
        if s[0][0] < .72 or float(p.max()) < 120: break
        if s[0][0] - s[1][0] < .03: return None          # could be either
        n += s[0][1]; x += F["step"]
    return int(n) if n and n[0] != "0" else None


def read(frame, scale=1.0):
    """-> (fps, cap) as the game writes them in the top left corner, or None. scale: how big the game's text is, see vision.Layout"""
    from .vision import patch
    s1 = patch(frame, scale, 150, 0, 300, 64).min(axis=2); F = _glyphs(); m = cv2.matchTemplate(s1, F["small"], cv2.TM_CCOEFF_NORMED); _, v, _, (x, y) = cv2.minMaxLoc(m)
    if v < .6: return None                               # nearly always: there's no such text here
    x, y = max(0, x - 6), max(0, y - 3); g = cv2.resize(s1[y:y + 46, x:x + 110], None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC); at = []; n = []
    for s in ("FPS:", "CAP:"):
        o = 0 if s == "FPS:" else 45; p = g[o:o + 72, :150]
        if p.shape[0] < 42 or p.shape[1] < F[s].shape[1]: return None
        _, v, _, q = cv2.minMaxLoc(cv2.matchTemplate(p, F[s], cv2.TM_CCOEFF_NORMED)); q = q[0], q[1] + o
        if v < .75: return None
        at.append(q); n.append(_number(g, s, *q))
    if not 45 < at[1][1] - at[0][1] < 70 or abs(at[0][0] - at[1][0]) > 30 or not n[0]: return None       # one right under the other
    if n[1] and n[0] > n[1] * 1.1 + 3: return None
    return n[0], n[1]


# -- counting pictures
def command(finder, win):
    """A tiny, very fast look. What comes out is a line of text for every picture: when it was there, and a checksum"""
    pre, src, gpu = finder.source(win, *SIZE, TOP)
    return [ffmpeg(), "-v", "error", "-nostdin", "-threads", "1", "-filter_threads", "1"] + pre[:-1] + ["-filter_complex", src + (",hwdownload,format=bgra" if gpu else ",format=bgra") + "[v]", "-map", "[v]", "-t", str(LONG), "-fps_mode", "passthrough", "-enc_time_base", "1:1000000", "-c:v", "rawvideo", "-f", "framecrc", "-"]


def count(text):
    """-> (pictures a second, how many it saw) from that text. None when too little changed to tell"""
    tb, T = 1e-6, []; was = None
    for l in text.splitlines():
        m = re.match(r"#tb 0: (\d+)/(\d+)", l)
        if m: tb = int(m[1]) / int(m[2]); continue
        x = [y.strip() for y in l.split(",")]
        if l.startswith("#") or len(x) < 6: continue
        t = int(x[2]) * tb
        if x[5] != was and t >= SKIP: T.append(t)        # the same picture again is only filling up the time
        was = x[5]
    return rate(T)


def rate(T):
    d = np.diff(T)
    if len(d) < 8: return None, len(T)
    d = d[d < 4 * np.median(d)]                          # one hitch doesn't make it a slow game
    return float(len(d) / d.sum()), len(T)


def version(fps, hz=None):
    """-> (60, 120, 144 ... or None if that can't be told, in words)"""
    if fps is None: return None, "unknown"
    if fps >= 138: return 144, "144+"
    if hz and fps >= hz * .94: return None, f"at least {round(hz)}"      # as fast as the screen goes, so it could be anything above
    c = min(CAPS, key=lambda c: abs(c / fps - 1)); return (c, str(c)) if abs(c / fps - 1) <= .055 else (None, f"about {round(fps)}")


def spent(p):
    """Processor time a finished program took, in ms"""
    if WIN:
        import ctypes; from ctypes import wintypes as w
        a = [w.FILETIME() for _ in range(4)]; f = ctypes.windll.kernel32.GetProcessTimes; f.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
        if not f(int(p._handle), *map(ctypes.byref, a)): return None
        return sum((x.dwHighDateTime << 32 | x.dwLowDateTime) for x in a[2:]) / 1e4
    import resource; u = resource.getrusage(resource.RUSAGE_CHILDREN); return (u.ru_utime + u.ru_stime) * 1000


def look(finder, win):
    """One short look. -> (pictures a second or None, pictures seen, processor ms). Raises if it can't"""
    with tempfile.TemporaryFile() as err:
        base = 0 if WIN else spent(None); p = subprocess.Popen(command(finder, win), stdout=subprocess.PIPE, stderr=err, creationflags=LOW)
        k = threading.Timer(LONG + 4, p.kill); k.start()
        try: out = p.stdout.read().decode(errors="replace"); p.wait()
        finally: k.cancel(); p.stdout.close()
        cost = spent(p) or 0; cost -= base
        if p.returncode: err.seek(0); raise OSError(err.read().decode(errors="replace").strip()[-300:] or "took too long")
    return (*count(out), cost)


class Meter:
    """Keeps the answer. It's only an answer after three looks in a row said the same"""

    def __init__(self, say=lambda *a: None, look=look): self.say, self.look = say, look; self.got = []; self.sure = None; self.words = "unknown"; self.fps = None; self.next = 0.0; self.seen = -1e9; self.peek = 0.0; self.off = None; self.bad = self.dear = 0; self.busy = False; self.n = 0; self.cost = 0.0; self.how = None

    def info(self): return dict(fps=round(self.fps) if self.fps else None, version=self.sure, words=self.words, off=self.off)

    def add(self, fps, hz=None, how="counted"):
        if how != self.how: self.how = how; self.got = []
        v, w = version(fps, hz); self.fps = fps; self.got = self.got[-2:] + [(v, w)]; was = self.sure, self.words
        if len(self.got) == 3 and len(set(self.got)) == 1 or v is None and w.startswith("at least"): self.sure, self.words = v, w
        elif len(self.got) == 3 and all(x != self.sure for x, _ in self.got): self.sure, self.words = None, w      # no longer what it was, but not clear what it is now
        if (self.sure, self.words) != was: self.say("fps", self.words, how, round(fps), "screen", hz)

    @property
    def steady(self): return self.sure is not None and len(self.got) == 3 and all(x == self.sure for x, _ in self.got)

    def reset(self): self.got = []; self.sure = None; self.words = "unknown"; self.next = 0.0       # Roblox was closed, it could be set differently next time

    def picture(self, t, frame, scale):
        """Every few seconds: is it written on the screen?"""
        if t < self.peek: return
        self.peek = t + 3; r = read(frame, scale)
        if r: self.seen = t; self.add(r[0], None, "read")

    def tend(self, t, finder, win, hz, moving):
        """Takes a look if it's time for one. Comes back at once, the look itself happens next to it"""
        if self.off or self.busy or not moving or t < self.next or t - self.seen < 60: return False
        if hz and hz <= 61:
            self.next = t + 600; self.add(hz, hz, "screen"); return False                 # there's nothing to find out
        self.busy = True; self.next = t + EVERY; threading.Thread(target=self.go, args=(finder, dict(win), hz), daemon=True).start(); return True

    def go(self, finder, win, hz):
        try:
            a = time.perf_counter(); fps, n, cost = self.look(finder, win); self.n += 1; self.bad = 0; self.cost = cost; self.dear = self.dear + 1 if cost > WORST else 0
            if fps: self.add(fps, hz)
            self.next = time.time() + max(CALM if self.steady else EVERY, cost / AVERAGE)
            if self.n <= 10 or self.n % 20 == 0 or self.dear: self.say("fps look", f"{fps or 0:.0f} from {n} pictures, {cost:.0f} ms of processor, {time.perf_counter() - a:.1f}s, next in {self.next - time.time():.0f}s")
            if self.dear >= 3: self.off = "cost"; self.say("fps looks off, they cost too much")
        except Exception as e:
            self.bad += 1; self.next = time.time() + 30 * self.bad; self.say("fps look failed", e)
            if self.bad >= 3: self.off = "failed"; self.say("fps looks off, they don't work here")
        finally: self.busy = False
