"""Sound for clips. A small separate program listens to the PC's sound and, only if you pick one, a microphone,
and hands it over in small pieces. The last couple of minutes are kept in memory, nothing is written unless a clip is saved."""
import collections, json, os, struct, subprocess, sys, threading, time, wave
import numpy as np

from . import desktop

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
HEAD = struct.Struct("<BdIBI")             # which one, time it ended, rate, channels, bytes


def command(*a): return desktop.host() + ["-c", "import sys; from obbytracker.audio import child; child(sys.argv[1:])", *a]


def devices():
    """-> dict(pc=[names], mic=[names], ok)"""
    try:
        r = subprocess.run(command("list"), capture_output=True, cwd=HERE, creationflags=FLAGS, timeout=15)
        return json.loads(r.stdout) if r.returncode == 0 else dict(pc=[], mic=[], ok=False)
    except Exception: return dict(pc=[], mic=[], ok=False)


def child(a):
    import pyaudiowpatch as pa
    p = pa.PyAudio(); api = p.get_host_api_info_by_type(pa.paWASAPI); D = [p.get_device_info_by_index(i) for i in range(p.get_device_count())]
    D = [d for d in D if d["hostApi"] == api["index"] and d["maxInputChannels"] > 0]; loop = " [Loopback]"
    if a[0] == "list":
        print(json.dumps(dict(ok=True, pc=[d["name"].replace(loop, "") for d in D if d.get("isLoopbackDevice")], mic=[d["name"] for d in D if not d.get("isLoopbackDevice")]))); return
    want = json.loads(a[1]); out = sys.stdout.buffer; lock = threading.Lock(); gone = threading.Event(); streams = []
    def pick(kind, name):
        if name in ("", "off"): return None
        L = [d for d in D if bool(d.get("isLoopbackDevice")) == (kind == "pc")]
        if name == "default":
            try: return p.get_default_wasapi_loopback() if kind == "pc" else p.get_device_info_by_index(api["defaultInputDevice"])
            except Exception: return None
        return next((d for d in L if d["name"].replace(loop, "") == name), None)
    for i, kind in enumerate(("pc", "mic")):
        d = pick(kind, want[kind])
        if not d: continue
        rate, ch = int(d["defaultSampleRate"]), int(d["maxInputChannels"])
        def cb(data, n, info, status, i=i, rate=rate, ch=ch):
            try:
                with lock: out.write(HEAD.pack(i, time.time(), rate, ch, len(data)) + data); out.flush()
            except Exception: gone.set()
            return None, pa.paContinue
        try: streams.append(p.open(format=pa.paInt16, channels=ch, rate=rate, input=True, input_device_index=d["index"], frames_per_buffer=rate // 20, stream_callback=cb)); print("open", kind, d["name"], rate, ch, file=sys.stderr, flush=True)
        except Exception as e: print("can't open", kind, d["name"], e, file=sys.stderr, flush=True)
    while not gone.wait(1):                    # a device that was unplugged or switched ends this, and it's started again
        if not streams or not all(s.is_active() for s in streams): break
    os._exit(0)


class Sound:
    KEEP = 150

    def __init__(self, say): self.say = say; self.p = None; self.want = None; self.buf = [collections.deque(), collections.deque()]; self.level = [0, 0]; self.loud = collections.deque(maxlen=1200); self.top = -60.0; self.lock = threading.Lock(); self.wait = 0; self.tries = 0; self.t0 = 0; self.heard = 0; self.quiet = 60

    def tend(self, want):
        """Call every second. want = dict(pc, mic) or None when nothing should be listened to."""
        now = time.time()
        if want and want["pc"] == "off" and want["mic"] == "off": want = None
        if self.p and self.p.poll() is not None:
            why = self.p.stderr.read()[-300:].decode(errors="replace").strip(); self.p = None; self.tries = 0 if now - self.t0 > 60 else self.tries + 1; self.wait = now + min(120, 2 ** self.tries); self.say("sound stopped", why)
        # complete silence for a while usually means the default output was switched (headphones), so look again
        if self.p and want and want["pc"] == "default" and now - max(self.heard, self.t0) > self.quiet: self.close(); self.wait = 0; self.quiet = min(1800, self.quiet * 3)
        if want != self.want: self.close(); self.wait = 0; self.tries = 0; self.quiet = 60
        self.want = want
        if want and not self.p and now >= self.wait:
            self.p = subprocess.Popen(command("run", json.dumps(want)), stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=HERE, creationflags=FLAGS); self.t0 = now
            threading.Thread(target=self.read, args=(self.p,), daemon=True).start()

    def read(self, p):
        while True:
            h = p.stdout.read(HEAD.size)
            if len(h) < HEAD.size: return
            i, t, rate, ch, n = HEAD.unpack(h); b = p.stdout.read(n)
            if len(b) < n: return
            self.put(i, t, rate, ch, b)

    def put(self, i, t, rate, ch, b):
        x = np.frombuffer(b, "<i2")
        if not len(x): return
        a = float(np.sqrt(np.mean(np.square(x.astype(np.float32))))) / 32768; self.level[i] = max(0, min(100, round((20 * np.log10(a + 1e-6) + 60) / 60 * 100)))
        if i == 1:
            db = max(-60.0, float(20 * np.log10(a + 1e-6))); self.loud.append((t, db)); self.top = max(self.top, db)
        if a > 1e-5 and i == 0: self.heard = time.time(); self.quiet = 60
        with self.lock:
            d = self.buf[i]; d.append((t, rate, ch, b))
            while d and d[0][0] < t - self.KEEP: d.popleft()

    def loudest(self):
        """How loud the microphone got since this was last asked, in dB. 0 is as loud as it can get"""
        x, self.top = self.top, -60.0; return round(x, 1)

    def shouted(self, a, b, db):
        """When the microphone was last louder than that between two times, or None. A single click or key press is too short to count"""
        L = [(t, x) for t, x in list(self.loud) if a <= t <= b]; out = None
        for i in range(len(L) - 2):
            if sum(x >= db for _, x in L[i:i + 4]) >= 3 and L[min(i + 3, len(L) - 1)][0] - L[i][0] < .5: out = L[min(i + 3, len(L) - 1)][0]
        return out

    def close(self):
        if self.p:
            try: self.p.kill(); self.p.wait(3)
            except Exception: pass
        self.p = None; self.level = [0, 0]

    def wav(self, i, a, b, path):
        """Everything heard between two times as a stereo file, quiet where nothing came in. -> False if there was nothing"""
        with self.lock: L = [c for c in self.buf[i] if c[0] > a - 1 and c[0] < b + 1]
        if not L: return False
        rate = L[-1][1]; out = np.zeros((int((b - a) * rate), 2), np.int16); end = None; hit = False
        for t, r, ch, data in L:
            if r != rate: end = None; continue
            x = np.frombuffer(data, "<i2").reshape(-1, ch); x = np.repeat(x, 2, 1) if ch == 1 else x[:, :2]
            s = int((t - a) * rate) - len(x)
            # pieces belong right after each other. Only a real gap or drift moves them
            if end is not None and abs(s - end) < rate * .12: s = end
            end = s + len(x); c, d = max(0, s), min(len(out), end)
            if d > c: out[c:d] = x[c - s:d - s]; hit = True
        if not hit: return False
        with wave.open(path, "wb") as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate); w.writeframes(out.tobytes())
        return True
