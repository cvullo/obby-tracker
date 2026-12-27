"""Which towers you've beaten, read from your public Roblox badges. It only asks Roblox's public pages about a username.
It never signs in, and never touches your password, cookies or the game."""
import json, os, re, threading, time, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "towers.json"), encoding="utf8") as _f: GAME = json.load(_f)
key = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())
HAVE = [t for t in GAME["towers"] if not t.get("nobadge")]
TEA = {key(t["name"]): t for t in GAME["towers"]}
def all_jump(name): return str((TEA.get(key(name)) or {}).get("badge", "")).startswith("AJ - ")       # this tower's badge is for doing it in all jump mode, so it says nothing about a real run
WAITS = (4, 8, 15, 30, 60, 120, 180)          # seconds between looks for a new badge after a run


class Unavailable(Exception): pass


def ask(url, body=None):
    q = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "ObbyTracker"})
    for wait in (3, 20, 45, None):
        try:
            with urllib.request.urlopen(q, timeout=12) as r: return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503) and wait: time.sleep(wait); continue
            raise Unavailable("Roblox is busy, it will carry on by itself in a minute." if e.code == 429 else f"Roblox answered with error {e.code}.")
        except (OSError, ValueError) as e: raise Unavailable("Roblox couldn't be reached. Check your internet.")


