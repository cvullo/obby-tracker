"""Which of the climbing keys are down, for people who play without the game's key display. Windows is asked, not Roblox, the way a key overlay does it.
Only these nine keys, only while Roblox is the window you're in, and nothing leaves the PC."""
import collections, os, threading, time
import numpy as np

EXT = ".keys.npz"; HZ = 60; KEEP = 2 * 3600 * HZ; LAG = .04        # the screen shows a press about this much later
CODES = (0x57, 0x41, 0x53, 0x44, 0x46, 0x10, 0x20, 0x25, 0x27)      # W A S D F shift space left right, in the order of guess.py


class Keys:
    def __init__(self, on, ask=None):
        """on(): whether to look right now. ask(code): whether that key is down"""
        if ask is None:
            import ctypes
            f = ctypes.windll.user32.GetAsyncKeyState; f.argtypes = [ctypes.c_int]; f.restype = ctypes.c_short; ask = lambda c: f(c) < 0
        self.on, self.ask = on, ask; self.q = collections.deque(maxlen=KEEP); self.stop = False
        threading.Thread(target=self.watch, daemon=True).start()

    def watch(self):
        n = time.perf_counter()
        while not self.stop:
            if not self.on(): time.sleep(.2); n = time.perf_counter(); continue
            v = 0
            for i, c in enumerate(CODES): v |= bool(self.ask(c)) << i
            self.q.append((time.time(), v)); n = max(n + 1 / HZ, time.perf_counter() - .1); time.sleep(max(0, n - time.perf_counter()))

    def part(self, a, b):
        out = []
        for x in reversed(self.q.copy()):
            if x[0] < a: break
            if x[0] <= b: out.append(x)
        return out[::-1]

    def save(self, src, a, b):
        """Next to the small video of the same moments"""
        x = self.part(a - 1, b + 1)
        if len(x) > 30: np.savez_compressed(str(src) + EXT, t=np.array([t for t, _ in x]), v=np.array([v for _, v in x], np.uint16))

    def moving(self, t):
        """Was W, A, S, D or space down around then? None if it wasn't looking"""
        x = self.part(t - .3, t + .1); return any(v & 0b1001111 for _, v in x) if x else None


def load(path, t0, n, fps):
    """-> n rows of the nine keys from t0 on, or None if there's nothing for (most of) that time"""
    try:
        with np.load(path) as z: t, v = z["t"] + LAG, z["v"]
    except (OSError, ValueError, KeyError): return None
    w = t0 + np.arange(n) / fps; i = np.searchsorted(t, w, "right") - 1; ok = (i >= 0) & (w - t[np.maximum(i, 0)] < .25)
    if ok.mean() < .8: return None
    x = np.where(ok, v[np.maximum(i, 0)], 0); return (x[:, None] >> np.arange(9) & 1).astype(bool)
