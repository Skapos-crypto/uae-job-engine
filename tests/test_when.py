"""Which wake-up does the work. Run: python -m tests.test_when"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime

from engine.country import COUNTRIES
from engine import when
from engine.when import DUBAI, decide, latest_path, moment, parse


def at(stamp):
    return datetime.strptime(stamp, "%Y-%m-%d %H:%M").replace(tzinfo=DUBAI)


def main():
    assert moment(at("2026-11-14 13:10"), "12:45") == at("2026-11-14 12:45")
    assert moment(at("2026-11-14 09:00"), "12:45") == at("2026-11-13 12:45")
    assert parse("2026-11-13 05:13") == at("2026-11-13 05:13") and parse(None) is None and parse("soon") is None

    full, systems = "12:45", "07:00"
    cases = [
        # now, last run of any kind, last full run, expected
        ("2026-11-14 06:37", "2026-11-13 13:20", "2026-11-13 13:05", "skip"),     # nothing due before 07:00
        ("2026-11-14 07:07", "2026-11-13 13:20", "2026-11-13 13:05", "systems"),  # first wake-up after 07:00
        ("2026-11-14 07:37", "2026-11-14 07:08", "2026-11-13 13:05", "skip"),     # the morning run is done
        ("2026-11-14 12:37", "2026-11-14 07:08", "2026-11-13 13:05", "skip"),     # not 12:45 yet
        ("2026-11-14 13:07", "2026-11-14 07:08", "2026-11-13 13:05", "full"),     # first wake-up after 12:45
        ("2026-11-14 13:37", "2026-11-14 13:20", "2026-11-14 13:20", "skip"),     # today's full run is done
        ("2026-11-14 23:37", "2026-11-14 13:20", "2026-11-14 13:20", "skip"),
        # GitHub woke nothing between 12:45 and midnight: the missed full run is made up at the next wake-up
        ("2026-11-15 01:07", "2026-11-14 07:08", "2026-11-13 13:05", "full"),
        # ... and the day's own run still follows, more than 12 hours later
        ("2026-11-15 13:07", "2026-11-15 07:10", "2026-11-15 01:20", "skip"),     # 11 h 47 min: too soon
        ("2026-11-15 13:37", "2026-11-15 07:10", "2026-11-15 01:20", "full"),
        # a full run 8 hours ago (the day the time moved from early morning to 12:45): no second search
        # of the job sites; the wake-up refreshes the career systems instead
        ("2026-11-14 13:07", "2026-11-14 05:13", "2026-11-14 05:13", "systems"),
        ("2026-11-14 17:37", "2026-11-14 13:10", "2026-11-14 05:13", "full"),     # 12 hours after it, the day's own run
        # a code push in the morning counts as that morning's career-systems run
        ("2026-11-14 07:37", "2026-11-14 07:20", "2026-11-13 13:05", "skip"),
        ("2026-11-14 07:07", "2026-11-14 06:20", "2026-11-13 13:05", "systems"),
        # yesterday's full run was started by hand at 10:00, before its hour: yesterday was not missed, and today's
        # comes at its own time
        ("2026-11-15 07:07", "2026-11-14 10:30", "2026-11-14 10:30", "systems"),
        ("2026-11-15 13:07", "2026-11-15 07:10", "2026-11-14 10:30", "full"),
        # a full run that failed after its search: the list still gets its run, the job sites are not asked again
        ("2026-11-14 13:37", "2026-11-14 07:08", "2026-11-14 13:09", "systems"),
        ("2026-11-14 14:07", "2026-11-14 13:40", "2026-11-14 13:09", "skip"),
        # a repository that has never run: everything at once
        ("2026-11-14 03:07", None, None, "full"),
    ]
    for now, last_run, last_full, expected in cases:
        got = decide(at(now), last_run and at(last_run), last_full and at(last_full), full, systems)
        assert got == expected, (now, last_run, last_full, "expected %s, got %s" % (expected, got))

    # the times in the workflow: career systems after 00:30, the full run after 12:00. GitHub starts the
    # 20:13 UTC line around 05:00 Dubai and the 01:43 UTC line around 12:35; the spare lines then find it done
    assert decide(at("2026-11-15 05:03"), at("2026-11-14 12:50"), at("2026-11-14 12:35"), "12:00", "00:30") == "systems"
    assert decide(at("2026-11-15 11:50"), at("2026-11-15 05:04"), at("2026-11-14 12:35"), "12:00", "00:30") == "skip"
    assert decide(at("2026-11-15 12:35"), at("2026-11-15 05:04"), at("2026-11-14 12:35"), "12:00", "00:30") == "full"
    assert decide(at("2026-11-15 13:10"), at("2026-11-15 12:47"), at("2026-11-15 12:35"), "12:00", "00:30") == "skip"
    assert decide(at("2026-11-15 19:40"), at("2026-11-15 12:47"), at("2026-11-15 12:35"), "12:00", "00:30") == "skip"
    # ... and if GitHub ever starts runs on time: 00:13 skips, 05:43 does the systems, 12:43 the full run
    assert decide(at("2026-11-15 00:13"), at("2026-11-14 12:55"), at("2026-11-14 12:43"), "12:00", "00:30") == "skip"
    assert decide(at("2026-11-15 05:43"), at("2026-11-14 12:55"), at("2026-11-14 12:43"), "12:00", "00:30") == "systems"
    assert decide(at("2026-11-15 06:13"), at("2026-11-15 05:44"), at("2026-11-14 12:43"), "12:00", "00:30") == "skip"
    assert decide(at("2026-11-15 12:43"), at("2026-11-15 05:44"), at("2026-11-14 12:43"), "12:00", "00:30") == "full"
    # the evening variant: full run after 17:00, career systems in the morning
    assert decide(at("2026-11-14 17:07"), at("2026-11-14 07:10"), at("2026-11-13 17:20"), "17:00", "07:00") == "full"
    assert decide(at("2026-11-14 16:37"), at("2026-11-14 07:10"), at("2026-11-13 17:20"), "17:00", "07:00") == "skip"
    # the early-morning variant used until November 2026: full after 04:30, career systems after 12:30
    assert decide(at("2026-11-14 04:37"), at("2026-11-13 12:50"), at("2026-11-13 05:13"), "04:30", "12:30") == "full"
    assert decide(at("2026-11-14 12:37"), at("2026-11-14 05:13"), at("2026-11-14 05:13"), "04:30", "12:30") == "systems"
    # Egypt's workflow: the full run after 14:00 Dubai (noon in Cairo in winter). Its lines start around
    # 14:25; the UAE's runs of the same day are not looked at, each country has its own latest.json
    assert decide(at("2026-12-26 14:25"), at("2026-12-26 04:40"), at("2026-12-25 14:40"), "14:00", "00:30") == "full"
    assert decide(at("2026-12-26 13:40"), at("2026-12-26 04:40"), at("2026-12-25 14:40"), "14:00", "00:30") == "skip"
    for country in COUNTRIES.values():  # the same folder as the engine's
        assert latest_path(country.key).replace("\\", "/").endswith("/%s/latest.json" % country.data_label), country.key
    assert latest_path("") == latest_path("uae") != latest_path("egypt")
    failed_run()
    print("all %d wake-up cases pass" % (len(cases) + 24))


def failed_run():
    """engine/when.py --searched, as the workflow calls it after a full run that failed."""
    tmp = tempfile.mkdtemp()
    try:
        for folder in ("engine", "data"):
            os.makedirs(os.path.join(tmp, folder))
        shutil.copy(when.__file__, os.path.join(tmp, "engine", "when.py"))
        path, before = os.path.join(tmp, "data", "latest.json"), {"generated": {"dubai": "2026-11-14 07:08", "last_full": "2026-11-13 13:05"}, "jobs": [{"title": "é"}]}
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(before, fh, ensure_ascii=False, indent=1)

        def after():
            env = {k: v for k, v in os.environ.items() if k != "COUNTRY"}
            subprocess.run([sys.executable, os.path.join(tmp, "engine", "when.py"), "--searched"], check=True, capture_output=True, env=env)
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        assert after() == before  # it failed before it searched: the next wake-up makes the full run
        open(os.path.join(tmp, when.SEARCHED), "w").close()
        got = after()
        assert got["jobs"] == before["jobs"] and got["generated"]["dubai"] == "2026-11-14 07:08", got
        assert (datetime.now(DUBAI) - parse(got["generated"]["last_full"])).total_seconds() < 120, got
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    main()
