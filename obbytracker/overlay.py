"""The small card on top of the game with your latest fail, or what the tracker is doing. It's its own window, clicks go straight through it, and it's only
redrawn when there's something new. It asks the tracker what to show and never touches Roblox."""
import json, os, sys, time, urllib.request

WIN = sys.platform == "win32"
BG0, INK0, DIM0, LINE0 = "#12151f", "#eef1fb", "#a3abc9", "#38406a"


def main(port, boot):
    import tkinter as tk
    base = f"http://127.0.0.1:{port}/api/overlay"; u = None
    if WIN:
        import ctypes
        from ctypes import wintypes as w
        u = ctypes.windll.user32
        try: ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception: pass
        u.GetParent.restype = w.HWND; u.GetParent.argtypes = [w.HWND]; u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
        u.SetWindowPos.argtypes = [w.HWND, w.HWND] + [ctypes.c_int] * 4 + [w.UINT]; u.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]; u.SetWindowLongW.argtypes = [w.HWND, ctypes.c_int, w.LONG]
    fonts = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scenes")          # the game's own lettering, only for this window
    if WIN:
        for x in ("ubuntu.ttf", "ubuntub.ttf"): ctypes.windll.gdi32.AddFontResourceExW(ctypes.c_wchar_p(os.path.join(fonts, x)), 0x10, 0)
    r = tk.Tk(); r.withdraw(); r.title("Obby Tracker overlay"); r.overrideredirect(True); r.configure(bg=BG0); r.attributes("-topmost", True)
    c = tk.Canvas(r, bg=BG0, highlightthickness=0, bd=0); c.pack()
    from tkinter import font as tkf; face = "Ubuntu" if "Ubuntu" in tkf.families(r) else None
    st = dict(sig=None, shown=False, move=None, miss=0, drag=None, hwnd=None, told=False)

    def send(path, b):
        q = urllib.request.Request(base + path, json.dumps(b).encode(), {"X-Obby": "1"})
        try: urllib.request.urlopen(q, timeout=2).read()
        except OSError: pass

    def hwnd():
        if WIN and not st["hwnd"]: r.update_idletasks(); st["hwnd"] = u.GetParent(r.winfo_id()) or r.winfo_id()
        return st["hwnd"]

    def style(move):
        """Clicks go through it, except while you're moving it. It never takes the keyboard from the game."""
        if not WIN: return
        h = hwnd(); s = u.GetWindowLongW(h, -20) | 0x80000 | 0x80 | 0x8000000
        u.SetWindowLongW(h, -20, s & ~0x20 if move else s | 0x20)
        try: ctypes.windll.dwmapi.DwmSetWindowAttribute(w.HWND(h), 33, ctypes.byref(ctypes.c_int(2)), 4)      # round corners
        except Exception: pass

    def area():
        if WIN: return tuple(u.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        return 0, 0, r.winfo_screenwidth(), r.winfo_screenheight()

    def show(on):
        if on == st["shown"]: return
        st["shown"] = on
        if on:
            if WIN: r.deiconify(); u.SetWindowPos(hwnd(), w.HWND(-1), 0, 0, 0, 0, 0x53)
            else: r.deiconify()
        else: r.withdraw()

    def draw(j):
        k = {"s": .85, "m": 1.0, "l": 1.3}.get(j["size"], 1.0) * (max(1.0, r.winfo_screenheight() / 1080)); px = lambda v: int(round(v * k)); f = j["fail"]
        font = lambda n, b=False, num=False: (face or ("Bahnschrift" if num else "Segoe UI"), -px(n), "bold" if b else "normal")
        BG, LINE, INK, DIM = j.get("look") or (BG0, LINE0, INK0, DIM0); edge = 4 if j.get("look") else 1; r.configure(bg=BG); c.configure(bg=BG)
        c.delete("all"); x = px(14); W = px(120)
        def text(x, y, t, col, fo, a="nw"):
            i = c.create_text(x, y, text=t, fill=col, font=fo, anchor=a); return c.bbox(i)[2]
        if j.get("card"):
            a, b, tone, *more = j["card"]; tone = dict(good="#4ade80", mid="#ffb938", bad="#ff7b7b").get(tone, DIM)
            c.create_oval(px(13), px(15), px(22), px(24), fill=tone, width=0); W = max(W, text(px(31), px(9), a, INK, font(16, True)), text(px(31), px(31), b, DIM, font(13))); H = px(58)
            for t in more: W = max(W, text(px(31), H - px(9), t, INK, font(13))); H += px(17)
        elif f:
            c.create_rectangle(px(10), px(12), px(66), px(50), fill=f["col"], width=0); text(px(38), px(31), str(f["w"]), f["ink"], font(24, True, True), "center")
            x = px(78); e = text(x, px(9), f["floor"], f["fcol"], font(16, True)); W = max(W, text(e, px(9), f["spot"], INK, font(16, True)))
            W = max(W, text(x, px(31), f["what"], DIM, font(13))); H = px(62)
            for t, col in ((f["why"], INK), (j.get("run"), DIM), (j.get("up") or f.get("fluke"), "#7fe3a1")):
                if t: W = max(W, text(px(10), H - px(6), t, col, font(13))); H += px(19)
        else: W = max(W, text(x, px(12), "No fails yet", INK, font(15, True))); H = px(44)
        W += px(14)
        if j["move"]: W = max(W, text(px(10), H - px(2), "Drag me where you want, then press Done", "#ffb938", font(12, True)) + px(12)); H += px(20)
        c.create_rectangle(edge // 2, edge // 2, W - 1 - edge // 2, H - 1 - edge // 2, outline="#ffb938" if j["move"] else LINE, width=edge); c.configure(width=W, height=H)
        X, Y, AW, AH = area(); x, y = j["x"], j["y"]
        if x is None: x, y = r.winfo_screenwidth() - W - px(24), int(r.winfo_screenheight() * .42)
        r.geometry(f"{W}x{H}+{int(min(max(x, X), X + AW - W))}+{int(min(max(y, Y), Y + AH - H))}"); r.attributes("-alpha", j["alpha"])

    def down(e):
        if st["move"]: st["drag"] = (e.x_root - r.winfo_x(), e.y_root - r.winfo_y())
    def drag(e):
        if st["drag"]: r.geometry(f"+{e.x_root - st['drag'][0]}+{e.y_root - st['drag'][1]}")
    def up(e):
        if st["drag"]: st["drag"] = None; send("/at", dict(x=r.winfo_x(), y=r.winfo_y()))
    c.bind("<Button-1>", down); c.bind("<B1-Motion>", drag); c.bind("<ButtonRelease-1>", up)

    def tick():
        try:
            with urllib.request.urlopen(base, timeout=2) as q: j = json.loads(q.read())
            st["miss"] = 0
            if j["boot"] != boot or not j["on"]: return r.destroy()
            if st["drag"] is None:
                if st["move"] != j["move"]: st["move"] = j["move"]; style(j["move"])
                if j["show"] or j["move"]:                            # drawn only while it can be seen
                    sig = json.dumps([j[k] for k in ("fail", "card", "up", "run", "size", "alpha", "x", "y", "move", "look")])
                    if sig != st["sig"]: st["sig"] = sig; draw(j); r.update_idletasks()
                show(j["show"] or j["move"])
            if not st["told"]: st["told"] = True; send("/hello", dict(screen=[r.winfo_screenwidth(), r.winfo_screenheight()], area=area(), window=bool(hwnd() or not WIN)))
        except (OSError, ValueError):
            st["miss"] += 1
            if st["miss"] > 1: show(False)            # the tracker is gone or stuck, so what the card says may not be true any more
            if st["miss"] > 4: return r.destroy()
        r.after(120 if st["move"] else 500, tick)
    tick(); r.mainloop()


if __name__ == "__main__": main(int(sys.argv[1]), sys.argv[2])
