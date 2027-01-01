"""Live tracking. The graphics card copies the Roblox window (the way OBS window capture does) and hands over
five small pictures a second. It works while you're tabbed out, and never opens, reads or changes Roblox itself.
Everything here runs below normal priority, one core at most, so the game always goes first."""
import collections, json, os, shutil, subprocess, sys, tempfile, threading, time, traceback, uuid
import numpy as np, cv2
from . import desktop, fps as speed, keys, practice, tiered, tracker, vision, ways
from .audio import Sound
from .store import ffmpeg, floor_colors, mbps, FLAGS

FPS, SEG = 5, 2                        # pictures looked at a second, seconds per saved piece
SMALL = 1380                           # pieces of the small video kept (46 minutes, at most about 0.8 GB)
WIN = sys.platform == "win32"
LOW = FLAGS | (0x4000 if WIN else 0)   # below normal priority
IDLE = FLAGS | (0x40 if WIN else 0)


class Windows:
    """Finds the Roblox window. Only asks Windows for window names and sizes."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes as w
        self.c, self.w, self.u = ctypes, w, ctypes.windll.user32
        try: ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception: pass
        k = ctypes.windll.kernel32; k.GetCurrentProcess.restype = w.HANDLE
        k.SetPriorityClass.argtypes = [w.HANDLE, w.DWORD]; k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)
        for f in ("GetForegroundWindow", "FindWindowW"): getattr(self.u, f).restype = w.HWND
        for f in ("IsWindow", "IsIconic", "IsWindowVisible", "GetClientRect"): getattr(self.u, f).argtypes = [w.HWND] + ([ctypes.POINTER(w.RECT)] if f == "GetClientRect" else [])

    def find(self):
        """-> dict(id, w, h, focused, minimized) or None"""
        h = self.u.FindWindowW("WINDOWSCLIENT", "Roblox")
        if not h or not self.u.IsWindowVisible(h): return None
        r = self.w.RECT(); self.u.GetClientRect(h, self.c.byref(r))
        return dict(id=int(h), w=r.right, h=r.bottom, focused=self.u.GetForegroundWindow() == h, minimized=bool(self.u.IsIconic(h)))

    def source(self, win, width, height, fps):
        return ["-filter_complex"], f"gfxcapture=hwnd={win['id']}:max_framerate={fps}:capture_cursor=0:display_border=0:width={width}:height={height}:resize_mode=scale", True

    def hz(self, win):
        """How many pictures a second the screen that window is on can show, or None"""
        c, w, u = self.c, self.w, self.u; u.MonitorFromWindow.restype = w.HMONITOR; u.MonitorFromWindow.argtypes = [w.HWND, w.DWORD]; u.GetMonitorInfoW.argtypes = [w.HMONITOR, c.c_void_p]; u.EnumDisplaySettingsW.argtypes = [w.LPCWSTR, w.DWORD, c.c_void_p]
        m = c.create_string_buffer(104); c.c_uint32.from_buffer(m, 0).value = 104
        if not u.GetMonitorInfoW(u.MonitorFromWindow(win["id"], 2), m): return None
        d = c.create_string_buffer(220); c.c_uint16.from_buffer(d, 68).value = 220
        v = c.c_uint32.from_buffer(d, 184).value if u.EnumDisplaySettingsW(c.wstring_at(c.addressof(m) + 40), 0xFFFFFFFF, d) else 0; return v if v > 1 else None


class Feed:
    """One running copy of ffmpeg looking at the window: five pictures a second out of a pipe, and if there's an encoder
    also video pieces onto disk (made by the graphics card). The capture itself does any resizing."""

    def __init__(self, finder, win, encoder, h=1080, fps=30, rate=5.0, keep=60):
        self.dir = tempfile.mkdtemp(prefix="obby_"); self.users = 0; self.lock = threading.Lock(); self.closed = False; self.made = time.time()
        self.h = h; self.w = max(640 if h > 360 else 320, round(win["w"] * h / win["h"] / 2) * 2); self.size = (win["id"], win["w"], win["h"])
        pre, src, gpu = finder.source(win, self.w, h, fps)
        down = "hwdownload,format=bgra" if gpu else "format=bgra"
        codec = (encoder or "").rstrip("+"); take = "" if gpu and codec == encoder else ",hwdownload,format=bgra,format=nv12" if gpu else ",format=yuv420p"      # +: the encoder can't use the pictures where they are, so they're handed to it
        graph = f"{src},split=2[a][b];[a]fps={FPS},{down}[v];[b]fps={fps}" + take + "[c]" if encoder else f"{src},fps={FPS},{down}[v]"
        cmd = [ffmpeg(), "-v", "error", "-nostdin", "-threads", "1", "-filter_threads", "1"] + pre[:-1] + ["-filter_complex", graph, "-map", "[v]", "-f", "rawvideo", "-"]
        if encoder:
            cmd += ["-map", "[c]", "-c:v", codec] + dict(h264_nvenc=["-preset", "p1", "-tune", "ull"], libx264=["-preset", "ultrafast", "-pix_fmt", "yuv420p"]).get(codec, []) + \
                   ["-b:v", f"{rate}M", "-maxrate", f"{rate * 1.4:.1f}M", "-bufsize", f"{rate * 1.4:.1f}M", "-g", str(fps), "-bf", "0", "-f", "segment", "-segment_time", str(SEG), "-segment_wrap", str(keep), "-segment_format", "mpegts",
                    "-segment_list", os.path.join(self.dir, "list.csv"), "-segment_list_type", "csv", "-segment_list_size", str(keep), "-segment_list_flags", "live", os.path.join(self.dir, "p%04d.ts")]
        self.err = open(os.path.join(self.dir, "err.txt"), "wb")
        self.p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=self.err, creationflags=LOW, bufsize=0)
        self.n, self.zero, self.last = 0, None, time.time(); self.new = None; self.ev = threading.Event(); self.lost = 0
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        size = self.w * self.h * 4; bufs = [np.empty(size, np.uint8) for _ in range(3)]; k = 0
        while True:
            m = memoryview(bufs[k]); got = 0
            while got < size:
                r = self.p.stdout.readinto(m[got:])
                if not r: self.ev.set(); return
                got += r
            now = time.time(); z = now - self.n / FPS
            # the pictures are evenly spaced, so the earliest arrival gives the true clock
            self.zero = z if self.zero is None or z < self.zero or z > self.zero + 2 else self.zero
            if self.new is not None: self.lost += 1
            self.new = (self.zero + self.n / FPS, bufs[k].reshape(self.h, self.w, 4)); self.n += 1; self.last = now; k = (k + 1) % 3; self.ev.set()

    def take(self):
        self.ev.wait(.25); self.ev.clear(); x, self.new = self.new, None; return x

    @property
    def dead(self): return self.p.poll() is not None

    def why(self):
        try: x = open(self.err.name, "rb").read().decode(errors="replace").strip(); return x if len(x) < 900 else x[:600] + " ... " + x[-250:]
        except OSError: return ""

    def clip(self, a, b, out, mp4=True):
        """Joins the saved pieces between two times. Nothing is encoded, so it costs next to nothing. -> time of its first picture"""
        rows = [r.split(",") for r in open(os.path.join(self.dir, "list.csv")).read().split()]
        rows = [(r[0], float(r[1]) + self.zero, float(r[2]) + self.zero) for r in rows if len(r) == 3]
        base = 0
        use = [r for r in rows if r[2] > a and r[1] < b and os.path.exists(os.path.join(self.dir, r[0]))]
        if not use: raise ValueError("that moment is no longer saved")
        lst = os.path.join(self.dir, uuid.uuid4().hex[:8] + ".txt")
        with open(lst, "w") as f: f.writelines(f"file '{os.path.join(self.dir, r[0]).replace(os.sep, '/')}'\n" for r in use)
        start = use[0][1]; ss = int(max(0, a - start))              # there's a whole picture to start from every second
        r = subprocess.run([ffmpeg(), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-ss", f"{ss + .004 if ss else 0:.3f}", "-i", lst, "-t", f"{b - start - ss:.2f}", "-c", "copy"] + (["-avoid_negative_ts", "make_zero", "-movflags", "+faststart"] if mp4 else ["-f", "mpegts"]) + [out], capture_output=True, text=True, creationflags=IDLE)
        if r.returncode or not os.path.exists(out): raise ValueError(r.stderr[-200:])
        return start + ss

    def close(self):
        try: self.p.kill(); self.p.wait(3)
        except Exception: pass
        with self.lock: self.closed = True; self.tidy()

    def tidy(self):
        if self.closed and not self.users: self.err.close(); shutil.rmtree(self.dir, ignore_errors=True)

    def __enter__(self):                             # keeps the saved pieces around while something is still using them
        with self.lock:
            if self.closed and not self.users: raise ValueError("that moment is no longer saved")
            self.users += 1
        return self

    def __exit__(self, *a):
        with self.lock: self.users -= 1; self.tidy()


FULL = 27000            # pictures of an all jump: 90 minutes at most
REACT = 8.0             # how long after a fail a reaction still belongs to it

class Live:
    def __init__(self, store, finder=None):
        self.S, self.finder = store, finder
        self.status, self.error, self.focused = "starting", None, False; self.keys = None; self.watch = 0; self.back = False; self.B = None
        self.feed = None; self.moves = None; self.small = None; self.bad = dict(moves=0, small=0); self.wait = dict(moves=0, small=0); self.encoder = None; self.win = None; self.lay = vision.Layout(scale=store.db.get("ui", 1)); self.stop = False
        self.clips = []; self.wary = {}; self.prac = None; self.quick = []; self.sound = Sound(self.say); self.peek = 0; self.child = None; self.sid = None; self.mode = vision.Mode(); self.lesson = None; self.hold = False; self.route_busy = False; self.cost = collections.deque(maxlen=300); self.tw = tiered.Watch(self); self.fps = speed.Meter(self.say); self.told = self.hz = self.thumb = None; self.clear()
        self.school = os.path.join(store.root, "lesson"); self.saving = threading.Lock()
        self.pend = os.path.join(store.root, "pending"); os.makedirs(self.pend, exist_ok=True)
        self.logf = os.path.join(store.root, "live_log.txt")
        if os.path.exists(self.logf) and os.path.getsize(self.logf) > 400000: os.replace(self.logf, self.logf + ".old")

    def say(self, *a):
        try:
            with open(self.logf, "a", encoding="utf8") as f: f.write(time.strftime("%m-%d %H:%M:%S ") + " ".join(map(str, a)) + "\n")
        except OSError: pass

    def clear(self):
        self.run = None; self.lobby = 0; self.tid = None; self.fs = []; self.fo = None; self.last = None; self.fed = 0; self.pos = None; self.timer = None; self.unknown = None; self.rest = None; self.sight = 0; self.read = None

    def begin(self):
        if self.finder is None:
            if not WIN: self.status = "unsupported"; return
            self.finder = Windows()
        if WIN: self.keys = keys.Keys(lambda: self.focused and self.S.settings["guess"] and self.S.settings["keys"] != "screen")
        for x in os.listdir(self.pend):              # left over from being closed halfway
            if x.endswith(".ts") and not os.path.exists(os.path.join(self.pend, x + ".json")):
                try: os.remove(os.path.join(self.pend, x))
                except OSError: pass                 # still being read by the copy of the program from before. It goes next time
        try: self.lesson_back()
        except Exception as e: self.say("couldn't pick the lesson up again", repr(e))
        for f in (self.main, self.after): threading.Thread(target=self.guard, args=(f,), daemon=True).start()

    def guard(self, f):
        while not self.stop:
            try: return f()
            except Exception as e:
                traceback.print_exc(); self.say("problem", traceback.format_exc()); self.error = f"{type(e).__name__}: {e}"; time.sleep(3)

    def info(self):
        p = self.prac; w = self.tw; t = self.S.db["towers"].get(self.tid or p and p["tower"]) if self.tid or p else None; k = (0, p["rest"].all(p["last"]) and tracker.spans(p["rest"].all(p["last"]), p["start"], p["last"] - p["start"])[1] or 0, 0, p["last"] - p["rest"].last > tracker.AFK) if p else self.afk(time.time() if self.away else None)
        return dict(sound=self.sound.level if self.sound.p else None, status=self.status, error=self.error, focused=self.focused, tower=self.tid, name=t["name"] if t else self.unknown or None, timer=self.timer,
                    afk=k[1], idle=k[3], practice=round(p["last"] - p["start"]) if p else None, prun=w.prun() if w.tid else self.prun(), untracked=self.untracked(), tower_p=p["tower"] if p else w.tid, tiered=dict(tid=w.tid, pick=w.pick, lost=w.lost),
                    floor=self.S.floor(t, self.pos) if t and self.pos is not None else None, pos=self.pos, learning=self.child is not None, waiting_runs=len(self.todo()) if self.child is None else 0,
                    lesson=dict(secs=round(len(self.lesson["fs"]) / FPS), going=self.learning, full=len(self.lesson["fs"]) >= FULL, name=self.lesson["name"], tid=self.lesson["tid"], ti=self.S.is_tiered(self.lesson["tid"])) if self.lesson else None)

    @property
    def learning(self):
        """Is it really seeing the all jump it's being taught right now?"""
        return bool(self.lesson) and self.status == "practice" and len(self.lesson["fs"]) < FULL and time.time() - self.lesson.get("seen", 0) < 10

    @property
    def away(self): return self.win is not None and not self.win["focused"]

    def afk(self, now=None):
        """-> (stretches of this run without playing in run time, seconds in total, run time so far, not playing right now?). None if part of the run was before this was measured"""
        run, rest, last = self.run, self.rest, self.last
        if not run or not rest or not last: return None, None, 0, False
        t = max(last[0], now or 0); off = run["off"]; n = round(t - off, 2); old = run.get("idle0", []); is_ = t - rest.last > tracker.AFK
        if old is None: return None, None, n, is_
        s, k = tracker.spans([(a + off, b + off) for a, b in old] + rest.all(t), off, n); return s, min(k, n), n, is_

    def tally(self, now=None):
        """Keeps the time and AFK time of the run that's going on up to date"""
        if not self.run or not self.run.get("id"): return
        R = self.S.db["runs"].get(self.run["id"]); s, k, n, on = self.afk(now)
        if not R: return
        R["length"] = n
        if self.fo and time.time() - self.run.get("drawn", 0) > 15:                                 # the graph grows while you play
            K = tracker.solid(self.fo.known()); line = [[round(t - R["t0"], 1), round(q, 1)] for t, q in K[::max(3, len(K) // 250)]]; self.run["drawn"] = time.time()
            if len(line) > 2:
                old, best = self.run.get("before", ([], 0))
                with self.S.lock: R["line"] = [x for x in old if x[0] < line[0][0]] + line; R["best"] = round(max(best, max(q for _, q in K)), 1); self.S.save()
        if s is None: return
        with self.S.lock:
            R["idle"], R["afk"] = s, k; t = time.time(); m = len(self.rest.spans)
            if m > self.run.get("spans", 0) or on and t - self.run.get("saved", 0) > 60: self.run["spans"] = m; self.run["saved"] = t; self.S.save()      # so it isn't lost if the program stops

    @property
    def busy(self): return bool(self.clips) or bool(self.prac and self.focused and self.mode.on and self.prac.get('runs')) or bool(self.lesson) or (self.tid is not None and self.focused)   # tabbed out is fine: the run is carried on after a restart

    def pick_encoder(self):
        """What can make the clips here, best first. Tried for real once Roblox is open, see recorder()"""
        if not WIN: return "libx264"
        L = [e for e in ("h264_nvenc", "h264_amf", "h264_qsv", "h264_mf") if subprocess.run([ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "color=s=1280x720:r=30:d=0.2", "-c:v", e, "-f", "null", "-"], capture_output=True, creationflags=LOW).returncode == 0]
        self.ways = L[1:] + [e + "+" for e in L]; return L[0] if L else ""

    def recorder(self):
        """The capture stopped. With two graphics cards, or some drivers, the encoder can't take the pictures straight from the capture: go on to the next way of making clips, or none.
        Tracking never waits for that"""
        f = self.feed; w = f.why()
        if not self.encoder or time.time() - f.made > 60 or not any(x in w.lower() for x in ("encod", "h264_", "amf", "nvenc", "qsv", "mfx", "device context", "no such device", "vost#")): return False
        self.next_way(w); return True

    def next_way(self, why):
        was = self.encoder; self.encoder = self.ways.pop(0) if self.ways else ""; self.bad = dict(moves=0, small=0); self.say("clips by", was, "doesn't work here, now", self.encoder or "nothing", why[:300])

    # -- watching
    def main(self):
        S = self.S
        if self.encoder is None: self.ways = []; self.encoder = self.pick_encoder() or ""; self.say("clips by", self.encoder or "nothing (no hardware encoder)", "cores", os.cpu_count())
        check, fails, was = 0, 0, None
        try:
            while not self.stop:
                now = time.time()
                if now >= check:
                    check = now + 1; self.win = self.finder.find() if S.settings["live"] else None; self.focused = bool(self.win and self.win["focused"])
                    if self.prac and self.away and now - self.prac["last"] > 2 and self.mode.on: self.practicing(now, None)      # minimized: no pictures, the time goes on
                    if self.rest and self.away: self.rest.away(now); self.tally(now)      # counts on without pictures, as when minimized
                    s = S.settings; cfg = (s["clip_res"] if self.bad["small"] < 4 else 1080, s["clip_fps"], mbps(s), int((s["clip_before"] + s["clip_after"] + 50) / SEG) + 2)
                    if WIN: self.sound.tend(dict(pc=s["snd_pc"], mic=s["snd_mic"]) if self.win and self.encoder or now < self.peek else None)
                    if not self.win:
                        if self.run and (not S.settings["live"] or self.last and now - self.last[0] > 8): self.finish("left" if S.settings["live"] else "cut")
                        self.practice_over(); self.mode = vision.Mode(); self.tw.over(); self.tw.pick = None
                        self.shut(); self.fps.reset()
                        self.status = "closed" if S.settings["live"] else "off"
                    elif self.feed and (self.feed.dead or (not self.win["minimized"] and self.win["w"] > 300 and (self.feed.size != (self.win["id"], self.win["w"], self.win["h"]) or not self.clips and self.cfg != cfg))):
                        if self.feed.dead and self.recorder(): fails = 0
                        elif self.feed.dead: fails += 1; self.say("capture stopped", self.feed.why()); self.error = f"Screen capture stopped: {self.feed.why()[-160:]}" if fails > 3 else None
                        self.shut(); check = now + min(30, fails * 2)
                    if self.win and not self.feed and not self.win["minimized"] and self.win["w"] > 300 and check <= now + 1:
                        self.cfg = cfg; low = cfg[0] < 1080 and self.encoder       # smaller clips come from a second, smaller look at the window
                        if self.lay.native != self.win["h"]: self.lay = vision.Layout(self.win["h"], self.lay.scale)      # another window size: the game's text may be another size now
                        self.feed = Feed(self.finder, self.win, None if low else self.encoder, 1080, cfg[1] if not low else 30, cfg[2], cfg[3]); self.say("capture on", self.win, cfg)
                    if self.feed and self.encoder:
                        self.extra("small", cfg[0] < 1080, cfg[0], cfg[1], cfg[2], cfg[3]); self.extra("moves", s["guess"], 360, 60, 2.4, SMALL)
                    if self.win and self.win["minimized"]: self.status = "minimized"
                    st = (self.status, self.error, self.tid)
                    if st != was: self.say("status", self.info(), "text size", self.lay.scale); was = st
                if not self.feed: time.sleep(.3); continue
                x = self.feed.take()
                if x is None: self.reactions(); self.due_clips(); continue
                t0 = time.perf_counter(); vision.ME[:] = self.me(); f = vision.look(cv2.cvtColor(x[1], cv2.COLOR_BGRA2BGR), self.lay, self.tw.look(x[0])); fails = 0; self.error = None
                if f["go"] is None and self.keys: f["go"] = self.keys.moving(x[0])
                if self.lay.seen == 5 and abs(self.lay.scale - S.db.get("ui", 1)) > .004:
                    self.say("the game's text is", round(self.lay.scale, 3), "times as big, window", self.win)
                    with S.lock: S.db["ui"] = self.lay.scale; S.save()
                self.view(x[0], f); self.speed(x, f); self.reactions(); self.due_clips(); S.settings["guess"] and self.due_quick(); self.cost.append(time.perf_counter() - t0)
                if len(self.cost) == 300: c = sorted(self.cost); self.say(f"cost per picture: usual {c[150]*1000:.0f} ms, worst {c[-1]*1000:.0f} ms, skipped {self.feed.lost}"); self.cost.clear()
        finally:
            self.tw.over("cut"); self.practice_over(); self.sound.close()
            self.shut()

    def shut(self):
        self.keep_moves(); p = self.prac
        if p and p.get("runs") and self.moves and p["last"] > p.get("cut", 0):      # the small video is about to go, so what's in it is set aside now
            k, F = p["runs"].so_far(); self.practice_wins(p, k, F); p["cut"] = p["last"]; self.practice_flush(p)
        for k in ("feed", "small", "moves"):
            if getattr(self, k): getattr(self, k).close(); setattr(self, k, None)

    def extra(self, name, want, h, fps, rate, keep):
        """Keeps a second look at the window going. If it can't work here it's left off, and everything else carries on."""
        f = getattr(self, name); now = time.time()
        if f and (f.dead or not want):
            if f.dead and name == "moves" and self.cfg[0] < 1080 and self.ways and now - f.made < 10 and not f.n: self.next_way(f.why()); self.wait = dict(moves=now, small=now)
            elif f.dead:
                self.bad[name] += 1 if now - f.made < 60 else 0; self.wait[name] = now + 3 * self.bad[name]; self.say(name, "capture stopped", f.why())
            if name == "moves": self.keep_moves()
            f.close(); setattr(self, name, None); f = None
        if want and not f and self.bad[name] < 4 and now >= self.wait[name]:
            setattr(self, name, Feed(self.finder, self.win, self.encoder, h, fps, rate, keep)); self.say(name, "capture on", h, fps)

    # -- how many FPS the game runs at
    def speed(self, x, f):
        t, M = x[0], self.fps; th = f["feat"].thumb; same = float(th @ self.thumb) if self.thumb is not None else 1.0; self.thumb = th; go = f.get("go")
        if not self.focused or M.off and not isinstance(f["timer"], float): return
        try:
            if isinstance(f["timer"], float): return M.picture(t, x[1], self.lay.scale)
            if self.tw.rest is None: return                  # it only matters in tiereds, and in towers it's written on the screen
            if t >= M.next and getattr(self.finder, "hz", None): self.hz = self.finder.hz(self.win)
            M.tend(t, self.finder, self.win, self.hz, same < .995 and go is not False)
            if M.steady and M.how == "counted" and self.tw.tid and self.sid and self.told != (self.sid, M.sure):
                self.told = (self.sid, M.sure); self.say("fps version", M.sure, "for", self.sid); self.tw.version(M.sure)
        except Exception as e: M.off = "failed"; self.say("fps off", repr(e))       # never worth losing a picture over

    # -- following
    def me(self):
        d = self.B.d if self.B else {}; return [n for n in (d.get("user"), d.get("shown")) if n and all(c.isascii() and (c.isalnum() or c == "_") for c in n)]

    def watching(self, t, f):
        """While you're spectating somebody nothing is learned, followed or counted. Your own run waits where it was"""
        if f.get("watch"):
            if not self.watch: self.say("spectating")
            self.watch = 3; self.status = "spectating"
        elif self.watch: self.watch -= 1                   # the camera is on its way back
        if not self.watch: return False
        if self.run and self.last: self.last = (t, self.last[1]); self.rest.watching(t); self.back = True
        if self.prac: self.prac["last"] = t; self.prac["rest"].watching(t)
        return True

    def view(self, t, f):
        if self.watching(t, f): self.lesson_keep(); return
        f["t"] = t; v = f["timer"]; on = self.mode.step(f.get("blue")); was = self.tid
        self.practicing(t, f, was) if on or self.prac else None
        if v is not None or on:
            self.tw.clock = t
            if self.tw.rest: self.tw.over()
        elif self.tw.on(t): return self.tw.step(t, f)
        if isinstance(v, float) or on: self.sight = t
        # practice or all jump mode never counts, whatever happens in it. Neither does anything while it's being taught a tower, also when the words can't be read.
        # A timer that can't be read for a moment doesn't stop a lesson, the lobby and anything longer do
        if on or self.lesson and (isinstance(v, float) or v is None and t - self.sight < 4):
            if self.run:
                if self.run.get("id"):
                    del self.fs[max(0, len(self.fs) - 4):]; self.say("practice or all jump mode, run ended")
                    if self.fs: self.fed = min(self.fed, len(self.fs)); self.last = (self.fs[-1]["t"], self.last[1])
                    self.finish("practice")
                self.clear()
            self.status = "practice"; self.timer = None; self.lesson_add(f); return
        self.lesson_keep()
        if isinstance(v, float):
            if self.run and self.last and v < self.last[1] - 1: self.finish("left" if self.lobby >= 6 else "reset")      # a death only flashes 00:00.00, being back in the lobby stays
            if self.run and self.back and abs(t - v - self.run["off"]) > 3: self.finish("reset")      # another run by now, it began while you were spectating
            self.back = False
            if self.run is None: self.clear(); self.run = dict(off=t - v); self.rest = tracker.Idle(t - v if v < 3 else t)
            self.last = (t, v); self.timer = v; self.lobby = 0; self.status = "tracking" if self.tid else "naming" if self.unknown is None else "untaught"
        elif self.run:
            # an unreadable timer isn't a reason to end a run, the clock carries on. The lobby's 00:00.00 is, if it stays
            self.lobby += v == "lobby"
            if self.lobby >= 12 or self.last and t - self.last[0] > 40: self.finish("left")
        if not self.run: self.status = "waiting"; self.timer = None; return
        if v == "lobby": return                          # that's the lobby (or the flash before a new try), not the tower
        f["idle"] = self.rest.step(t, f["feat"], f.get("go"), self.away); self.fs.append(f); len(self.fs) % 5 or self.tally()
        if self.tid is None and len(self.fs) > 1500: del self.fs[:100]      # five minutes at most, for when the name can't be read for a while
        if self.tid is None and len(self.fs) >= 10 and len(self.fs) % 5 == 0: self.name()
        if self.tid: self.follow()

    def practicing(self, t, f, tid=None):
        """Practice and all jump don't count as runs, but the time spent in them does, AFK apart like anywhere else.
        f: the picture, None when there isn't one (minimized), or when it's over"""
        p = self.prac; on = self.mode.on
        if p and not on:                                 # the words can be hidden for a moment
            if t - p["last"] > 10 or f is None: self.practice_over()
            return
        if not p:
            le = self.lesson; p = self.prac = dict(id=uuid.uuid4().hex[:8], start=t, last=t, rest=tracker.Idle(t), tower=le["tid"] if le else tid, name=le["name"] if le else None, strips=[], sure=bool(le or tid), saved=0.0, session=self.sid, miss=3 if self.unknown is not None and not tid else 0)
        p["last"] = t; p["n"] = p.get("n", 0) + 1
        if f is None: p["rest"].away(t)
        else:
            f["idle"] = p["rest"].step(t, f["feat"], f.get("go"), self.away); self.practice_run(p, f)
            if f["strip"] is not None and not self.lesson:
                p["strips"] = p["strips"][-19:] + [f["strip"]]
                if len(p["strips"]) == 20 and p["n"] % (100 if p["sure"] else 10) == 0:
                    w, moved = vision.name_mark(p["strips"])
                    with self.S.lock: x = self.S.by_name(w, vision.game()) if moved > 22 else None
                    if moved > 22: p["miss"] = 0 if x else p["miss"] + 1
                    if x and p["sure"] and x != p["tower"]: self.practice_over(); return self.practicing(t, f, x)     # another tower
                    if x and x != p["tower"]: p.pop("runs", None)
                    if x: p["tower"], p["sure"] = x, True
        if t - p["saved"] > 15 and t - p["start"] > 5: p["saved"] = t; self.practice_save()

    def prun(self):
        """The practice run going on (or the last one, until you get going again): from where, how far, its fails, and how earlier ones from about the same spot went"""
        p = self.prac; r = p and p.get("runs"); u = r and r.run; d = p and p.get("done")
        if u and u["first"] and (not d or r.best - u["first"][1] >= 1.5): a, b, F, u = u["first"][1], r.best, [[x[1], x[3], x[0] in u["cp"]] for x in u["falls"]], u["id"]; over = None
        elif d: a, b, F, u, over = d["from"], d["best"], [[x[1], x[2], len(x) > 3] for x in d["falls"]], d["id"], d["end"]
        else: return None
        old = [x for x in list(self.S.db["pruns"].values()) if x["tower"] == p["tower"] and x["id"] != u and abs(x["from"] - a) <= practice.NEAR]
        return dict(a=a, b=max(a, b), over=over, fails=F, n=len(old), top=max((x["best"] for x in old), default=None))

    def untracked(self):
        """Practicing in a tower that isn't tracked: its name, "" if that isn't known either, None if it is tracked or still being worked out"""
        p = self.prac
        if not p or self.lesson: return None
        if p["tower"]: return None if self.S.ready(p["tower"]) else self.S.db["towers"][p["tower"]]["name"]
        return "" if p["miss"] >= 3 else None

    def practice_run(self, p, f):
        """Splits practice into runs, once it's known which tower this is"""
        S = self.S
        if self.lesson: return
        if not p["tower"] or not p["sure"] and p["n"] < 100: p["early"] = p.get("early", [])[-150:] + [f]; return
        if "runs" not in p:
            tid = p["tower"]; p["runs"] = practice.Runs(S.route(tid), S.nets(tid), S.starts(tid), lambda r, k=(), F=(): self.practice_done(p, r, k, F), lambda q: S.at_top(tid, q), S.tops().get(tid), lambda a, b: S.fine_drop(tid, a, b), lambda V: self.practice_learn(p, V)) if S.ready(tid) else None
        r = p["runs"]
        if not r: return
        r.route = S.route(p["tower"]); q = p.setdefault("early", []); q.append(f)
        for x in q[:4]: r.step(x)                        # catches up a little at a time
        del q[:4]

    def practice_learn(self, p, V):
        """You got past a spot in a way that looked new: from now on it knows that way too. Saved by the learning program later"""
        S = self.S; n = 0
        with S.lock:
            o = S.route(p["tower"]).own
            for q, f, jpg in V:
                if q < o.end - .5 and (np.abs(o.arrays()[1] - q) < .25).sum() < tracker.PER_BIN * 3 and o.find(f, q, 6)[1] < tracker.SURE: o.put(q, f); p.setdefault("learn", []).append((q, f)); n += 1
        if n: self.say("practice taught", n, f"new views around {V[0][0]:.0f} to {V[-1][0]:.0f}")

    def practice_wins(self, p, K, F):
        """Remembers where you were and which moments to read your keys from"""
        cut = p.get("cut", 0); p["known"] = p.get("known", []) + [tuple(k) for k in K]
        p["wins"] = p.get("wins", []) + [w for w in ways.moments(self.S.db, p["tower"], K, F) if w[1] - 1 > cut]

    def practice_flush(self, p):
        """Hands what practice taught it, and the moments around your tries, to the programs that read them when there's time"""
        L, W, K, tid = p.pop("learn", []), p.pop("wins", []), p.pop("known", []), p["tower"]; stamp = f"{p['id']}_{int(time.time())}"; p["flushed"] = p["last"]
        if L:
            fs = [dict(t=q, timer=None, feat=f) for q, f in L]; f = os.path.join(self.pend, stamp + ".npz")
            threading.Thread(target=lambda: tracker.save_run(f, fs, dict(kind="ways", tid=tid, rid=p["id"], end="practice")), daemon=True).start()
        feed = self.moves
        if K: self.S.known_moves(p["id"], K)
        if not W or not feed: return
        M = []
        for a, b in sorted(W):
            if M and a <= M[-1][1] + .5: M[-1][1] = max(M[-1][1], b)
            else: M.append([a, b])
        path = os.path.join(self.pend, stamp + ".ts"); meta = dict(rid=p["id"], tid=tid, src=path, wins=M, practice=True)
        try: feed.__enter__()
        except ValueError: return
        def go():
            try:
                time.sleep(0 if feed.closed or feed.dead else SEG + 1); meta["t0"] = feed.clip(M[0][0], M[-1][1], path, False); self.keys and self.keys.save(path, M[0][0], M[-1][1])
                with open(path + ".json", "w", encoding="utf8") as f: json.dump(meta, f)
            except Exception as e: self.say("practice movements not kept", e)
            finally: feed.__exit__()
        threading.Thread(target=go, daemon=True).start()

    def practice_done(self, p, r, K=(), F=()):
        S = self.S; idle, afk = tracker.spans(p["rest"].all(p["last"]), r["start"], r["length"])
        with S.lock: S.db["pruns"][r["id"]] = dict(r, tower=p["tower"], prac=p["id"], start=round(r["start"], 1), idle=idle, afk=min(afk, r["length"])); S.save()
        if r["end"] != "live":
            p["done"] = r; self.practice_wins(p, K, F)
            if p["last"] - p.get("flushed", p["start"]) > 480: self.practice_flush(p)
        if r["end"] != "live": self.say("practice run", r["id"], f"{r['from']} to {r['best']}", r["end"], f"{r['length']}s", r["clips"] or "")

    def practice_save(self):
        p = self.prac; S = self.S
        if not p["tower"] and not p["name"] or p["last"] - p["start"] < 5: return
        n = round(p["last"] - p["start"], 1); idle, afk = tracker.spans(p["rest"].all(p["last"]), p["start"], n)
        with S.lock:
            s = S.db["sessions"].get(p["session"]); new = p["id"] not in S.db["practice"]
            S.db["practice"][p["id"]] = dict(id=p["id"], tower=p["tower"], name=p["name"], session=p["session"] if s and s["tower"] == p["tower"] else None, start=round(p["start"], 1), length=n, idle=idle, afk=min(afk, n)); S.save()
        if new: self.say("practice or all jump time", p["id"], p["tower"] or p["name"])
        r = p.get("runs") and p["runs"].look()
        if r and r["best"] - r["from"] >= 1.5: self.practice_done(p, r)

    def practice_over(self):
        if self.prac:
            p = self.prac
            if p.get("runs"): [p["runs"].step(x) for x in p.get("early", [])]; p["runs"].end("left"); p["runs"] = None; self.practice_flush(p)
            self.practice_save(); self.say("practice or all jump over", round(self.prac["last"] - self.prac["start"]), "s"); self.prac = None

    def name(self):
        """Only the name on screen says which tower this is. Towers can look alike, so the views alone are never enough"""
        S = self.S; t = None; g = S.game(self.fs[-60:]); w, moved = vision.name_mark([x["strip"] for x in self.fs[-20:]])
        with S.lock:
            t = S.by_letters([x["strip"] for x in self.fs[-10::3]], [x["feat"] for x in self.fs[-60:]], g); was, self.read = self.read, t
            if t != was: t = None                               # it has to read the same name twice
            if t is None and moved > 22: t = S.by_name(w, g)    # a tower we know: a few seconds is enough
            m = vision.read_name([x["strip"] for x in self.fs[-100:]]) if t is None and moved > 22 and len(self.fs) >= 60 and len(self.fs) % 30 == 0 else None
            if t is None and m is not None: t = S.by_name(m, g)
            if t is None and m is not None:
                t = S.identify(self.fs[-300:], False)
                if t is None and self.unknown is None: self.unknown = ""; self.say("in a tower that has no data")
            if t is None and self.unknown is None and len(self.fs) >= 290: self.unknown = ""
            if t is None: return
            if not S.ready(t): self.unknown = S.db["towers"][t]["name"]; return
            self.tid = t; self.fo = S.follow(t, self.run["off"]); self.miss = {}; self.status = "tracking"
            if self.sid is None or S.db["sessions"].get(self.sid, {}).get("tower") != t: self.sid = S.session(t, self.fs[0]["t"])
            # same clock as a run that was cut off (the program restarted, or lost sight of it): carry that one on
            old = next((r for r in S.db["runs"].values() if r["file"] == "live" and r["tower"] == t and r["end"] not in ("reset", "win") and abs(r["t0"] - self.run["off"]) < 1.5), None)
            rid = old["id"] if old else uuid.uuid4().hex[:8]; self.run["id"] = rid; self.run["sid"] = self.sid
            if old:
                self.run["before"] = (old["line"], old["best"]); self.run["idle0"] = old.get("idle"); old["end"] = "live"; self.sid = self.run["sid"] = old["session"]; S.db["sessions"][self.sid]["open"] = True; S.save()
            else: S.db["runs"][rid] = dict(id=rid, session=self.sid, tower=t, start=self.fs[0]["t"], t0=self.run["off"], length=0, end="live", file="live", best=0, line=[], idle=[], afk=0.0); S.save()
            self.say("run", rid, "carried on" if old else "new")

    def follow(self):
        r = self.S.route(self.tid); n = 0
        while self.fed < len(self.fs) and n < 4:        # catches up a little at a time after working out the name
            x = self.fs[self.fed]; self.fed += 1; n += 1; q = self.fo.step(x["t"], x["feat"], r, x.get("go"), x.get("idle"), x.get("jpg") or b"")
            if q is not None and self.miss: self.made(x["t"], q)
            if q is not None: self.pos = q
            x["strip"] = None
        for x in self.fo.new_fails(): self.fail(x)
        while self.fo.odd:
            at, sure = self.fo.odd.pop(); self.say("too far up", round(min(at)), "to", round(max(at)), "at", round(self.fo.now - self.fo.zero), "s", "wrong color" if sure else "")
            if at: self.S.odd(self.tid, at, self.fo.now - self.fo.zero, sure, self.run["id"])
        while self.fo.guessed: a, b = self.fo.guessed.pop(); self.S.maybe_skip(self.tid, a, b); self.say("maybe a skip", round(a, 1), "to", round(b, 1))
        while self.fo.skipped: a, b, sure = self.fo.skipped.pop(); self.S.skip(self.tid, a, b, sure); self.say("skip", round(a, 1), "to", round(b, 1), "sure" if sure else "")
        while self.fo.more:                              # a fall that turned out to go further down
            a, b = self.fo.more.pop(); f = self.found(a)
            if f: f["to"], f["landed_t"] = round(b[3], 1), round(b[2], 2); self.S.save(); self.say("fail", f["id"], "went on to", f["to"])
        while self.fo.undo:                              # you were still up there after all
            f = self.found(self.fo.undo.pop())
            if f and not f["reasons"] and not f["note"] and not f["star"]:
                with self.S.lock:
                    self.clips = [c for c in self.clips if c[1] != f["id"]]; self.quick = [c for c in self.quick if c[1] != f["id"]]; self.miss.pop(f["id"], None)
                    if f["clip"]: self.S.drop_clip(f)
                    del self.S.db["fails"][f["id"]]; self.S.save()
                self.say("fail", f["id"], "taken back")

    def found(self, x): return next((f for f in self.S.db["fails"].values() if f["run"] == self.run["id"] and abs(f["t"] - x[0]) < .1), None)

    def made(self, t, q):
        """Did you just make a jump you failed earlier in this run? Then it's worth a look at what you did differently"""
        for fid, (p, since) in list(self.miss.items()):
            if (self.S.db["fails"].get(fid) or {}).get("same", 0) >= 4: self.miss.pop(fid); continue       # enough to go by already
            if t <= since or q < p + 1.2: continue
            k = [x for x in self.fo.known(60) if x[0] > since and x[1] >= p - .3]
            if len(k) < 3 or q > p + 6: self.miss.pop(fid) if q > p + 12 else None; continue
            for i in [i for i, (a, _) in self.miss.items() if abs(a - p) < 2]: self.miss.pop(i, None)
            if self.moves and len(self.quick) < 6: self.quick.append((t + 3 + SEG, None, p, k[0][0]))

    def close_run(self, end):
        S = self.S; rid = self.run["id"]
        with S.lock:
            R = S.db["runs"][rid]; self.rest.t = min(self.rest.t, self.last[0]); self.tally(); R["length"] = round(self.last[0] - self.run["off"], 2); R["end"] = end
            S.db["sessions"][R["session"]]["end"] = self.last[0]; S.finish_run(rid, tracker.solid(self.fo.known()))
            line, best = self.run.get("before", ([], 0)); R["line"] = [x for x in line if not R["line"] or x[0] < R["line"][0][0]] + R["line"]; R["best"] = max(best, R["best"]); S.save()

    def fail(self, x, ended=False):
        S = self.S
        with S.lock:
            fid = S.add_fail(self.run["id"], self.sid, self.tid, x, 0, self.run["off"], ended, live=True); S.think(); S.save()
            if self.moves: self.quick.append((x[0] + (6.5 if ended or x[1] - x[3] >= 8 else max(1.5, min(x[2] - x[0], 4))) + SEG + 1, fid)); ended or self.miss.update({fid: (x[1], x[2])})
            w = next(f["weight"] for f in S.fails_view() if f["id"] == fid)
        if S.settings["react"] and self.encoder and not S.db["fails"][fid]["hidden"]: self.wary[fid] = (x[0], None)
        self.say("fail", fid, f"{x[1]:.1f}->{x[3]:.1f}", "importance", w, "ended" if ended else "")
        if w >= S.settings["clip_min"] and not S.db["fails"][fid]["hidden"] and self.encoder: self.clips.append((min(x[2], x[0] + 12) + S.settings["clip_after"], fid))      # wandering around after the fall doesn't have to be in it

    def reactions(self):
        """Loud into the microphone within a few seconds of a fail: that one gets a clip whatever its importance, and it runs on until after you're done"""
        now = time.time(); s = self.S.settings
        for fid, (t, heard) in list(self.wary.items()):
            f = self.S.db["fails"].get(fid); at = self.sound.shouted(max(t - .3, (heard or 0) + .01), min(now, t + REACT if not heard else min(heard + 2.5, t + 25)), s["react_db"]) if f and s["react"] else None
            if at:
                if not heard: f["react"] = True; self.S.save(); self.say("reaction", fid, f"{at - t:.1f}s after")
                self.wary[fid] = (t, at); end = at + s["react_after"]; old = next((c for c in self.clips if c[1] == fid), None)
                if old: self.clips.remove(old)
                self.clips.append((max(end, old[0] if old else min(f["landed_t"], t + 12) + s["clip_after"]), fid))
            elif not f or now > (heard + 3 if heard else t + REACT + .5): self.wary.pop(fid)

    def due_clips(self):
        s = self.S.settings; now = time.time()
        for c in [c for c in self.clips if now > c[0] + SEG + 1]:
            self.clips.remove(c); f = self.S.db["fails"].get(c[1]); feed = self.small or self.feed
            if f and feed: threading.Thread(target=self.cut, args=(feed, f, f["t"] - s["clip_before"], c[0]), daemon=True).start()

    def cut(self, feed, f, a, b):
        S = self.S; s = S.settings; out = os.path.join(S.root, "clips", f["id"] + ".mp4"); wavs = []
        try:
            with feed:
                part = os.path.join(feed.dir, f["id"] + ".mp4"); t0 = feed.clip(a, b, part)
                for i, k in enumerate(("pc", "mic")):
                    w = os.path.join(feed.dir, f"{f['id']}_{k}.wav")
                    if s["snd_" + k] != "off" and s["vol_" + k] > 0 and self.sound.wav(i, t0, b, w): wavs.append((w, s["vol_" + k] / 100))
                if wavs:
                    mix = ";".join(f"[{i + 1}:a]aresample=48000,volume={v:.2f}[a{i}]" for i, (_, v) in enumerate(wavs)) + ";" + "".join(f"[a{i}]" for i in range(len(wavs))) + f"amix=inputs={len(wavs)}:normalize=0,alimiter=limit=0.97[a]"
                    r = subprocess.run([ffmpeg(), "-v", "error", "-y", "-i", part] + [x for w, _ in wavs for x in ("-i", w)] + ["-filter_complex", mix, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", part + ".s.mp4"], capture_output=True, text=True, creationflags=IDLE)
                    if r.returncode: self.say("clip sound failed", r.stderr[-200:])
                    else: part += ".s.mp4"
                shutil.copyfile(part, out)
            with S.lock: f["clip"] = f["id"] + ".mp4"; f["clip_at"] = round(max(0, f["t"] - t0), 2); S.trim(keep=f["id"]); S.save()
        except Exception as e: self.say("clip failed", f["id"], e)

    def finish(self, end):
        if self.run and self.run.get("tier"): return self.tw.over(end)
        if self.run and self.run.get("id"):
            while self.fed < len(self.fs): self.follow()
            f = self.found(self.fo.loose[0]) if self.fo.loose and (end == "reset" or end == "left" and self.S.at_top(self.tid, self.pos or 0) == "no") else None
            if f: f["ended"], f["to"] = True, 0.0; self.S.save(); self.say("fail", f["id"], "ended the run")      # it fell somewhere it doesn't know, and that was the end of it
            elif end == "reset":
                a, q = self.fo.last_spot(self.S.route(self.tid)); self.fail((a, q, self.last[0], 0.0), True)
            elif end == "left" and self.fo.strayed() and self.S.at_top(self.tid, self.pos or 0) == "no":      # fell, never got back to the route, left
                a, q = self.fo.last_spot(self.S.route(self.tid)); self.fail((a, q, self.last[0], 0.0), True)
            S = self.S; S.known_moves(self.run["id"], self.fo.known()); self.keep_moves(); self.close_run(end)
            if end != "practice": self.finished(self.run["id"], self.tid, end)
            if len(self.fs) >= 50:
                meta = dict(rid=self.run["id"], tid=self.tid, off=self.run["off"], end=end); fs = self.fs; p = os.path.join(self.pend, f"{self.run['id']}_{int(time.time())}.npz")
                threading.Thread(target=lambda: tracker.save_run(p, fs, meta), daemon=True).start()
            if end == "left": self.S.db["sessions"][self.sid]["open"] = False
        if end == "left": self.sid = None
        self.clear()

    def finished(self, rid, tid, end):
        """Did that run end at the top? Position decides once the top is known. The first time, your new badge does."""
        from .badges import TEA, key
        S = self.S; t = S.db["towers"][tid]; top = S.at_top(tid, self.pos or 0) if end != "reset" else "no"; tea = TEA.get(key(t["name"])); self.say("run over", rid, end, f"at {self.pos or 0:.1f}", "top:", top)
        if top == "no" and end != "reset" and S.at_top(tid, S.db["runs"][rid]["best"]) != "no": top = "maybe"       # it was up there, so ask instead of guessing
        if top == "yes" and end == "left":
            with S.lock: S.mark_win(rid, True, "top"); S.save()
            self.say("completed", rid)
        def badge(got):
            with S.lock:
                r = S.db["runs"].get(rid)
                if not r or r["end"] == "win": return
                if got and r["best"] < .4 * S.route(tid).length: self.say("badge, but that run was too low", rid); return       # beaten somewhere else
                if got: S.mark_win(rid, True, "badge"); self.say("completed", rid, "by badge")
                elif got is None and top == "maybe": r["ask"] = True; self.say("not sure about", rid)
                else: return
                S.save()
        if self.B and tea and end != "reset": self.B.watch(tea["name"], badge)
        elif end != "reset": badge(None)

    # -- keeping how you moved, for the guesses
    def keep_moves(self):
        """Sets aside the small video of this run so far. It's read later, then deleted."""
        feed, run = self.moves, self.run
        if not (feed and run and run.get("id") and self.last): return
        a, b = max(run["off"], run.get("kept", 0)), self.last[0] + 2; run["kept"] = b; p = os.path.join(self.pend, f"{run['id']}_{int(time.time())}.ts"); meta = dict(rid=run["id"], tid=self.tid, src=p)
        try: feed.__enter__()
        except ValueError: return
        def go():
            try:
                time.sleep(0 if feed.closed or feed.dead else SEG + 1); meta["t0"] = feed.clip(a, b, p, False); self.keys and self.keys.save(p, a, b)
                with open(p + ".json", "w", encoding="utf8") as f: json.dump(meta, f)
            except Exception as e: self.say("movements not kept", e)
            finally: feed.__exit__()
        threading.Thread(target=go, daemon=True).start()

    def due_quick(self):
        """A first guess a few seconds after a fail. It's made again, better, once the run is over."""
        if not self.quick or self.child or time.time() < self.quick[0][0]: return
        _, fid, *made = self.quick.pop(0); f = self.S.db["fails"].get(fid); feed = self.moves; rid = self.run and self.run.get("id")
        if not (made and rid or f) or not feed or f and f["hidden"] or (self.focused and (os.cpu_count() or 1) < 12): return
        known = [list(map(float, k)) for k in self.fo.known()] if rid and self.fo else []; at = made[1] if made else f["t"]; known = [k for k in known if at - 8 < k[0] < at + 5]
        def go():
            p = os.path.join(feed.dir, (fid or f"m{int(at)}") + ".ts")
            try:
                with feed:
                    self.S.known_moves(rid, known) if rid and (made or f["run"] == rid) else None
                    if made:
                        t0 = feed.clip(at - 5.5, at + 2.6, p, False); self.keys and self.keys.save(p, at - 5.5, at + 2.6); err = self.S.run_moves(dict(rid=rid, tid=self.tid, spot=made[0], src=p, t0=t0, rest=1), IDLE)
                        return self.say("made it", round(made[0], 1), err or [(f["id"], f.get("same"), f.get("guess"), f.get("why")) for f in list(self.S.db["fails"].values()) if f["run"] == rid and abs(f["pos"] - made[0]) < 2])
                    t0 = feed.clip(f["t"] - 6, f["t"] + (6.5 if f["ended"] or f["pos"] - f["to"] >= 8 else 1.6), p, False); self.keys and self.keys.save(p, f["t"] - 6, f["t"] + 7)
                    err = self.S.run_moves(dict(rid=f["run"], tid=f["tower"], fail=fid, src=p, t0=t0, rest=1), IDLE)
                    self.say("guess", fid, err or f.get("guess"), f.get("why"), "flung" if f.get("flung") else "")
            except Exception as e: self.say("guess failed", fid, e)
        threading.Thread(target=go, daemon=True).start()

    def do_moves(self, rest):
        """Reads one finished run's movements. -> False if there was nothing to do"""
        L = sorted(x for x in os.listdir(self.pend) if x.endswith(".ts.json"))
        for x in L:
            p = os.path.join(self.pend, x)
            try: j = json.load(open(p, encoding="utf8"))
            except ValueError: j = None
            if j and self.run and j["rid"] == self.run.get("id"): continue           # still climbing
            if j and j.get("practice") and rest and self.prac and self.focused and len(L) < 4: continue
            err = "unreadable" if not j or j["rid"] not in self.S.db["runs"] and not j.get("practice") else None
            try:
                if not err: t = time.time(); err = self.S.run_moves(dict(j, rest=rest), IDLE, lambda c: setattr(self, "child", c)); self.say("movements read", j["rid"], f"{time.time() - t:.0f}s", err or "")
            finally:
                self.child = None
                for q in (p, p[:-5], p[:-5] + keys.EXT):
                    try: os.remove(q)
                    except OSError: pass
            return True
        return False

    # -- learning from finished runs, in a separate lowest-priority program
    # -- teaching it a tower by playing through it in all jump or practice mode
    def lesson_start(self, tid, fresh): self.lesson = dict(tid=tid, fresh=fresh, fs=[], at=0.0, name=self.S.db["towers"][tid]["name"] if tid else str((fresh or {}).get("name") or "a new tower")); self.lesson_wipe(); self.say("lesson started", self.lesson["name"])

    def lesson_add(self, f):
        L = self.lesson
        if not L or len(L["fs"]) >= FULL: return
        L["seen"] = time.time()
        if L["fs"] and not f.get("go") and float(L["fs"][-1]["feat"].thumb @ f["feat"].thumb) > .995: return
        L["at"] += 1 / FPS; L["fs"].append(dict(t=L["at"], timer=None, game=vision.game(), feat=f["feat"], go=f.get("go"), jpg=f["jpg"], strip=f["strip"] if len(L["fs"]) < 600 else None))
        if len(L["fs"]) - L.get("kept", 0) >= 20 * FPS: self.lesson_keep()

    def lesson_wipe(self): shutil.rmtree(self.school, ignore_errors=True)

    def lesson_keep(self, now=False):
        """Puts what it saw since the last time on disk, so closing the program halfway doesn't lose the all jump"""
        L = self.lesson; a = L.get("kept", 0) if L else 0; n = len(L["fs"]) if L else 0
        if n - a < (1 if now else 5 * FPS): return
        L["kept"] = n; part = L["fs"][a:n]; m = dict(tid=L["tid"], fresh=L["fresh"], name=L["name"], game=part[-1]["game"])
        def go():
            with self.saving:
                if self.lesson is not L: return                 # it's over by now
                try:
                    os.makedirs(self.school, exist_ok=True); p = os.path.join(self.school, f"{a:06d}.npz")
                    K = {str(i): x["strip"] for i, x in enumerate(part) if x["strip"] is not None}
                    if K: np.savez(p + ".strips", **K)
                    tracker.save_run(p, part, m)
                except OSError as e: self.say("all jump not saved", e)
        go() if now else threading.Thread(target=go, daemon=True).start()

    def lesson_back(self):
        """The program was closed during an all jump: carry on where it was"""
        P = sorted(x for x in os.listdir(self.school) if len(x) == 10 and x.endswith(".npz")) if os.path.isdir(self.school) else []; fs = []; m = None
        for x in P:
            p = os.path.join(self.school, x)
            try: part, m = tracker.load_run(p)
            except Exception as e: self.say("part of the all jump is unreadable", x, repr(e)); continue
            K = {}
            if os.path.exists(p + ".strips.npz"):
                with np.load(p + ".strips.npz") as z: K = {int(k): z[k] for k in z.files}
            fs += [dict(t=f["t"], timer=None, game=m["game"], feat=f["feat"], go=f["go"], jpg=f["jpg"], strip=K.get(i)) for i, f in enumerate(part)]
        if not fs or m["tid"] and m["tid"] not in self.S.db["towers"]: return self.lesson_wipe()
        self.lesson = dict(tid=m["tid"], fresh=m["fresh"], fs=fs, at=fs[-1]["t"], name=m["name"], kept=len(fs)); self.say("lesson carried on", m["name"], round(len(fs) / FPS), "s")

    def lesson_cancel(self):
        L, self.lesson = self.lesson, None
        if L: self.say("lesson cancelled", L["name"], round(len(L["fs"]) / FPS), "s")
        with self.saving: self.lesson_wipe()

    def lesson_stop(self):
        L = self.lesson
        if not L: raise ValueError("Teaching wasn't on.")
        if len(L["fs"]) < 100: raise ValueError("It didn't see you in a tower for long enough, so there's nothing to learn yet.")
        self.lesson = None
        self.say("lesson over", len(L["fs"])); d = os.path.join(self.S.root, "recent"); os.makedirs(d, exist_ok=True)       # kept, so nothing has to be climbed again if learning goes wrong
        for x in sorted(x for x in os.listdir(d) if x.startswith("lesson_")): os.remove(os.path.join(d, x))
        tracker.save_run(os.path.join(d, f"lesson_{int(time.time())}.npz"), L["fs"], dict(tid=L["tid"], fresh=L["fresh"]))
        with self.saving: self.lesson_wipe()
        return L

    def todo(self): return sorted(x for x in os.listdir(self.pend) if x.endswith(".npz") and ".tmp" not in x and not x.endswith(keys.EXT))

    def after(self):
        """Waits until you're not playing. On a PC with cores to spare it also works slowly in the background."""
        S = self.S
        while not self.stop:
            time.sleep(2); t = self.todo(); free = not self.focused or self.status in ("closed", "off", "waiting", "minimized")
            if not free and ((os.cpu_count() or 1) < 12): continue
            if not t: self.do_moves(0 if free else 1.5); continue
            if self.hold: continue                       # a tower is being taught right now, runs wait their turn
            p = os.path.join(self.pend, t[0])
            if time.time() - os.path.getmtime(p) < 3: continue
            args = desktop.host() + ["-c", "import sys; from obbytracker.live import learn_job; learn_job(*sys.argv[1:])", S.root, p, "0" if free else "3"]
            meta = None; self.route_busy = True
            try:
                self.child = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=IDLE, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
                out, err = self.child.communicate(); meta = json.loads(out) if self.child.returncode == 0 else None
                if meta: self.learned(meta)
                else: self.say("learning failed", err[-600:].decode(errors="replace"))
            finally:
                self.child = None; self.route_busy = False
                try:                              # the last few runs stay, so a mistake can be looked into
                    if meta and meta.get("kind") == "ways": os.remove(p)
                    else:
                        d = os.path.join(S.root, "recent"); os.makedirs(d, exist_ok=True); os.replace(p, os.path.join(d, ("" if meta else "bad_") + t[0]))
                        n = 0
                        for i, x in enumerate(sorted((x for x in os.listdir(d) if not x.startswith(("lesson_", "tier_"))), key=lambda x: -os.path.getmtime(os.path.join(d, x)))):
                            n += os.path.getsize(os.path.join(d, x))
                            if i and (i > 2 or n > 120e6): os.remove(os.path.join(d, x))
                except OSError: pass

    def learned(self, j):
        S = self.S; tid, rid = j["tid"], j["rid"]; new = os.path.join(S.root, "routes", tid + ".new.npz")
        if tid not in S.db["towers"]: return
        if j.get("skip"): return self.say("didn't learn from", rid, j["skip"])
        r = tracker.Route.load(new); r.guide = S.route(tid).guide; tid = S.db["runs"].get(rid, {}).get("tower", tid)      # its session could be in another version by now
        if S.is_tiered(tid): r.off = S.route(tid).off       # what it has seen of the start so far
        with S.lock:
            S.put_route(tid, r)
            for q, f in (self.prac or {}).get("learn", []) if (self.prac or {}).get("tower") in S.group(tid) else (): r.own.put(q, f)
            if rid in S.db["runs"]:
                have = [f for f in S.db["fails"].values() if f["run"] == rid]
                for x in j["fails"]:
                    if all(abs(x[2] - f["landed_t"]) > 4 and abs(x[0] - f["t"]) > 3 for f in have): S.add_fail(rid, S.db["runs"][rid]["session"], tid, tuple(x), 0, j["off"], live=True)
                R = S.db["runs"][rid]; line, best = R["line"], R["best"]; S.finish_run(rid, [tuple(k) for k in j["known"]])
                if line and (not R["line"] or line[0][0] < R["line"][0][0] - 5): R["line"] = [x for x in line if not R["line"] or x[0] < R["line"][0][0]] + R["line"]   # only part of the run was in that file
                R["best"] = max(best, R["best"])
            if "known" in j: S.known_moves(rid, j["known"])
            S.save()
        try: os.remove(new)
        except OSError: pass
        if j.get("kind") == "ways": return self.say("learned", j["added"], "new views from practice")
        if j.get("mixed"): self.say("nothing new kept from", rid, "a lower floor showed up on a higher one")
        self.say("learned from run", rid, "route", round(r.own.end, 1))


def learn_job(root, path, rest):
    rest = float(rest); mark = [time.perf_counter()]
    def pause():
        d = time.perf_counter() - mark[0]
        if rest and d > .02: time.sleep(d * rest); mark[0] = time.perf_counter()
    fs, m = tracker.load_run(path); db = json.load(open(os.path.join(root, "data.json"), encoding="utf8")); tw = db["towers"].get(m["tid"]) or {}; p = os.path.join(root, "routes", (tw.get("link") or m["tid"]) + ".npz")
    r = tracker.Route.load(p) if os.path.exists(p) else tracker.Route()
    if tw.get("redo"): return print(json.dumps(dict(m, skip="the tower is being redone")))
    if m.get("kind") == "ways":                          # new ways of doing jumps, from practice. Their positions are already known
        n = 0
        for f in fs:
            pause()
            if r.own.find(f["feat"], f["t"], 6)[1] < tracker.SURE: r.own.put(f["t"], f["feat"]); n += 1
        r.guide = tracker.Views(); r.save(os.path.join(root, "routes", m["tid"] + ".new.npz")); return print(json.dumps(dict(m, added=n)))
    had = r.own.end; before = r.copy(); tracker.learn(r, fs, m["end"] == "reset", pause)
    st, F = sorted(f["start"] for f in tw.get("floors", []) if f["start"] is not None), floor_colors(tw) if tw else None
    if F is not None and had and r.mixed(st, F) and not before.mixed(st, F): r = before; m["mixed"] = True      # it took a fall for new ground, so nothing new is kept
    if had and r is not before and m["end"] != "win" and not len(r.guide): r.second_look(before)
    w = tracker.Follow([n["at"] for n in tw.get("nets", [])]); w.starts = st; w.zero, w.F, w.skips = m.get("off"), F, [(x["a"], x["b"]) for x in tw.get("skips", [])]
    for f in fs: w.step(f["t"], f["feat"], r, f.get("go"), f.get("idle"), f.get("jpg") or b""); pause()
    g, r.guide = r.guide, tracker.Views(); r.save(os.path.join(root, "routes", m["tid"] + ".new.npz"))
    print(json.dumps(dict(m, fails=[list(map(float, x)) for x in tracker.trust(w.fails(True), had)], known=[list(map(float, x)) for x in tracker.solid(w.known())])))
