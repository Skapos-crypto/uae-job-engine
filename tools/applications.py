"""A private log of the applications you send, kept on your own PC and never in this repository.

The collector says what to apply to; this says what you applied to and what came back, so a
source, lane or CV that never gets a reply can be seen as such. It reads data/latest.json from
this checkout (with --country egypt, data/egypt/latest.json; or --latest, a path or the file's raw
URL) and a CSV of your own, one log for every country:

    python tools/applications.py todo                  the list, minus the roles already logged
    python tools/applications.py add KEY [--cv NAME] [--channel portal|referral|direct] [--note TEXT]
    python tools/applications.py skip KEY [--note TEXT]     looked at it, not applying
    python tools/applications.py outcome KEY reply|interview|rejected|offer [--note TEXT]
    python tools/applications.py stats                 replies and interviews by source, lane, CV, channel

KEY is a role's `key` in latest.json, or the start of one; `todo` prints them. `add` copies the role's
title, employer, link, source, lane and dates from latest.json, so the log still says where a role
came from after it has left the list.

The log is %s unless --log or the UAE_JOBS_LOG environment variable
names another file. Let `add` create it there, or copy tools/applications_template.csv there first:
never fill in the template itself, which is part of this repository. It opens in Excel; a copy saved
by Excel (with or without "UTF-8") still loads. Nothing here sends anything: no application, no
email. Keep the log out of this repository (.gitignore lists applications.csv in case it is ever
saved inside the checkout).
"""
import argparse
import csv
import io
import json
import os
import sys
from datetime import datetime, timedelta, timezone

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from engine.country import COUNTRIES  # noqa: E402

DEFAULT_LOG = os.path.join(os.path.expanduser("~"), "uae-job-applications", "applications.csv")
__doc__ = __doc__ % DEFAULT_LOG
FIELDS = ["key", "status", "applied", "cv", "channel", "outcome", "outcome_date", "title", "employer", "url",
          "source", "family", "track", "first_seen", "posted", "note", "country"]
OUTCOMES = ("reply", "interview", "rejected", "offer")
ANSWERED = {"reply", "interview", "offer"}  # a rejection is an answer too, but not the one being counted
CHANNELS = ("portal", "referral", "direct")
DUBAI = timezone(timedelta(hours=4))


def today():
    return datetime.now(DUBAI).strftime("%Y-%m-%d")


