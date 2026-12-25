"""Read from a PC the sources that refuse the collector's servers, into files of their own.

Why this exists. Since 16 November 2026 Workday answers "too many requests" to the servers GitHub
runs this collector on, at the first request of every run, and Bayt answered 403 to every search
from them (10-13 November), while both answer a home connection. The collector records those
refusals and does not route around them: no proxy, no other network, no changed headers. This
script is the other way to see those roles: whoever owns the repository reads them from their own
PC, at the same pace and with the same filters, and the results go into files of their own:

    data/latest_workday.md   the Workday employers in config/employers.yaml (one request every
                             2 seconds, the collector's own User-Agent); skipped on a day when the
                             collector's own run read Workday
    data/latest_bayt.md      the searches listed under pc_bayt in config/search.yaml (they count
                             towards the 30 job-site searches a day); Bayt's cards state the years
                             of experience and the career level, which the filters use

Both sets of roles also go into data/pc_roles.json as records, which the main run merges into
data/latest.json and latest.md at its next start, as long as the read is at most three days old.

Every country is read in turn (engine/country.py): the UAE as above, then Egypt in a process of its
own, from config/egypt/ into data/egypt/. With COUNTRY set, only that one is read.

    python tools/workday_from_pc.py
        Read and write the files in this checkout. No git.

    python tools/workday_from_pc.py --publish --author-name NAME --author-email EMAIL
        For a checkout kept only for this job (it refuses to run in one with other changes): bring
        it up to date with origin/main, read, write the files, commit them and push them, one country
        at a time, so that a country that takes too long never costs the one before it its push.
        A push of these files alone does not start the collector (see the workflows' paths).

    --state DIR   where the script remembers what each job page said and when it first saw a role
                  (default: .workday-state in the checkout, which git ignores); a country other than
                  the UAE has a folder of its own in it
    --log FILE    append what would be printed to FILE (for a scheduled task without a window)
    --force       read Workday even if the collector's own run read it, and Bayt even if it was
                  already asked today (Bayt is asked once a day: its searches count towards the 30)
    --no-bayt     leave Bayt out of this run

Run it from ONE scheduled task with ONE daily trigger: the task's "run as soon as possible after a
missed start" setting already catches up after a day the PC was off.
"""
import argparse
import contextlib
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import traceback
import types
from datetime import datetime

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)


# ---------------------------------------------------------------- git, and the checkout this job keeps
# Above the collector's own code: when that does not load, rescue() still has to bring its repair in.

GIT_TRIES, GIT_WAIT = 3, 30  # a git step that fails is tried again, its exit code logged
# A connection that died while the PC slept ends a git step after a minute instead of holding the task until its
# 30-minute limit, and a sign-in that has expired fails instead of opening a window nobody sees.
GIT = ["git", "-C", REPO, "-c", "http.lowSpeedLimit=1", "-c", "http.lowSpeedTime=60"]
os.environ.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
OLD_LOCK = 30 * 60  # seconds: the scheduled task never runs longer, so an older lock file belongs to nobody
# the files this script writes, for whichever country, at the end of a line of git's
OURS_RE = re.compile(r"(?:^|\s)data/(?:[a-z]+/)?(?:latest_workday\.md|latest_bayt\.md|pc_roles\.json)$")


