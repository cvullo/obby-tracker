# Working on Obby Tracker

- The version only changes when the owner says so and names the new number. Everything in between is pushed as normal commits and isn't a version.
- To put out a version: `python3 tools/release.py 0.26 "What changed" "What else changed"`, commit, push. Every copy of the program then offers it.
- Never touch `release/` or `obbytracker/version.py` by hand.
- The program must only look at the screen. It never touches Roblox, and tracking must not cost FPS.
