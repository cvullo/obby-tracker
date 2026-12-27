# Working on Obby Tracker

- The version only changes when the owner says so and names the new number. Everything in between is pushed as normal commits and isn't a version.
- To put out a version: `python3 tools/release.py 0.26 "What changed" "What else changed"`, commit, push. Every copy of the program then offers it.
- Never touch `release/` or `obbytracker/version.py` by hand.
- The program must only look at the screen. The one exception is the nine climbing keys, which are read from the keyboard while Roblox is in front (`keys.py`). It never touches Roblox, and tracking must not cost FPS.
- Before putting out a version, remake the training data from the owner's current reasons: `python3 tools/training.py path/to/his/data.json`.
- Two games: a tower's `game` is `tea` or `ctt`. Towers that are in both have " (CTT)" behind their name in `towers.json`, so names stay unique.
