"""Reads what you did from a small copy of the video: which keys were down (from the game's key display)
and how the camera turned. Only used after the fact, never while the game needs the PC."""
import cv2, numpy as np, os, re, subprocess
from .store import ffmpeg, FLAGS
from .vision import patch, ctt_keys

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


def size(src):
    """How big the pictures in a video are when they're 360 high"""
    r = subprocess.run([ffmpeg(), "-hide_banner", "-nostdin"] + (["-f", "concat", "-safe", "0"] if str(src).endswith(".txt") else []) + ["-i", str(src)], capture_output=True, text=True, errors="replace", creationflags=FLAGS).stderr
    m = re.search(r"Video:.*?[ ,](\d{2,5})x(\d{2,5})", r); w = round(int(m[1]) * H / int(m[2])) if m else W
    return W if abs(w - W) < 6 else w


def world(f):
    """The 640x360 middle, black at the sides if the screen is narrower than that"""
    d = f.shape[1] - W
    return f if not d else f[:, d // 2:d // 2 + W] if d > 0 else cv2.copyMakeBorder(f, 0, 0, -d // 2, -d - -d // 2, cv2.BORDER_CONSTANT)


def ctt_light(f, k=1):
    """The same for the key display of Community Top Towers, which has no arrows"""
    g = np.zeros((H, 140), np.uint8); g[260:] = patch(f, k, 0, H - 100 * k, 140, 100).min(axis=2) if k != 1 else f[260:, :140].min(axis=2)
    return [255. if x else 0. if x is None else 205. for x in ctt_keys(g, 3)] + [205.] * 2


def key_light(f, k=1):
    """How bright the letter on each key is. Pressed keys have pure white letters, the others grey. k: how big the game's buttons are"""
    if k != 1: g = np.zeros((H, 140), np.uint8); g[270:] = patch(f, k, 0, H - 90 * k, 140, 90).min(axis=2)
    else: g = f.min(axis=2)
    out = []
    for a, b, e, d in TILES:
        t = g[b // 3 + 1:d // 3, a // 3 + 1:e // 3].ravel(); n = 9 if e - a < 100 else 7
        out.append(np.partition(t, -n)[-n:].mean())
    return out


REST = np.array([210, 209, 209, 209, 200, 205, 206, 207, 207], np.float32)       # how bright they are when nothing is pressed


def even(K):
    """Smaller or bigger letters come out darker or lighter. Evens that out, so a pressed key is as bright as on the screen all of this was made on"""
    if len(K) < 30: return K
    low = np.percentile(K, 15, axis=0)
    if low.min() < 90: return K                      # there's no key display
    r = REST / low; m = np.median(r); r = np.where(r < m * .9, m, r)      # one that was held down the whole time
    return np.minimum(255, K * r).astype(np.float32)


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


def read(src, start=None, length=None, fps=60, pause=None, progress=lambda f: None, ui=1, game="tea"):
    """-> dict(fps, keys[n,9] brightness, turn[n,4] at 30 a second)"""
    global _clahe
    if _clahe is None: _clahe = cv2.createCLAHE(3, (4, 4))
    w = size(src); pre = ["-f", "concat", "-safe", "0"] if str(src).endswith(".txt") else []
    cut = (["-ss", f"{start:.3f}"] if start else []); dur = ["-t", f"{length:.3f}"] if length else []
    p = subprocess.Popen([ffmpeg(), "-v", "error", "-nostdin", "-threads", "1" if pause else "0"] + cut + pre + ["-i", str(src)] + dur + ["-an", "-vf", f"fps={fps},scale={w}:{H}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=FLAGS)
    K, T, prev, n, step = [], [], None, 0, max(1, fps // 30)
    try:
        while True:
            b = p.stdout.read(w * H * 3)
            if len(b) < w * H * 3: break
            f = np.frombuffer(b, np.uint8).reshape(H, w, 3); K.append((ctt_light if game == "ctt" else key_light)(f, ui)); f = world(f)
            if n % step == 0:
                g = _clahe.apply(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)); T.append(turn(prev, g) if prev is not None else (0, 0, 0, 0)); prev = g
                if pause: pause()
            n += 1
            if n % 300 == 0: progress(n / fps)
    finally: p.kill(); p.wait()
    return dict(fps=fps, keys=(np.float32(K) if ui == 1 or not K or game == "ctt" else even(np.float32(K))).reshape(-1, 9), turn=np.float32(T).reshape(-1, 4))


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


X0, X1, Y0, Y1 = 200, 440, 60, 300
_yy, _xx = np.mgrid[Y0:Y1, X0:X1]; _r = np.hypot(_xx - W // 2, _yy - H // 2); MID, AROUND = _r < 48, (_r > 72) & (_r < 118); COLORS = 7 * 14 * 14


def colors(f):
    """The middle of the picture as color numbers"""
    q = cv2.cvtColor(cv2.GaussianBlur(f[Y0:Y1, X0:X1], (3, 3), 0), cv2.COLOR_BGR2Lab).astype(np.int32)
    return q[..., 0] // 37 * 196 + np.clip((q[..., 1] - 58) // 10, 0, 13) * 14 + np.clip((q[..., 2] - 58) // 10, 0, 13)


def tumbling(C):
    """C: about two seconds as color numbers. Whatever your avatar looks like: while you're thrown, the camera keeps you in the middle and everything
    around you goes by. So the colors that stay in the middle and aren't around it are you. Then: does that shape turn wildly and keep its size?"""
    a = np.array([np.bincount(c[MID], minlength=COLORS) for c in C]); b = np.array([np.bincount(c[AROUND], minlength=COLORS) for c in C])
    A = a.sum(0) / MID.sum() / len(C); you = (A > .0035) & (A > 5 * b.sum(0) / AROUND.sum() / len(C) + .0005) & ((a > 6).mean(0) > .6)
    if not you.any(): return False
    V = []
    for i, c in enumerate(C):
        n, lb, st, ce = cv2.connectedComponentsWithStats(cv2.morphologyEx(you[c].astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)))
        k = max((k for k in range(1, n) if st[k, 4] >= 90 and np.hypot(ce[k][0] + X0 - W / 2, ce[k][1] + Y0 - H / 2) < 45), key=lambda k: st[k, 4], default=None)
        if k is None: continue
        x, y, w, h, n = st[k]
        if n > 4500 or x < 2 or y < 2 or x + w > X1 - X0 - 2 or y + h > Y1 - Y0 - 2: continue
        py, px = np.nonzero(lb == k); e, v = np.linalg.eigh(np.cov(px, py)); V.append((i, n, float(np.degrees(np.arctan2(v[1, 1], v[0, 1])) % 180), float(np.sqrt(e[1] / max(1e-3, e[0])))))
    if len(V) < 20: return False
    d = [abs((q[2] - p[2] + 90) % 180 - 90) for p, q in zip(V, V[1:]) if q[0] - p[0] <= 2]
    return bool(d and np.mean(np.array(d) > 25) >= .72 and np.std(np.log([v[1] for v in V])) < .55 and np.median([v[3] for v in V]) > 1.25)


def flung(src, start, length=6.5, flags=None):
    """Did the character tumble for about two seconds after a fall?"""
    w = size(src)
    p = subprocess.Popen([ffmpeg(), "-v", "error", "-nostdin", "-threads", "1", "-ss", f"{max(0, start):.2f}", "-t", f"{length:.2f}", "-i", str(src), "-an", "-vf", f"fps={SPIN},scale={w}:{H}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=FLAGS if flags is None else flags)
    B, C = [], []
    try:
        while True:
            b = p.stdout.read(w * H * 3)
            if len(b) < w * H * 3: break
            f = world(np.frombuffer(b, np.uint8).reshape(H, w, 3)); B.append(body(f)); C = (C + [colors(f)])[-TUMBLE:]
            if len(C) == TUMBLE and len(B) % 4 == 0 and tumbling(C): return True
            v = [(i, x) for i, x in enumerate(B[-TUMBLE:]) if x]
            if len(v) < 20: continue
            d = [abs((y[1] - x[1] + 90) % 180 - 90) for (i, x), (j, y) in zip(v, v[1:]) if j - i <= 2]; share = [x[2] for _, x in v]
            if d and np.mean(np.array(d) > 25) >= .78 and np.std(np.log([x[0] for _, x in v])) < .5 and np.std(share) < .13 and np.mean(share) > .08: return True
        return False
    finally: p.kill(); p.wait()
