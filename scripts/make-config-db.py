# Converts RPCS3's config database (the per-game recommended settings the desktop app downloads
# from https://api.rpcs3.net/config/?api=v1 and applies at boot) into assets/config_database.txt,
# which the package carries: one block per game, "@@ <serial>" followed by its YAML settings.
# rpcs3/ps4/ps4_main.cpp reads it for g_emu_callbacks.get_database_config.
#   python3 make-config-db.py [db.json]   (downloads the current database without an argument)
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))

if len(sys.argv) > 1:
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
else:
    with urllib.request.urlopen("https://api.rpcs3.net/config/?api=v1", timeout=60) as r:
        data = json.load(r)

games = data["games"]
out = os.path.join(HERE, "..", "assets", "config_database.txt")
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w", encoding="utf-8", newline="\n") as f:
    for serial in sorted(games):
        config = games[serial].get("config", "").replace("\r\n", "\n").strip("\n")
        if config:
            f.write("@@ %s\n%s\n" % (serial, config))
print("%d games -> %s" % (len(games), out))
