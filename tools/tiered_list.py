"""Makes obbytracker/tiered.json: the TTO top 100 (rated for 60 FPS) and every tiered on Obby Ranks that isn't on it.

Obby Ranks rates tiereds on the tower scale. The obbies that are on both lists show which tower rating goes with which tier, so the rest
get their tier from that. TTO's own tier always wins. Run it again after changing the lists in tools/tiered/."""
import json, os, re
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); D = os.path.join(HERE, "tiered")
SUB = {"Baseline": (0, 0), "Bottom": (1, 11), "Bottom-Low": (12, 22), "Low": (23, 33), "Low-Mid": (34, 44), "Mid": (45, 55), "Mid-High": (56, 66), "High": (67, 77), "High-Peak": (78, 88), "Peak": (89, 99)}
key = lambda s: re.sub(r"[^a-z0-9а-яёа-џͰ-Ͽऀ-ॿ=]", "", s.lower().replace("ō", "o"))
# the same obby under another name
SAME = {"cosmicsoup": "Cosmic Soot", "folhardcore": "Fol (Hardcore)", "theconqueringhardcore": "The Conquering (Hardcore)", "requiemhardcore": "Requiem (Hardcore)", "28": '"28"', "tovhcside": "ToVH: C-Side"}


def lists():
    """-> (TTO from hardest down [dict(rank, tier, sub, name, by, place)], Obby Ranks [(name, fps, plus, rating)])"""
    T, tier, sub = [], None, None
    for l in open(os.path.join(D, "tto.txt"), encoding="utf8").read().splitlines():
        if not l.strip(): continue
        if l.startswith("#"): tier, sub = l[1:].split(None, 1); tier = int(tier); continue
        name, by, place = (l.split("|") + ["", ""])[:3]; T.append(dict(rank=len(T) + 1, tier=tier, sub=sub, name=name.strip(), by=by.strip(), place=int(place or 0)))
    R = []
    for l in open(os.path.join(D, "obbyranks.txt"), encoding="utf8").read().splitlines():
        if not l.strip(): continue
        name, fps, d = l.split("|"); R.append((name.strip(), int(fps.rstrip("+")), fps.endswith("+"), float(d)))
    return T, R


def falling(v):
    """Closest list of numbers that never goes up again"""
    out = []
    for x in v:
        out.append([x, 1])
        while len(out) > 1 and out[-2][0] < out[-1][0]: b, n = out.pop(); a, m = out.pop(); out.append([(a * m + b * n) / (m + n), m + n])
    return [a for a, n in out for _ in range(n)]


def main():
    T, R = lists(); names = {}
    for x in T:
        for n in (x["name"], re.sub(r" \(.*\)$", "", x["name"]) if "(" in x["name"] and not x["name"].endswith("(Hardcore)") else x["name"]): names.setdefault(key(n), x)
    official = lambda n: names.get(key(SAME.get(key(n), n)))
    for n, fps, plus, d in R:
        x = official(n)
        if x and fps == 60: x["d"] = d
    known = [(x["rank"], x["d"]) for x in T if "d" in x]; rk, dv = [a for a, _ in known], falling([b for _, b in known])
    for x in T: x["v"] = float(np.interp(x["rank"], rk, dv))
    # where one sub difficulty ends and the next begins, on the tower scale
    knots = [(13.60, 18.28)]
    for a, b in zip(T, T[1:]):
        if (a["tier"], a["sub"]) != (b["tier"], b["sub"]):
            lo, hi = a["tier"] + (SUB[a["sub"]][0] - .5) / 100, b["tier"] + (SUB[b["sub"]][1] + .5) / 100; v = (a["v"] + b["v"]) / 2
            knots += [(v + .002, lo), (v - .002, hi)] if lo - hi < .02 else [(b["v"], hi)]      # nothing on the list in between: a straight line
    knots = [k for k in knots if k[0] >= 8.7]; low = min(knots); K = sorted(knots + [(low[0] - 1.2, low[1] - 1.1), (.5, 1.)]); P, Q = [k[0] for k in K], list(np.maximum.accumulate([k[1] for k in K]))
    # (nothing is known about the easy end, so tier 1 is simply put at the bottom)
    to_tier = lambda d: float(np.interp(d, P, Q)) if d <= P[-1] else Q[-1] + (d - P[-1]) * 1.3
    out = []; done = set()
    for x in T:
        if x["rank"] > 100: continue
        a, b = (x["tier"] + s / 100 for s in SUB[x["sub"]]); same = [y for y in T if (y["tier"], y["sub"]) == (x["tier"], x["sub"])]
        t = min(b, max(a, to_tier(x["v"])))
        out.append(dict(name=x["name"], by=x["by"], place=x["place"], fps=60, t=t, d=x.get("d", round(x["v"], 2)), rank=x["rank"], est="" if "d" in x else "d")); done.add(id(x))
    for i in range(1, len(out)): out[i]["t"] = min(out[i]["t"], out[i - 1]["t"])
    for n, fps, plus, d in R:
        x = official(n)
        if x and fps == 60 and id(x) in done: continue
        t = to_tier(d); e = dict(name=x["name"] if x else n, fps=fps, d=d, est="" if x and fps == 60 else "t")
        if x:
            e["by"], e["place"] = x["by"], x["place"]
            if fps == 60: a, b = (x["tier"] + s / 100 for s in SUB[x["sub"]]); t = min(b, max(a, t))        # TTO had it before it dropped out of the top 100
        if plus and fps < 144: e["plus"] = True
        out.append({**e, "t": t})
    # est: which of the two ratings nobody has given it, so they're estimates here: t = its tier, d = its tower rating
    for e in out: e["est"] or e.pop("est"); e["t"] = round(e["t"] + 1e-9, 2); e.get("by") or e.pop("by", None); e.get("place") or e.pop("place", None)
    out.sort(key=lambda e: (-e["t"], e.get("rank", 999), -e["d"]))
    # how much easier more FPS makes one, from the obbies that are rated both ways
    low = {key(e["name"]): e for e in out if e["fps"] == 60}; pairs = [(low[key(e["name"])]["d"], low[key(e["name"])]["d"] - e["d"], e["fps"]) for e in out if e["fps"] >= 144 and key(e["name"]) in low]
    drop = round(float(np.median([b for a, b, _ in pairs])), 2); print("60 and 144+ pairs", len(pairs), "drop", sorted(round(b, 2) for _, b, _ in pairs), "usual", drop)
    colors = {"24": "6b9330", "23": "6c367f", "21": "607d6f", "20": "a17726", "19": "3e5273", "18": "56873c", "17": "999999", "16": "d75a7f", "15": "74acde", "14": "597095", "13": "bcb0b8"}
    k2 = []
    for p, q in zip(P, Q):
        if not k2 or p - k2[-1][0] > 1e-6: k2.append([round(p, 3), round(q, 3)])
    json.dump(dict(colors=colors, scale=k2, drop=drop, obbies=out), open(os.path.join(HERE, "..", "obbytracker", "tiered.json"), "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":"))
    print(len(out), "obbies", sum(e["fps"] > 60 for e in out), "above 60 FPS"); return out


if __name__ == "__main__": main()
