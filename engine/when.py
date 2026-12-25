"""What should this wake-up of the workflow do: a full run, a career-systems run, or nothing?

GitHub starts scheduled workflows late: 4.5 to 8 hours after the cron time for this repository in
November 2026, once more than 10. A cron line therefore cannot say when a run happens, and which
line started a run says little about the time of day. So the workflow has a few cron lines a day,
and this script decides from the clock: the first wake-up after each target time (Dubai time) does
that run, and any other wake-up exits within seconds.

Prints "mode=full", "mode=systems" or "mode=skip" (the workflow appends it to $GITHUB_OUTPUT).
With --searched, after a full run that failed, it writes into the country's list that the job sites were
searched, if they were: the day's later wake-ups must not search them again (remember_search).
COUNTRY says whose last runs to look at (data/latest.json, or data/<country>/latest.json); the target
times are in Dubai time for every country. Standard library only: it runs before anything is installed.
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

DUBAI = timezone(timedelta(hours=4))
SEARCHED = ".job-sites-searched"  # run.py leaves this file in the checkout when it starts to search the job sites
MIN_GAP_HOURS = 12  # never two full runs closer together than this: the job sites are searched once a day


def moment(now, hhmm):
    """The most recent time of day hhmm (Dubai) that is not after now."""
    hour, minute = (int(x) for x in hhmm.split(":"))
    at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return at if at <= now else at - timedelta(days=1)


def parse(stamp):
    """'2026-11-13 05:13' (Dubai time, as run.py writes it) -> datetime, or None."""
    try:
        return datetime.strptime(stamp, "%Y-%m-%d %H:%M").replace(tzinfo=DUBAI)
    except (TypeError, ValueError):
        return None


def latest_path(country):
    """Where a country's last run left its list: the UAE's in data/, any other's in a folder of its own
    (as engine/country.py has it; not imported here, since this folder also holds a module named http)."""
    folder = [] if country in ("", "uae") else [country]
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", *folder, "latest.json")


def decide(now, last_run, last_full, full_after, systems_after):
    """now, last_run, last_full: Dubai datetimes; the last two may be None (never).

    Full: no full run yet since the latest full_after moment, and none in the last 12 hours.
    A full run missed altogether (GitHub woke nothing in time) is made up at the next wake-up; a day whose
    full run came before the hour (started by hand, or a country's first) was not missed.
    Systems: no run of any kind yet since the latest systems_after moment, or none since a full run that
    searched the job sites and then failed (remember_search)."""
    due = moment(now, full_after)
    early = last_full is not None and last_full < due and last_full.date() == due.date() < now.date()
    if last_full is None or (last_full < due and not early and now - last_full >= timedelta(hours=MIN_GAP_HOURS)):
        return "full"
    if last_run is None or last_run < moment(now, systems_after) or last_run < last_full:
        return "systems"
    return "skip"


def remember_search(country, now):
    """For a full run that failed after it had begun to search the job sites (an error, the job's time limit, a push
    that never got through): nothing else records that search, and every later wake-up of the day would make it
    again. True when it wrote it down."""
    path = latest_path(country)
    if not os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), SEARCHED)) or not os.path.exists(path):
        return False
    with open(path, encoding="utf-8") as fh:
        latest = json.load(fh)
    latest.setdefault("generated", {})["last_full"] = now.strftime("%Y-%m-%d %H:%M")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(latest, fh, ensure_ascii=False, indent=1)  # as run.py writes it
    return True


def main():
    if "--searched" in sys.argv[1:]:
        wrote = remember_search(os.environ.get("COUNTRY", "").strip().lower(), datetime.now(DUBAI))
        print("the search is on record" if wrote else "the job sites had not been searched yet")
        return
    event = os.environ.get("EVENT_NAME", "schedule")
    now = datetime.now(DUBAI)
    if event == "push":
        mode, why = "systems", "a code push never searches the job sites"
    elif event == "workflow_dispatch":
        mode = "systems" if os.environ.get("INPUT_FULL", "1").strip() == "0" else "full"
        why = "started by hand"
    else:
        generated = {}
        try:
            with open(latest_path(os.environ.get("COUNTRY", "").strip().lower()), encoding="utf-8") as fh:
                generated = json.load(fh).get("generated") or {}
        except (OSError, ValueError):
            pass
        last_run = parse(generated.get("dubai"))
        # data written before last_full existed: take the last run of any kind, so that the first
        # wake-up after an upgrade does not search the job sites a second time that day. A last_full
        # that is there and empty is a new country whose job sites were never searched: due at once
        last_full = parse(generated["last_full"]) if "last_full" in generated else last_run
        full_after = os.environ.get("FULL_AFTER", "12:00")
        systems_after = os.environ.get("SYSTEMS_AFTER", "00:30")
        mode = decide(now, last_run, last_full, full_after, systems_after)
        why = "full run due after %s, career systems after %s; last full run %s, last run %s" % (
            full_after, systems_after, generated.get("last_full") or "not recorded",
            generated.get("dubai") or "never")
    print("wake-up at %s Dubai: %s (%s)" % (now.strftime("%Y-%m-%d %H:%M"), mode, why), file=sys.stderr)
    print("mode=%s" % mode)


if __name__ == "__main__":
    main()