def load_latest(where):
    """The roles in latest.json, from a path or an http(s) address."""
    if where.startswith(("http://", "https://")):
        from urllib.request import urlopen
        with urlopen(where, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8")).get("jobs", [])
    with open(where, encoding="utf-8") as fh:
        return json.load(fh).get("jobs", [])


def load_log(path):
    if not os.path.exists(path):
        return []
    raw = open(path, "rb").read()
    try:
        text = raw.decode("utf-8-sig")  # Excel's "CSV UTF-8" starts the file with a byte-order mark
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")  # Excel's plain "CSV" on Windows
    # a cell to the right of the last column (a note typed in Excel) has no header: DictReader keys it None
    return [dict({f: "" for f in FIELDS}, **{k: v for k, v in row.items() if isinstance(k, str)})
            for row in csv.DictReader(io.StringIO(text, newline=""))]


def save_log(path, rows):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:  # the mark tells Excel it is UTF-8
        writer = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def find(key, rows, what):
    """The one row whose key starts with `key`."""
    hits = [r for r in rows if r["key"].startswith(key)]
    if len(hits) != 1:
        raise SystemExit("%s: %d %s match %r" % ("no match" if not hits else "ambiguous", len(hits), what, key))
    return hits[0]


def todo(jobs, rows, country="uae"):
    """The roles in the country's list that the log does not hold yet, in the list's own order. A key leaves the
    place out, so the same title at one employer has the same key in both countries."""
    done = {r["key"] for r in rows if (r.get("country") or "uae") == country} | {r["url"] for r in rows if r["url"]}
    return [j for j in jobs if j["key"] not in done and j["url"] not in done]


def record(job, status, cv="", channel="", note="", country="uae"):
    return {"key": job["key"], "status": status, "applied": today(), "cv": cv or (job.get("cv") or ""),
            "channel": channel, "outcome": "", "outcome_date": "", "title": job["title"], "employer": job["employer"],
            "url": job["url"], "source": job["source"], "family": job["family"], "track": job.get("track", ""),
            "first_seen": job.get("first_seen", ""), "posted": job.get("posted") or "", "note": note,
            "country": country}


def stats(rows):
    """Lines of counts: applications, answers (reply, interview or offer) and interviews, by each of
    source, lane, track, CV and channel."""
    sent = [r for r in rows if r["status"] == "applied"]
    lines = ["%d applied, %d skipped, %d answered, %d interviews or offers" % (
        len(sent), sum(1 for r in rows if r["status"] == "skipped"),
        sum(1 for r in sent if r["outcome"] in ANSWERED), sum(1 for r in sent if r["outcome"] in ("interview", "offer")))]
    for field in ("source", "family", "track", "cv", "channel"):
        groups = {}
        for r in sent:
            name = r[field].split(":")[0] if field == "source" else r[field]
            g = groups.setdefault(name or "(none)", [0, 0, 0])
            g[0] += 1
            g[1] += r["outcome"] in ANSWERED
            g[2] += r["outcome"] in ("interview", "offer")
        lines += ["", "by %s: applied / answered / interviews" % field]
        lines += ["  %-22s %4d / %d / %d" % (name[:22], a, b, c)
                  for name, (a, b, c) in sorted(groups.items(), key=lambda kv: (-kv[1][2], -kv[1][1], -kv[1][0], kv[0]))]
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description="A private log of applications sent and what came back")
    ap.add_argument("--log", default=os.environ.get("UAE_JOBS_LOG") or DEFAULT_LOG)
    ap.add_argument("--country", choices=sorted(COUNTRIES), default="uae")
    ap.add_argument("--latest", help="a latest.json by its path or address, instead of the country's in this checkout")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("todo")
    p.add_argument("--track", choices=("core", "wide"))
    p.add_argument("--limit", type=int, default=40)
    p = sub.add_parser("add")
    p.add_argument("key")
    p.add_argument("--cv", default="")
    p.add_argument("--channel", choices=CHANNELS, default="portal")
    p.add_argument("--note", default="")
    p = sub.add_parser("skip")
    p.add_argument("key")
    p.add_argument("--note", default="")
    p = sub.add_parser("outcome")
    p.add_argument("key")
    p.add_argument("outcome", choices=OUTCOMES)
    p.add_argument("--note", default="")
    sub.add_parser("stats")
    args = ap.parse_args(argv)
    rows = load_log(args.log)

    if args.cmd == "stats":
        print("\n".join(stats(rows)))
        return 0
    if args.cmd == "outcome":
        same = [r for r in rows if r["key"].startswith(args.key)]
        if len(same) > 1:  # logged in both countries: --country says which
            same = [r for r in same if (r.get("country") or "uae") == args.country]
        row = find(args.key, same, "logged roles")
        row.update(outcome=args.outcome, outcome_date=today(), note=args.note or row["note"])
        save_log(args.log, rows)
        print("%s: %s, %s" % (args.outcome, row["title"], row["employer"]))
        return 0
    jobs = load_latest(args.latest or os.path.join(REPO, *COUNTRIES[args.country].data_label.split("/"), "latest.json"))
    if args.cmd == "todo":
        left = [j for j in todo(jobs, rows, args.country) if not args.track or j.get("track") == args.track]
        print("%d of %d roles not logged yet%s" % (len(left), len(jobs), "" if len(left) <= args.limit else
                                                    "; the first %d:" % args.limit))
        for j in left[:args.limit]:
            print("%s  %-10s %-4s %-16s %s | %s\n          %s" % (
                j["key"][:8], j.get("posted") or "seen " + j["first_seen"][5:], j.get("track", ""), j.get("cv", ""),
                j["title"][:70], j["employer"][:40], j["url"]))
        return 0
    job = find(args.key, todo(jobs, rows, args.country), "roles left in the list")
    if args.cmd == "add":
        rows.append(record(job, "applied", args.cv, args.channel, args.note, args.country))
    else:
        rows.append(record(job, "skipped", note=args.note, country=args.country))
    save_log(args.log, rows)
    print("%s: %s, %s (%s)" % (rows[-1]["status"], job["title"], job["employer"], rows[-1]["cv"] or "no cv named"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
