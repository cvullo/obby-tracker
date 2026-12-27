"""Puts out a new version: python tools/release.py 0.26 "First change" "Second change"
Raises the build, packs the program into release/ and writes release/latest.json, which every copy of the program looks at. Then commit and push."""
import glob, hashlib, json, os, re, subprocess, sys, zipfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); os.chdir(ROOT); TOP = ("run.py", "requirements.txt", "README.txt", "Start.bat", "Obby Tracker.exe")
new, notes = sys.argv[1].lstrip("v"), "\n".join("- " + x for x in sys.argv[2:]); p = "obbytracker/version.py"; s = open(p).read(); old = int(re.search(r"BUILD = (\d+)", s)[1])
build = old + 1 if os.path.exists("release/latest.json") else old
s = re.sub(r'VERSION = "[^"]*"', f'VERSION = "{new}"', s); s = re.sub(r"BUILD = \d+", f"BUILD = {build}", s); open(p, "w").write(s)
F = [f for f in subprocess.run(["git", "ls-files", "-z"], capture_output=True, text=True).stdout.split("\0") if f in TOP or f.startswith("obbytracker/")]
assert all(t in F for t in TOP), "something is missing"
new_ = subprocess.run(["git", "ls-files", "-o", "--exclude-standard", "obbytracker"], capture_output=True, text=True).stdout.split(); assert not new_, f"git add these first, or they'd be left out: {new_}"
os.makedirs("release", exist_ok=True); name = f"Obby-Tracker-b{build}.zip"
for x in sorted(glob.glob("release/Obby-Tracker-b*.zip"), key=lambda x: int(re.search(r"b(\d+)\.zip", x)[1]))[:-1]: os.remove(x)      # the one before stays, for copies that looked a minute ago
with zipfile.ZipFile("release/" + name, "w", zipfile.ZIP_DEFLATED) as z:
    for f in F: z.write(f, "Obby Tracker/" + f)
json.dump(dict(version=new, build=build, file=name, sha256=hashlib.sha256(open("release/" + name, "rb").read()).hexdigest(), notes=notes), open("release/latest.json", "w"), indent=1)
r = open("README.md").read(); open("README.md", "w").write(re.sub(r"Obby-Tracker-b\d+\.zip", name, r)); print("v" + new, "build", build, len(F), "files")
