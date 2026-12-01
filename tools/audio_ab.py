"""audio_ab.py [start uptime] [window s] [rounds]: live A/B of audio-pace-stretch in the running game (base PS4)."""
import re, sys, time
sys.path.insert(0, r"E:\PS4 Projects\rcps3\tools")
sys.path.insert(0, r"C:\Users\Shiro\AppData\Local\Temp\claude\97622ac9356cf984\6a949842-b2a8-4563-ba1a-2a6cd53335d5\scratchpad")
import ctl  # scratchpad helper of 2026-12-01 (hook + FTP): hook(line), read(path)

start, win, rounds = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])


def uptime():
    m = re.search(r"^uptime +(\d+)", ctl.hook("info"), re.M)
    return int(m.group(1)) if m else -1


while uptime() < start:
    time.sleep(5)
marks = []
for r in range(rounds):
    for state in ("on", "off"):
        ctl.hook("opt audio-pace-stretch " + state)
        marks.append((uptime(), state))
        time.sleep(win)
ctl.hook("opt audio-pace-stretch on")
end = uptime()
marks.append((end, "end"))
text = (ctl.read("/data/rpcs3/cache/RPCS3.log") or b"").decode("utf-8", "replace")
rows = []
for l in text.splitlines():
    m = re.match(r"^.W (\d+):(\d+):([\d.]+) .*?(PS4 stats: .*|\d+ of \d+ grains short.*)$", l)
    if m:
        rows.append((int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)), m.group(4)))
perf = [l for l in ctl.hook("trace 1500").splitlines() if " perf: " in l]
print("windows (uptime s):", marks)
for i in range(len(marks) - 1):
    a, state = marks[i]
    b = marks[i + 1][0]
    # a 10 s report belongs to a window when it lies wholly inside it (reports end at their time stamp)
    stats = [t for t in rows if a + 11 <= t[0] <= b + 1]
    short = [int(re.match(r"(\d+) of", s).group(1)) for _, s in stats if "grains short" in s]
    chg = [int(re.search(r"speed changed (\d+)", s).group(1)) for _, s in stats if s.startswith("PS4 stats")]
    pace = [re.search(r"game pace ([\d.]+)", s).group(1) for _, s in stats if "game pace" in s]
    low = [re.search(r"lowest (\d+)%", s).group(1) for _, s in stats if s.startswith("PS4 stats")]
    fps = [re.search(r"perf: ([\d.]+) frames", l).group(1) for l in perf if a + 5 <= float(re.match(r"\[ *([\d.]+)\]", l.strip()).group(1)) <= b]
    print("%-3s %4d-%4d s: dropouts per 10 s %s | speed changes per 10 s %s | lowest fill %s | pace %s | fps %s" % (state, a, b, short or [0], chg, low, pace, fps[:6]))
