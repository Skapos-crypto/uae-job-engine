"""The private applications log (tools/applications.py). Run: python -m tests.test_applications"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile

from tools import applications

JOBS = [{"key": "aaaa1111bbbb2222", "title": "Graduate Data Analyst", "employer": "Acme", "url": "https://a.example/1",
         "source": "workday:Acme", "family": "data_analyst", "track": "core", "cv": "Data_Analyst",
         "first_seen": "2026-11-10", "posted": "2026-11-09"},
        {"key": "cccc3333dddd4444", "title": "Customer Service Agent", "employer": "Desert Telecom",
         "url": "https://b.example/2", "source": "jobspy:indeed", "family": "customer", "track": "wide", "cv": "General",
         "first_seen": "2026-11-10", "posted": None},
        {"key": "cccc9999dddd0000", "title": "IT Support Engineer", "employer": "Gulf IT", "url": "https://c.example/3",
         "source": "jobspy:indeed", "family": "it", "track": "core", "cv": "IT", "first_seen": "2026-11-10",
         "posted": "2026-11-10"}]


def call(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = applications.main(list(argv))
    return code, out.getvalue()


def main():
    tmp = tempfile.mkdtemp()
    try:
        latest, log = os.path.join(tmp, "latest.json"), os.path.join(tmp, "private", "applications.csv")
        with open(latest, "w") as fh:
            json.dump({"jobs": JOBS}, fh)
        base = ("--log", log, "--latest", latest)
        code, out = call(*base, "todo")
        assert code == 0 and out.startswith("3 of 3 roles not logged yet") and "aaaa1111" in out, out
        assert call(*base, "todo", "--track", "wide")[1].startswith("1 of 3"), "track filter"
        code, out = call(*base, "add", "aaaa", "--channel", "referral", "--note", "via a friend")
        assert code == 0 and "applied: Graduate Data Analyst, Acme (Data_Analyst)" in out, out
        call(*base, "add", "cccc3333", "--cv", "IT")
        call(*base, "skip", "cccc9999", "--note", "asks for a driving licence")
        rows = applications.load_log(log)
        assert [r["status"] for r in rows] == ["applied", "applied", "skipped"], rows
        assert rows[0]["source"] == "workday:Acme" and rows[0]["first_seen"] == "2026-11-10" and rows[0]["channel"] == "referral"
        assert rows[1]["cv"] == "IT" and rows[1]["channel"] == "portal" and rows[1]["posted"] == ""
        assert list(rows[0]) == applications.FIELDS
        assert call(*base, "todo")[1].startswith("0 of 3"), "everything is logged"
        for bad in (("add", "aaaa"), ("add", "zzzz"), ("outcome", "cccc", "reply")):  # logged, unknown, ambiguous
            try:
                call(*base, *bad)
            except SystemExit as e:
                assert "match" in str(e), e
            else:
                raise AssertionError(bad)
        call(*base, "outcome", "aaaa", "interview")
        call(*base, "outcome", "cccc3333", "rejected")
        rows = applications.load_log(log)
        assert rows[0]["outcome"] == "interview" and rows[0]["outcome_date"] and rows[0]["note"] == "via a friend"
        # a role that left the list keeps its log row; the outcome can still be set
        with open(latest, "w") as fh:
            json.dump({"jobs": JOBS[2:]}, fh)
        assert call(*base, "outcome", "aaaa", "offer")[0] == 0
        text = "\n".join(applications.stats(applications.load_log(log)))
        assert text.startswith("2 applied, 1 skipped, 1 answered, 1 interviews or offers"), text
        assert "  workday                   1 / 1 / 1" in text and "  jobspy                    1 / 0 / 0" in text, text
        assert "by channel" in text and "  referral                  1 / 1 / 1" in text, text
        # the template is the header alone, and git ignores a log saved inside the checkout
        with open(os.path.join(applications.REPO, "tools", "applications_template.csv")) as fh:
            assert fh.read().strip() == ",".join(applications.FIELDS)
        assert not applications.DEFAULT_LOG.startswith(applications.REPO + os.sep)
        for name in ("applications.csv", "tools/applications.csv", "my.applications.csv"):
            ignored = subprocess.run(["git", "-C", applications.REPO, "check-ignore", "-q", name]).returncode == 0
            assert ignored, name
        assert subprocess.run(["git", "-C", applications.REPO, "check-ignore", "-q",
                               "tools/applications_template.csv"]).returncode == 1
        print("all applications-log cases pass")
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    main()
