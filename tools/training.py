"""Makes obbytracker/training.json out of the reasons somebody gave their fails, so new copies can guess from the start.
python3 tools/training.py path/to/data.json   (only what the guesses need goes in: no notes, names, clips or times)"""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
from obbytracker import brain, guess
db = json.load(open(sys.argv[1], encoding="utf8")); out = []
for f in db["fails"].values():
    r = [x for x in brain.reasons(f) if x in guess.REASONS]
    if f.get("x") and r and not f["hidden"]: out.append(dict(id=f["id"], tower=f["tower"], pos=f["pos"], reasons=r, x=f["x"]))
p = os.path.join(ROOT, "obbytracker", "training.json"); open(p, "w").write("[\n" + ",\n".join(json.dumps(e) for e in out) + "\n]\n"); print(len(out), "explained fails")