def git(*args, check=True):
    """A git command in this checkout. One that fails is tried again GIT_TRIES times, GIT_WAIT seconds
    apart, and its exit code is logged (a PC that has just woken up can fail one with no message)."""
    shown = " ".join(a for a in args if a != "-c" and not a.startswith("user."))[:60]
    for attempt in range(1, GIT_TRIES + 1):
        # No console window: started from the scheduled task's windowless Python, git got a console
        # that was closed at once and exited 0xC000013A (as if by Ctrl+C), on 4 of 9 days in November.
        p = subprocess.run(GIT + list(args), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if not check or p.returncode == 0:
            return p
        reason = "exit %d (0x%08X): %s" % (p.returncode, p.returncode & 0xFFFFFFFF,
                                           (p.stderr or p.stdout).strip()[:300] or "no message")
        if attempt < GIT_TRIES:
            print("git %s failed, %s; trying again in %d s" % (shown, reason, GIT_WAIT))
            time.sleep(GIT_WAIT)
    raise SystemExit("git %s failed %d times, %s" % (shown, GIT_TRIES, reason))


def clear_locks():
    """Delete the lock files that a git command left when it was stopped half way (the task's time limit, a
    shutdown): with them, every later one fails. True when git was changing this checkout's files at that moment."""
    cut_short = False
    for folder, _, names in os.walk(os.path.join(REPO, ".git")):
        for name in names:
            path = os.path.join(folder, name)
            try:
                if name.endswith(".lock") and time.time() - os.path.getmtime(path) > OLD_LOCK:
                    os.remove(path)
                    print("removed %s, left by a git command that was stopped" % os.path.relpath(path, REPO))
                    cut_short = cut_short or name == "index.lock"
            except OSError:
                pass
    return cut_short


def stop_rebase():
    """Put back a rebase of this task's own commits that was stopped half way. One of anybody else's is not touched."""
    for folder in (os.path.join(REPO, ".git", d) for d in ("rebase-merge", "rebase-apply")):
        if not os.path.isdir(folder):
            continue
        try:
            with open(os.path.join(folder, "orig-head"), encoding="utf-8") as fh:
                tip = fh.read().strip()
        except OSError:
            tip = ""
        if tip and not all(own_commit(c) for c in git("rev-list", "origin/main.." + tip).stdout.split()):
            raise SystemExit("--publish needs a checkout kept only for it; somebody is rebasing in this one")
        git("rebase", "--abort", check=False)
        shutil.rmtree(folder, ignore_errors=True)  # stopped before it could write down what to put back


def update_checkout(who=()):
    """Bring a checkout kept for this job up to date, whatever a run that was stopped half way left in it: its files
    and commits are replaced by today's read, so nothing of them may stop today's. Refuses a checkout that holds
    anybody else's work. True when the code on disk may no longer be the code this process loaded."""
    before = git("rev-parse", "HEAD").stdout
    # a note that an update was cut short: the lock that says so is gone after clear_locks(), and this run may itself
    # stop before the checkout is set right (no network yet, just after the PC woke up)
    note = os.path.join(REPO, ".git", "cut-short")
    if clear_locks():
        open(note, "w").close()
    cut_short = os.path.exists(note)
    stop_rebase()
    # every untracked file by its own name: git shows a folder it does not know yet as the folder only
    status = git("status", "--porcelain", "--untracked-files=all").stdout.splitlines()
    other = [line for line in status if not OURS_RE.search(line)]
    if other and not cut_short and not any(line.startswith("??") for line in other):
        # stopped a moment later, with no lock left: then every file is already as origin/main has it
        differ = git("diff", "--name-only", "origin/main", check=False)
        cut_short = differ.returncode == 0 and not [p for p in differ.stdout.splitlines() if not OURS_RE.search(p)]
    if other and not cut_short:
        raise SystemExit("--publish needs a checkout kept only for it; this one has other changes: %s" % other[:3])
    if other:
        open(note, "w").close()
    git("fetch", "--quiet", "origin", "main")
    local = git("rev-list", "origin/main..HEAD").stdout.split()
    theirs = [c for c in local if not own_commit(c)]
    if os.path.exists(note) and (theirs or not other):
        os.remove(note)
    if theirs:
        raise SystemExit("--publish will not touch a checkout with commits that are not on origin/main "
                         "and not its own: %s" % ", ".join(c[:7] for c in theirs))
    if other:
        # git was stopped while it brought a new version in: some files are new, some old, some not known to git yet.
        # What it left is kept once, in case this is not the checkout it was meant for
        git("diff", "--binary", "--output=" + os.path.join(REPO, ".git", "cut-short.patch"), "HEAD", check=False)
        git("reset", "--quiet", "--hard", "origin/main")
        for path in git("ls-files", "--others", "--exclude-standard", "-z").stdout.split("\0"):
            if path and not OURS_RE.search(path):  # new in that update, and gone again from the one fetched now
                kept = os.path.join(REPO, ".git", "cut-short-files", *path.split("/"))
                os.makedirs(os.path.dirname(kept), exist_ok=True)
                os.replace(os.path.join(REPO, *path.split("/")), kept)
        os.remove(note)
        print("an update of this checkout had been cut short: it is set back to origin/main (what it left is in .git/cut-short*)")
        return True
    git("reset", "--quiet", "--hard", "HEAD")  # a leftover of an interrupted run, staged or not
    unknown = [line[3:] for line in status if line.startswith("??")]
    if unknown:
        git("clean", "--quiet", "--force", "--", *unknown, check=False)  # ... and one git does not know yet
    if not local:
        git("merge", "--ff-only", "--quiet", "origin/main")
    elif git(*who, "rebase", "--quiet", "origin/main", check=False).returncode == 0:  # it writes the commit again
        # a run whose push failed leaves its own commit behind
        print("an earlier unpushed commit of this task now goes out with today's")
    else:
        git("rebase", "--abort", check=False)
        git("reset", "--quiet", "--hard", "origin/main")
        print("an earlier unpushed commit of this task no longer fits origin/main: dropped, today's read replaces it")
    return git("rev-parse", "HEAD").stdout != before


def own_commit(sha):
    """True for a commit this task made: a "pc:" (or older "workday:") message, touching only its files."""
    subject = git("log", "-1", "--format=%s", sha).stdout.strip()
    paths = [p for p in git("show", "--name-only", "--format=", sha).stdout.splitlines() if p.strip()]
    return subject.startswith(("pc: ", "workday: ")) and bool(paths) and all(OURS_RE.search(p) for p in paths)


def rescue():
    """The collector's code does not even load: say so in the log and, for a task with a checkout of its own, fetch
    the newest code and start again with that. Without this a broken update could never be repaired from GitHub."""
    argv = sys.argv[1:]

    def value(flag):
        return argv[argv.index(flag) + 1] if flag in argv[:-1] else ""

    if value("--log"):
        sys.stdout = sys.stderr = open(value("--log"), "a", encoding="utf-8", buffering=1)
    print("--- %s: the collector's code does not load\n%s" % (time.strftime("%Y-%m-%d %H:%M"), traceback.format_exc()))
    if "--publish" not in argv or "--updated" in argv:
        return 1
    try:
        if not update_checkout(["-c", "user.name=" + value("--author-name"), "-c", "user.email=" + value("--author-email")]):
            return 1
    except SystemExit as stop:
        print("stopped: %s" % stop)
        return 1
    return subprocess.call([sys.executable, os.path.abspath(__file__)] + argv + ["--updated"])


try:
    import run  # noqa: E402
    from engine import sources  # noqa: E402
    from engine.country import ACTIVE as HERE, COUNTRIES  # noqa: E402
    from engine.http import Http  # noqa: E402
    from engine.util import DUBAI, clean, job_key, today_dubai  # noqa: E402
except Exception:
    if __name__ != "__main__":
        raise
    sys.exit(rescue())

FILE = "latest_workday.md"
BAYT_FILE = "latest_bayt.md"
ROLES_FILE = run.PC_FILE  # the same roles as records, for the main run to merge into its list
FILES = (FILE, BAYT_FILE, ROLES_FILE)
# Seconds for a country after the first, since the scheduled task ends after 30 minutes. It stops asking by itself
# and saves what it has, so that the next day goes on from there; two minutes later it is stopped from outside.
OTHER_COUNTRY_LIMIT = 12 * 60
IN = "" if HERE.key == "uae" else " in %s" % HERE.label
TABLE = ["| # | New | Role | Employer | City | Lane | Posted | Found on | Notes |", "|---|---|---|---|---|---|---|---|---|"]
# Bayt's career levels in the words the collector's level rule knows (LinkedIn's)
BAYT_LEVELS = {"entry level": "entry level", "mid career": "mid-senior level", "management": "director",
               "executive/director": "director", "senior executive": "director", "student/internship": "internship"}
BAYT_PAUSE = (8, 15)  # seconds between two Bayt searches


def paths_of(country):
    """The files this script writes for a country, as git names them."""
    return tuple("/".join((country.data_label, name)) for name in FILES)


def load(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def save(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


def check(raw, state_dir, today, http=None, health=None):
    """The collector's checks on one source's postings, as records for a file. With http, employer
    job pages are read for their descriptions (each once, then remembered)."""
    candidates = []
    for j in raw:
        family, cv, level = run.prefilter(j)
        if family is None:
            continue
        j.update(family=family, cv=cv, seniority=level, key=job_key(j["employer"], j["title"]))
        candidates.append(j)
    cache = load(os.path.join(state_dir, "cache.json"), {})
    if http is not None:
        with contextlib.redirect_stdout(io.StringIO()):
            run.fetch_details(http, candidates, cache, health if health is not None else {})
    kept, dropped = {}, {}
    for j in candidates:
        why = run.final_checks(j, today, cache)
        if why:
            dropped[why] = dropped.get(why, 0) + 1
        else:
            kept.setdefault(j["key"], j)
    seen = load(os.path.join(state_dir, "seen.json"), {})
    records = []
    for key, j in kept.items():
        first = seen.setdefault(key, str(today))
        j.update(first_seen=first, last_seen=str(today), is_new=first == str(today))
        run.finish(j, cache)
        records.append(run.to_record(j))
    save(os.path.join(state_dir, "cache.json"), cache)
    save(os.path.join(state_dir, "seen.json"), seen)
    print("%d postings, %d fit a lane, %d pass every check; dropped after reading: %s"
          % (len(raw), len(candidates), len(records), dropped or "none"))
    return records


def read(employers, state_dir, today):
    """Ask every Workday employer, apply the collector's checks. Returns (records, answered, refused)."""
    http, health = Http(min_interval=1.0), {}
    if HERE.key != "uae":
        http.deadline = time.time() + OTHER_COUNTRY_LIMIT
    tasks = [("workday:%s" % e["name"], lambda e=e: sources.workday(http, e)) for e in employers]
    with contextlib.redirect_stdout(io.StringIO()):
        raw = run.run_tasks(tasks, health)
    answered = sorted(k.split(":", 1)[1] for k, v in health.items() if v.get("ok"))
    refused = {k.split(":", 1)[1]: (v.get("error") or "no answer")[:90] for k, v in health.items() if not v.get("ok")}
    print("Workday:", end=" ")
    return check(raw, state_dir, today, http, health), answered, refused


def bayt_jobs(posts, query):
    """JobSpy's Bayt results as the collector's postings. A Bayt card states the years of experience
    ("2-5 Years") and the career level; they stand in for the description the cards leave out."""
    jobs = []
    for p in posts:
        years = clean(getattr(p, "experience_range", None))
        level = clean(getattr(p, "job_level", None)).lower()
        place = p.location.display_location() if getattr(p, "location", None) else ""
        job = {"source": "jobspy:bayt", "source_type": "bayt", "sector": "", "query": query,
               "employer": clean(getattr(p, "company_name", None) or getattr(p, "company", None)),
               "title": clean(p.title), "location": clean(place), "posted": getattr(p, "date_posted", None),
               "url": p.job_url, "desc": ("Experience: %s." % years) if years else ""}
        if level:
            job["_level"] = BAYT_LEVELS.get(level, level)
        jobs.append(job)
    return jobs


def read_bayt(queries, state_dir, today):
    """Run the Bayt searches one after another; the first refusal ends them. Returns
    (records, answered, refused) with refused as {search: reason}."""
    sys.modules.setdefault("pandas", types.ModuleType("pandas"))  # Bayt needs none, and this PC blocks its DLL
    from jobspy.bayt import Bayt
    from jobspy.model import ScraperInput, Site

    raw, answered, refused = [], [], {}
    for n, query in enumerate(queries):
        if n:
            time.sleep(random.uniform(*BAYT_PAUSE))
        scraper = Bayt()
        try:
            found = scraper.scrape(ScraperInput(site_name=[Site.BAYT], search_term=query, location=HERE.bayt_place,
                                                results_wanted=25))
            posts = found.jobs if hasattr(found, "jobs") else found
            error = getattr(scraper, "error", None)
        except Exception as e:  # one failing search must not stop the file
            posts, error = [], "%s: %s" % (type(e).__name__, e)
        if error and not posts:
            refused[query] = clean(error)[:90]
            if sources.BLOCKED_RE.search(error):
                for later in queries[n + 1:]:
                    refused[later] = "not asked: Bayt refused the search before it"
                break
            continue
        answered.append(query)
        raw += bayt_jobs(posts, query)
    print("Bayt:", end=" ")
    return check(raw, state_dir, today), answered, refused


def arrange(rows):
    """Rows in latest.md's order: data and tech roles, then the wider net, each newest first, best fit
    first within a day."""
    return (run.newest_first(r for r in rows if r["track"] == "core") +
            run.newest_first(r for r in rows if r["track"] == "wide"))


def tables(records, github_keys, today):
    """The roles the main list lacks first, then the ones it has."""
    missing = arrange([r for r in records if r["key"] not in github_keys])
    listed = arrange([r for r in records if r["key"] in github_keys])
    lines = ["## Not in latest.md (%d)" % len(missing), ""] + TABLE
    lines += [run.table_row(i, r, today) for i, r in enumerate(missing, 1)]
    lines += ["", "## Also in latest.md (%d)" % len(listed), ""] + TABLE
    lines += [run.table_row(i, r, today) for i, r in enumerate(listed, 1)]
    return lines


def render(records, github_keys, answered, total, refused, read_at, today):
    """data/latest_workday.md."""
    lines = [
        "# Workday roles%s, read from a PC" % IN, "", "<!-- read: %s -->" % read_at,
        "Workday answers \"too many requests\" to the servers this collector runs on, so its employers are read "
        "from the repository owner's PC instead: the same client, pace and filters as [latest.md](latest.md), on "
        "days that PC is on. Read %s Dubai time: %d of %d employers answered, %d roles pass the filters. 🆕 marks "
        "a role read for the first time that day." % (read_at, answered, total, len(records)), ""]
    if refused:
        lines += ["**Did not answer:** " + "; ".join("%s (%s)" % (k, run.md_escape(v)) for k, v in sorted(refused.items())), ""]
    return "\n".join(lines + tables(records, github_keys, today)) + "\n"


def render_bayt(records, github_keys, answered, total, refused, read_at, today):
    """data/latest_bayt.md."""
    lines = [
        "# Bayt roles%s, read from a PC" % IN, "", "<!-- read: %s -->" % read_at,
        "Bayt refuses the servers this collector runs on, so its searches are run from the repository owner's PC "
        "instead, on days that PC is on, with the filters of [latest.md](latest.md). Bayt's cards state the years "
        "of experience and the career level, which the filters use; the full descriptions are not read. Read %s "
        "Dubai time: %d of %d searches answered (%s), %d roles pass the filters. 🆕 marks a role read for the "
        "first time that day." % (read_at, len(answered), total, ", ".join(answered) or "none", len(records)), ""]
    if refused:
        lines += ["**Not answered:** " + "; ".join("%s (%s)" % (k, run.md_escape(v)) for k, v in refused.items()), ""]
    return "\n".join(lines + tables(records, github_keys, today)) + "\n"


def render_idle(ok, total, last_read):
    """data/latest_workday.md on a day when the collector's own run read Workday."""
    return "\n".join([
        "# Workday roles%s, read from a PC" % IN, "", "<!-- read: %s -->" % (last_read or "never"),
        "The collector's own run reads Workday again (%d of %d employers answered it), so those roles are in "
        "[latest.md](latest.md) and this file is not being refreshed. Last read from a PC: %s."
        % (ok, total, last_read or "never")]) + "\n"


def publish(name, email, stamp, country=HERE):
    """Commit a country's files and push them, with whatever an earlier run could not push; a push that lost a race is
    rebased and tried again."""
    who = ["-c", "user.name=" + name, "-c", "user.email=" + email]
    paths = [p for p in paths_of(country) if os.path.exists(os.path.join(REPO, *p.split("/")))]
    if not paths:
        print("nothing was written for %s, nothing pushed" % country.label)
        return
    git("add", *paths)
    if git("diff", "--cached", "--quiet", check=False).returncode:
        what = "Workday and Bayt" if country.key == "uae" else "Workday, %s" % country.label
        git(*who, "commit", "--quiet", "-m", "pc: %s, %s Dubai" % (what, stamp))
    elif not git("rev-list", "origin/main..HEAD").stdout.strip():
        print("nothing changed, nothing pushed")
        return
    for _ in range(3):
        if git("push", "--quiet", "origin", "HEAD:main", check=False).returncode == 0:
            print("pushed %s" % ", ".join(paths))
            return
        git("fetch", "--quiet", "origin", "main")
        if git(*who, "rebase", "--quiet", "origin/main", check=False).returncode:
            git("rebase", "--abort", check=False)  # somebody changed the same file on GitHub: the next run sorts it out
            break
    raise SystemExit("could not push; the commit stays in this checkout")


def write(name, text):
    os.makedirs(run.DATA, exist_ok=True)  # a country's first read may come before its first run on GitHub
    with open(os.path.join(run.DATA, name), "w", encoding="utf-8") as fh:
        fh.write(text)
    print("written: %s/%s" % (HERE.data_label, name))


def read_other(country, args):
    """Read another country in a process of its own (a process collects for one country), without git."""
    argv = [sys.executable, os.path.abspath(__file__), "--state", args.state]
    argv += ["--log", args.log] * bool(args.log) + ["--force"] * args.force + ["--no-bayt"] * args.no_bayt
    sys.stdout.flush()
    try:
        return subprocess.call(argv, env=dict(os.environ, COUNTRY=country.key), timeout=OTHER_COUNTRY_LIMIT + 120,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        print("%s took more than %d minutes and was stopped" % (country.label, OTHER_COUNTRY_LIMIT // 60))
        return 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read Workday and Bayt from this PC into files of their own")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--author-name")
    ap.add_argument("--author-email")
    ap.add_argument("--state", default=os.path.join(REPO, ".workday-state"))
    ap.add_argument("--log")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-bayt", action="store_true")
    ap.add_argument("--updated", action="store_true", help=argparse.SUPPRESS)  # the checkout is already current
    argv = sys.argv[1:] if argv is None else argv
    args = ap.parse_args(argv)
    args.refused = False  # set by read_country when Workday refuses this PC
    if args.log:
        sys.stdout = sys.stderr = open(args.log, "a", encoding="utf-8", buffering=1)
    print("--- %s%s" % (datetime.now(DUBAI).strftime("%Y-%m-%d %H:%M"), IN))
    # this process reads its own country; with none asked for, the others follow, each in its own process
    others = [] if os.environ.get("COUNTRY") else [c for c in COUNTRIES.values() if c.key != HERE.key]
    try:
        if args.publish and not (args.author_name and args.author_email):
            raise SystemExit("--publish needs --author-name and --author-email")
        if args.publish and not args.updated:
            if update_checkout(["-c", "user.name=" + args.author_name, "-c", "user.email=" + args.author_email]):
                # this process loaded the filters before the update: the new ones run in a fresh process
                print("checkout updated to %s: running again with its code" % git("rev-parse", "--short", "HEAD").stdout.strip())
                sys.stdout.flush()
                return subprocess.call([sys.executable, os.path.abspath(__file__)] + list(argv) + ["--updated"])
        status = 0
        for country in [HERE] + others:  # one country's trouble must not cost the next one its read
            if country is not HERE and args.refused:
                print("Workday refused the read before: it is not asked for %s today" % country.label)
                status = 1
                continue
            try:
                failed = read_country(args) if country is HERE else read_other(country, args)
            except Exception:
                traceback.print_exc()
                failed = 1
            status = status or failed
            if args.publish:
                try:
                    publish(args.author_name, args.author_email, datetime.now(DUBAI).strftime("%Y-%m-%d %H:%M"), country)
                except SystemExit as stop:
                    print("%s: %s" % (country.label, stop))
                    status = 1
        return status
    except SystemExit as stop:
        print("stopped: %s" % stop)
        return 1
    except Exception:
        traceback.print_exc()
        return 1


def read_country(args):
    """Read this process's country and write its files. Returns the exit code: 1 when a source answered
    too little for its file to be refreshed."""
    state_dir = os.path.join(args.state, *HERE.folder)
    os.makedirs(state_dir, exist_ok=True)
    today, status = today_dubai(), 0
    github_keys = {r["key"] for r in load(os.path.join(run.DATA, "latest.json"), {}).get("jobs", [])}
    state_path = os.path.join(state_dir, "state.json")
    state = load(state_path, {})
    roles = load(os.path.join(run.DATA, ROLES_FILE), {})
    if not isinstance(roles, dict):  # a damaged file is rewritten from today's reads
        roles = {}

    # Workday
    t0 = time.time()
    employers = run.load_yaml("employers.yaml").get("workday") or []
    health = load(os.path.join(run.DATA, "health.json"), {}).get("sources", {})
    on_github = sum(1 for e in employers if health.get("workday:%s" % e["name"], {}).get("ok"))
    if employers and on_github * 5 >= len(employers) * 4 and not args.force:
        print("the collector's own run read Workday (%d of %d): nothing asked from here" % (on_github, len(employers)))
        write(FILE, render_idle(on_github, len(employers), state.get("last_read")))
        roles.pop("workday", None)
    elif employers:
        records, answered, refused = read(employers, state_dir, today)
        print("%d of %d Workday employers answered in %.0fs" % (len(answered), len(employers), time.time() - t0))
        # one "too many requests" is Workday's for every employer: the next country is not asked today
        args.refused = any("429" in why for why in refused.values())
        if len(answered) * 2 < len(employers):
            print("too few answered: %s is left as it was. %s" % (FILE, dict(list(refused.items())[:3])))
            status = 1
        else:
            read_at = datetime.now(DUBAI).strftime("%Y-%m-%d %H:%M")
            write(FILE, render(records, github_keys, len(answered), len(employers), refused, read_at, today))
            state["last_read"] = read_at
            # the employers that answered: a role of theirs missing from this read has closed
            roles["workday"] = {"read": read_at, "jobs": records, "answered": answered}

    # Bayt, once a day: its searches count towards the 30 job-site searches a day
    queries = run.load_yaml("search.yaml").get("pc_bayt") or []
    if queries and args.no_bayt:
        print("Bayt left out (--no-bayt)")
    elif queries and state.get("bayt_tried") == str(today) and not args.force:
        print("Bayt was already asked today: not asked again (--force to ask anyway)")
    elif queries:
        state["bayt_tried"] = str(today)
        save(state_path, state)
        t0 = time.time()
        records, answered, refused = read_bayt(queries, state_dir, today)
        print("%d of %d Bayt searches answered in %.0fs%s" % (len(answered), len(queries), time.time() - t0,
                                                              "; refused: %s" % refused if refused else ""))
        if answered:
            read_at = datetime.now(DUBAI).strftime("%Y-%m-%d %H:%M")
            write(BAYT_FILE, render_bayt(records, github_keys, answered, len(queries), refused, read_at, today))
            state["bayt_read"] = read_at
            roles["bayt"] = {"read": read_at, "jobs": records}
        else:
            print("Bayt answered no search: %s is left as it was" % BAYT_FILE)
            status = 1
    save(state_path, state)
    if roles or os.path.exists(os.path.join(run.DATA, ROLES_FILE)):  # none yet after a first read that failed
        run.save_json(ROLES_FILE, roles)
        print("written: %s/%s" % (HERE.data_label, ROLES_FILE))
    return status


if __name__ == "__main__":
    sys.exit(main())
