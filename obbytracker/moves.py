"""Reads what you did from a small copy of the video: which keys were down (from the game's key display)
and how the camera turned. Only used after the fact, never while the game needs the PC."""
import cv2, numpy as np, os, subprocess
from .store import ffmpeg, FLAGS

W, H = 640, 360
KEYS = ("W", "A", "S", "D", "Flip", "Shift", "Space", "Left", "Right")
# key tiles on a 1920x1080 picture
TILES = ((90, 848, 150, 908), (12, 930, 72, 988), (90, 930, 150, 988), (168, 930, 228, 988), (246, 930, 308, 988),
         (12, 1008, 70, 1066), (90, 1008, 228, 1066), (246, 1008, 308, 1066), (325, 1008, 388, 1066))
F = (H / 2) / np.tan(np.radians(35))
CAM = np.array([[F, 0, W / 2], [0, F, H / 2], [0, 0, 1.]])
_mask = np.zeros((H, W), np.uint8); _mask[22:330, 80:560] = 255
cv2.ellipse(_mask, (W // 2, H // 2 + 8), (62, 62), 0, 0, 360, 0, -1)      # your own character isn't scenery
_clahe = None


def key_light(f):
    """How bright the letter on each key is. Pressed keys have pure white letters, the others grey."""
    g = f.min(axis=2); out = []
    for a, b, e, d in TILES:
        t = g[b // 3 + 1:d // 3, a // 3 + 1:e // 3].ravel(); n = 9 if e - a < 100 else 7
        out.append(np.partition(t, -n)[-n:].mean())
    return out


def turn(p, g):
    """Real 3-D camera turn between two pictures in degrees, so walls sliding past don't count as turning."""
    pt = cv2.goodFeaturesToTrack(p, 150, .01, 9, mask=_mask)
    if pt is None or len(pt) < 14: return 0, 0, 0, 0
    crit = (3, 10, .03)
    q, s, _ = cv2.calcOpticalFlowPyrLK(p, g, pt, None, winSize=(15, 15), maxLevel=4, criteria=crit)
    b, s2, _ = cv2.calcOpticalFlowPyrLK(g, p, q, None, winSize=(15, 15), maxLevel=4, criteria=crit)
    ok = (s.ravel() == 1) & (s2.ravel() == 1) & (np.abs(b - pt).reshape(-1, 2).max(1) < .7)
    a, q = pt.reshape(-1, 2)[ok], q.reshape(-1, 2)[ok]
    if len(a) < 14: return 0, 0, 0, 0
    if np.median(np.linalg.norm(a - q, axis=1)) < .15: return 0, 0, 0, 1
    E, m = cv2.findEssentialMat(a, q, CAM, cv2.RANSAC, .99, .6)
    if E is None or E.shape != (3, 3): return 0, 0, 0, 0
    R1, R2, _ = cv2.decomposeEssentialMat(E)
    v = np.degrees(min((cv2.Rodrigues(R)[0].ravel() for R in (R1, R2)), key=np.linalg.norm))
    return (*v, float(m.mean())) if np.linalg.norm(v) < 40 else (0, 0, 0, 0)


def read(src, start=None, length=None, fps=60, pause=None, progress=lambda f: None):
    """-> dict(fps, keys[n,9] brightness, turn[n,4] at 30 a second)"""
    global _clahe
    if _clahe is None: _clahe = cv2.createCLAHE(3, (4, 4))
    pre = ["-f", "concat", "-safe", "0"] if str(src).endswith(".txt") else []
    cut = (["-ss", f"{start:.3f}"] if start else []); dur = ["-t", f"{length:.3f}"] if length else []
    p = subprocess.Popen([ffmpeg(), "-v", "error", "-nostdin", "-threads", "1" if pause else "0"] + cut + pre + ["-i", str(src)] + dur + ["-an", "-vf", f"fps={fps},scale={W}:{H}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=FLAGS)
    K, T, prev, n, step = [], [], None, 0, max(1, fps // 30)
    try:
        while True:
            b = p.stdout.read(W * H * 3)
            if len(b) < W * H * 3: break
            f = np.frombuffer(b, np.uint8).reshape(H, W, 3); K.append(key_light(f))
            if n % step == 0:
                g = _clahe.apply(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)); T.append(turn(prev, g) if prev is not None else (0, 0, 0, 0)); prev = g
                if pause: pause()
            n += 1
            if n % 300 == 0: progress(n / fps)
    finally: p.kill(); p.wait()
    return dict(fps=fps, keys=np.float32(K).reshape(-1, 9), turn=np.float32(T).reshape(-1, 4))


# -- being flung. Normally you fall upright, seen from above. When the game throws you, your whole body tumbles: it's small and turns wildly from picture to picture
SPIN, TUMBLE = 15, 27


def body(f):
    """Your character in a 640x360 picture -> (size, angle, share of it that's the blue shirt) or None"""
    h = cv2.cvtColor(f, cv2.COLOR_BGR2HSV); H_, S_, V_ = h[..., 0], h[..., 1], h[..., 2]
    blue = (H_ > 112) & (H_ < 128) & (S_ > 190) & (V_ > 95); m = (blue | (S_ < 70) & (V_ > 120)).astype(np.uint8); m[:26] = 0; m[:, :95] = 0; m[290:] = 0; m[:, 545:] = 0
    n, lb, st, c = cv2.connectedComponentsWithStats(cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))); best = None
    for i in range(1, n):
        a = int(st[i, 4])
        if a < 90 or a > 4500 or abs(c[i][0] - 320) > 90 or abs(c[i][1] - 180) > 80 or best and a <= best[0]: continue
        x0, y0, w, h_ = st[i, :4]; p = lb[y0:y0 + h_, x0:x0 + w] == i; b = int((blue[y0:y0 + h_, x0:x0 + w] & p).sum()) / a
        if b < .03: continue
        y, x = np.nonzero(p); _, v = np.linalg.eigh(np.cov(x, y)); best = (a, float(np.degrees(np.arctan2(v[1, 1], v[0, 1])) % 180), b)
    return best


def flung(src, start, length=6.5, flags=None):
    """Did the character tumble for about two seconds after a fall?"""
    p = subprocess.Popen([ffmpeg(), "-v", "error", "-nostdin", "-threads", "1", "-ss", f"{max(0, start):.2f}", "-t", f"{length:.2f}", "-i", str(src), "-an", "-vf", f"fps={SPIN},scale={W}:{H}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=FLAGS if flags is None else flags)
    B = []
    try:
        while True:
            b = p.stdout.read(W * H * 3)
            if len(b) < W * H * 3: break
            B.append(body(np.frombuffer(b, np.uint8).reshape(H, W, 3))); v = [(i, x) for i, x in enumerate(B[-TUMBLE:]) if x]
            if len(v) < 20: continue
            d = [abs((y[1] - x[1] + 90) % 180 - 90) for (i, x), (j, y) in zip(v, v[1:]) if j - i <= 2]; share = [x[2] for _, x in v]
            if d and np.mean(np.array(d) > 25) >= .78 and np.std(np.log([x[0] for _, x in v])) < .5 and np.std(share) < .13 and np.mean(share) > .08: return True
        return False
    finally: p.kill(); p.wait()