class Badges:
    def __init__(self, root, say=print, won=lambda name, since: None):
        self.path = os.path.join(root, "badges.json"); self.say, self.won = say, won; self.lock = threading.Lock(); self.version = 0; self.busy = None; self.wake = threading.Event(); self.stop = False
        self.d = dict(user="", uid=None, shown="", ids={}, own={}, got={}, at=0, state="new", note="")
        try:
            with open(self.path, encoding="utf8") as f: self.d.update(json.load(f))
        except (OSError, ValueError): pass

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf8") as f: json.dump(self.d, f)
        os.replace(tmp, self.path); self.version += 1

    def info(self):
        d = self.d; return dict(face=bool(d["uid"]) and d.get("face") == d["uid"], uid=d["uid"], user=d["user"], shown=d["shown"], own=[n for n, v in d["own"].items() if v], got=d["got"], at=d["at"], state=d["state"], note=d["note"], busy=self.busy, known=len(d["own"]), checked=list(d["own"]))

    def owns(self, name): return self.d["own"].get(name)        # True, False, or None when it isn't known

    def set_user(self, name):
        name = str(name).strip().lstrip("@")[:40]
        if not re.fullmatch(r"\w{3,20}", name): raise ValueError("That isn't a Roblox username. Use the name after the @, not the display name.")
        with self.lock: self.d.update(user=name, uid=None, shown="", own={}, got={}, at=0, state="new", note=""); self.save()
        self.wake.set()

    def ready(self):
        """Finds the account and the badge list, and makes sure the inventory can be seen"""
        d = self.d
        if not d["uid"]:
            x = ask("https://users.roblox.com/v1/usernames/users", dict(usernames=[d["user"]], excludeBannedUsers=False)).get("data")
            if not x: d.update(state="nouser", note=""); return False
            d.update(uid=x[0]["id"], user=x[0]["name"], shown=x[0].get("displayName") or "")
        if any(t["name"] not in d["ids"] for t in HAVE) and time.time() - d.get("listed", 0) > 3600 or not d["ids"]:
            new = {}
            for g, u in (("tea", GAME["universe"]), ("ctt", GAME["ctt"]["universe"])):
                ids, cur = {}, ""
                for _ in range(20):
                    j = ask(f"https://badges.roblox.com/v1/universes/{u}/badges?limit=100&sortOrder=Asc" + (f"&cursor={urllib.parse.quote(cur)}" if cur else ""))
                    ids.update({key(b["name"]): b["id"] for b in j["data"]}); cur = j.get("nextPageCursor")
                    if not cur: break
                new.update({t["name"]: ids[key(t.get("badge", t["name"]))] for t in HAVE if t.get("game", "tea") == g and key(t.get("badge", t["name"])) in ids})
            d["ids"] = new
            d["listed"] = time.time(); d["own"] = {n: v for n, v in d["own"].items() if n in d["ids"]}
        self.picture()
        if not ask(f"https://inventory.roblox.com/v1/users/{d['uid']}/can-view-inventory").get("canView"): d.update(state="off", note=""); return False
        return True

    def picture(self):
        """Your avatar's face for the profile page, once a day"""
        d = self.d; p = os.path.join(os.path.dirname(self.path), "avatar.png")
        if d.get("face") == d["uid"] and os.path.exists(p) and time.time() - os.path.getmtime(p) < 86400: return
        try:
            u = ask(f"https://thumbnails.roblox.com/v1/users/avatar-headshot?userIds={d['uid']}&size=150x150&format=Png&isCircular=false")["data"][0]["imageUrl"]
            if not re.match(r"https://[\w.-]+\.rbxcdn\.com/", u): return
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "ObbyTracker"}), timeout=12) as r: x = r.read(2000000)
            with open(p, "wb") as f: f.write(x)
            d["face"] = d["uid"]
        except (Unavailable, OSError, ValueError, KeyError, IndexError, TypeError): pass

    def check(self, names=None, tell=True):
        """Asks about these towers, or every one. -> names that are new. Raises Unavailable if Roblox can't be asked"""
        with self.lock:
            d = self.d
            if not d["user"]: d["state"] = "nouser"; return []
            full = names is None; self.busy = 0.0 if full else self.busy; self.version += full; new = []; since = d["at"]
            try:
                if not self.ready(): return []
                # the ones never asked about first, hardest first. A badge you have stays yours, so those aren't asked again
                todo = [n for n in names if n in d["ids"]] if names else sorted((n for n in d["ids"] if not d["own"].get(n)), key=lambda n: (n in d["own"], -TEA[key(n)]["d"]))
                d["state"] = "ok"; have = len(d["ids"]) - len(todo); i = 0
                for i, n in enumerate(todo):
                    v = ask(f"https://inventory.roblox.com/v1/users/{d['uid']}/items/Badge/{d['ids'][n]}/is-owned") is True
                    if v and d["own"].get(n) is False: new.append(n); d["got"][n] = time.time()
                    d["own"][n] = v
                    if full: self.busy = (have + i + 1) / len(d["ids"]); self.version += i % 5 == 4; time.sleep(.55)
                d.update(state="ok", note="")
                if full: d["at"] = time.time()
            except Unavailable as e: d["note"] = str(e); raise
            finally: self.busy = None; self.save()
        for n in new:
            self.say("new badge", n)
            if tell and not all_jump(n): self.won(n, since)
        return new

    def loop(self, mine=lambda: []):
        """mine() = towers being tracked. Those are asked about right away, the whole list only every six hours"""
        try:
            n = [x for x in mine() if self.owns(x) is False]
            if n: self.check(n)
        except Exception as e: self.say("badges:", e)
        while not self.stop:
            wait = 600
            if self.d["user"] and (time.time() - self.d["at"] > 6 * 3600 or any(t["name"] not in self.d["ids"] for t in HAVE) and time.time() - self.d.get("listed", 0) > 3600) and self.d["state"] != "nouser" or self.wake.is_set():
                self.wake.clear()
                try: self.check(); self.say("badges", self.d["state"], sum(map(bool, self.d["own"].values())), "of", len(self.d["own"]))
                except Unavailable as e: self.say("badges:", e); wait = 60
                except Exception as e: self.say("badges:", type(e).__name__, e)
            self.wake.wait(wait)

    def watch(self, name, done):
        """After a run: did the badge for this tower just come in? done(True/False/None), None if it can't be told"""
        if all_jump(name) or self.owns(name) is not False: return done(None)
        def go():
            ok = False
            for w in WAITS:
                time.sleep(w)
                try:
                    if self.check([name], False): return done(True)
                    if self.owns(name): return done(True)
                    ok = self.d["state"] == "ok"
                except Unavailable: ok = False
            done(False if ok else None)
        threading.Thread(target=go, daemon=True).start()
