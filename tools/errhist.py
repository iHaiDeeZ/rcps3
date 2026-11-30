"""errhist.py <console ip> [--title RPCS00001] [--last <n>] [--after <entry>]

The PS4's own error history, read over FTP (read-only): /system_data/priv/error/history holds one JSON file per
entry (the last 100), with the time, the error code, the title and the message the screen showed. An application
that crashed leaves a CE-34878-0 entry with a crash report - an application the user closed, or one a script quit,
leaves nothing. So after a test run this says whether a test build died, which the hook cannot (it is gone with
the app), and before one it gives the entry to count from.

  --title <id>     only that title's entries (RPCS3 is RPCS00001; "all" for every title; default RPCS00001 and the
                   system's own package errors, NPXS20001)
  --last <n>       the newest n of them (default 12)
  --after <entry>  only entries after that one (the name without .json, e.g. 0000029C): exit code 1 when a crash
                   report is among them

Times are UTC (the entries carry microseconds since the year 1). Found by the PPU session on the Pro, 2026-11-30.
"""
import datetime, ftplib, io, json, sys

DIR = "/system_data/priv/error/history"


def entries(ip):
    f = ftplib.FTP()
    f.connect(ip, 2121, timeout=20)
    f.login()
    try:
        rows = []
        f.retrlines("LIST " + DIR, rows.append)
        names = sorted(r.split()[-1] for r in rows if r.split()[-1].endswith(".json"))
        for name in names:
            buf = io.BytesIO()
            f.retrbinary("RETR %s/%s" % (DIR, name), buf.write)
            try:
                j = json.loads(buf.getvalue().decode("utf-8-sig"))
            except ValueError:
                continue
            tick = j.get("tick", 0)
            yield {
                "name": name[:-5],
                "time": datetime.datetime(1, 1, 1) + datetime.timedelta(microseconds=tick) if tick else None,
                "code": j.get("shortError", "?"),
                "title": j.get("titleId", "?"),
                "crash": "CrashReport" in j.get("logReport", ""),
                "text": " ".join(j.get("messageBuffer", "").split())[:90],
            }
    finally:
        f.quit()


def main():
    args = sys.argv[1:]
    opt = {"--title": "RPCS00001", "--last": "12", "--after": None}
    for k in list(opt):
        if k in args:
            i = args.index(k)
            opt[k] = args[i + 1]
            del args[i:i + 2]
    if not args:
        sys.exit(__doc__)
    rows = list(entries(args[0]))
    newest = rows[-1]["name"] if rows else "none"
    if opt["--title"] != "all":
        rows = [r for r in rows if r["title"] in (opt["--title"], "NPXS20001")]
    if opt["--after"]:
        rows = [r for r in rows if r["name"] > opt["--after"]]
    else:
        rows = rows[-int(opt["--last"]):]
    for r in rows:
        print("%s UTC  %s  %-10s %-10s %s%s" % (r["time"].strftime("%Y-%m-%d %H:%M:%S") if r["time"] else "?" * 19, r["name"], r["code"],
                                              r["title"], "CRASH REPORT  " if r["crash"] else "", r["text"]))
    print("newest entry on the console: %s%s" % (newest, "" if rows or not opt["--after"] else " - nothing after " + opt["--after"]))
    if opt["--after"] and any(r["crash"] for r in rows):
        sys.exit(1)


if __name__ == "__main__":
    main()
