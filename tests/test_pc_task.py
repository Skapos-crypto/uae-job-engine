"""The scheduled task's bad days, offline: a repository on disk stands in for GitHub and made-up postings for Workday.
Every day here is a real run of tools/workday_from_pc.py, started as the task starts it. Needs git.
Run: python -m tests.test_pc_task   (about a minute)"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WHO = ("Task Owner", "owner@example.com")
STUB = '''

def workday(http, emp):  # for tests/test_pc_task.py: no network
    import os
    country, mode = os.environ.get("COUNTRY") or "uae", os.environ.get("STUB", "")
    with open(os.environ["STUBLOG"], "a") as fh:
        fh.write(country + "\\n")
    if mode == "refuse" or (mode == "partial" and emp["name"] == "Zeta"):
        raise RuntimeError("429 Client Error: Too Many Requests")
    return [{"source": "workday:" + emp["name"], "source_type": "employer", "employer": emp["name"], "sector": "",
             "title": "Junior Data Analyst " + os.environ["TAG"], "url": "https://x.example/" + emp["name"], "desc": "Fresh graduates welcome.",
             "location": "Cairo, Egypt" if country == "egypt" else "Dubai, United Arab Emirates", "posted": relative_posted("Posted Today")}], {}
'''
EMPLOYERS = {"": ("Alpha", "Beta", "Zeta"), "egypt": ("Nile", "Delta")}
OURS = ["data/%slatest_workday.md" % c for c in ("", "egypt/")] + ["data/%spc_roles.json" % c for c in ("", "egypt/")]


class World:
    """origin: GitHub. dev: anybody's clone. pub: the checkout the task keeps for itself."""

    def __init__(self):
        self.dir = tempfile.mkdtemp()
        self.origin, self.dev, self.pub = (os.path.join(self.dir, x) for x in ("origin.git", "dev", "pub"))
        self.log, self.asked = os.path.join(self.dir, "task.log"), os.path.join(self.dir, "asked.txt")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.origin], check=True)
        subprocess.run(["git", "clone", "-q", self.origin, self.dev], check=True, capture_output=True)
        self.git(self.dev, "checkout", "-q", "-b", "main", ok=False)
        for where in (self.dev,):
            self.git(where, "config", "user.name", "dev")
            self.git(where, "config", "user.email", "dev@example.com")
        for name in ("engine", "tools"):
            shutil.copytree(os.path.join(ROOT, name), os.path.join(self.dev, name), ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(os.path.join(ROOT, "run.py"), self.dev)
        self.write(".gitignore", "__pycache__/\n")
        self.edit("tools/workday_from_pc.py", "GIT_TRIES, GIT_WAIT = 3, 30", "GIT_TRIES, GIT_WAIT = 3, 0")
        self.write("engine/sources.py", self.read("engine/sources.py") + STUB)
        for country, names in EMPLOYERS.items():
            self.write("config/%s/employers.yaml" % country, "workday:\n" + "".join("  - {name: %s, tenant: x, wd: wd1, site: x}\n" % n for n in names))
            self.write("config/%s/search.yaml" % country, "pc_bayt: []\n")
            self.write("data/%s/latest.json" % country, json.dumps({"generated": {}, "jobs": []}))
        self.push("code")
        subprocess.run(["git", "clone", "-q", self.origin, self.pub], check=True, capture_output=True)

    def git(self, where, *args, ok=True):
        p = subprocess.run(["git", "-C", where] + list(args), capture_output=True, text=True, encoding="utf-8")
        assert not ok or p.returncode == 0, (args, p.stderr)
        return p.stdout

    def read(self, name, where=None):
        with open(os.path.join(where or self.dev, *name.split("/")), encoding="utf-8") as fh:
            return fh.read()

    def write(self, name, text, where=None):
        path = os.path.join(where or self.dev, *[x for x in name.split("/") if x])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    def edit(self, name, old, new):
        text = self.read(name)
        assert old in text, (name, old)
        self.write(name, text.replace(old, new))

    def push(self, message):
        """A commit from elsewhere reaches GitHub."""
        self.git(self.dev, "add", "-A")
        self.git(self.dev, "commit", "-q", "-m", message)
        self.git(self.dev, "pull", "-q", "--rebase", "origin", "main", ok=False)
        self.git(self.dev, "push", "-q", "origin", "HEAD:main")

    def update(self, message):
        self.git(self.dev, "pull", "-q", "--rebase", "origin", "main")
        self.write("engine/note.py", '"""%s"""\n' % message)
        self.edit("run.py", '#!/usr/bin/env python3\n', '#!/usr/bin/env python3\n# %s\n' % message)
        self.push(message)

    def task(self, day, **env):
        """One day's start of the task: (exit code, what it logged)."""
        before = os.path.getsize(self.log) if os.path.exists(self.log) else 0
        env = dict({k: v for k, v in os.environ.items() if k not in ("COUNTRY", "GIT_DIR", "STUB")}, STUBLOG=self.asked, TAG="ABCDEFG"[day], **env)
        code = subprocess.run([sys.executable, os.path.join(self.pub, "tools", "workday_from_pc.py"), "--publish", "--author-name", WHO[0],
                               "--author-email", WHO[1], "--state", os.path.join(self.dir, "state"), "--log", self.log], env=env).returncode
        with open(self.log, encoding="utf-8") as fh:
            fh.seek(before)
            return code, fh.read()

    def outage(self, on):
        """GitHub takes no push."""
        self.write("hooks/pre-receive", "#!/bin/sh\nexit %d\n" % on, self.origin)
        os.chmod(os.path.join(self.origin, "hooks", "pre-receive"), 0o755)

    def lock(self):
        path = os.path.join(self.pub, ".git", "index.lock")
        open(path, "w").close()
        os.utime(path, (time.time() - 86400,) * 2)

    def published(self, day):
        """Whether GitHub has both countries' read of that day, whole, and the task's checkout is level with it."""
        for name in OURS[2:]:
            jobs = json.loads(self.git(self.origin, "show", "main:" + name))["workday"]["jobs"]
            if not all(j["title"].endswith(" " + "ABCDEFG"[day]) for j in jobs):
                return False
        self.git(self.pub, "fetch", "-q")
        return self.git(self.pub, "status", "--porcelain") == "" and self.git(self.pub, "rev-parse", "HEAD") == self.git(self.pub, "rev-parse", "origin/main")

    def close(self):
        def force(fn, path, _):
            os.chmod(path, stat.S_IWRITE)
            fn(path)
        shutil.rmtree(self.dir, onerror=force)


def ordinary_days(w):
    assert w.task(0)[0] == 0 and w.published(0)
    w.update("new code")
    code, said = w.task(1)
    assert code == 0 and "running again with its code" in said and w.published(1), said
    log = w.git(w.origin, "log", "--format=%an|%ae|%cn|%ce|%s", "main").splitlines()
    mine = [x for x in log if "|pc: " in x]
    assert len(mine) == 4 and all(x.startswith("|".join(WHO + WHO)) for x in mine), log
    assert mine[0].split("|")[4].startswith("pc: Workday, Egypt, ") and mine[1].split("|")[4].startswith("pc: Workday and Bayt, "), mine


def stopped_after_writing(w):
    """Half-written files, once only on disk and once already staged, on a day when Workday refuses."""
    w.task(0)
    for day, staged in ((1, False), (2, True)):
        for name in OURS:
            w.write(name, "{half", w.pub)
        if staged:
            w.git(w.pub, "add", "data")
        assert w.task(day, STUB="refuse")[0] == 1
        assert w.published(0), "a leftover was published"


def stopped_in_git(w):
    """The PC was shut down while git had the checkout's index locked."""
    w.task(0)
    w.lock()
    w.update("new code")
    code, said = w.task(1)
    assert code == 0 and "removed" in said and w.published(1), said


def stopped_while_updating(w):
    """... and while git was bringing a new version in: some files new, some old, one not known to git."""
    w.task(0)
    w.update("new code")
    for name in ("run.py", "engine/note.py"):
        w.write(name, w.read(name), w.pub)
    w.write("engine/util.py", w.read("engine/util.py")[:5000], w.pub)  # cut in the middle of a file: it does not load
    w.lock()
    os.rename(w.origin, w.origin + ".away")  # no network yet when the PC wakes up
    code, said = w.task(1)
    assert code == 1 and "removed" in said, said
    os.rename(w.origin + ".away", w.origin)
    w.git(w.dev, "rm", "-q", "engine/note.py")  # the next version no longer has the file the last one brought
    w.push("without it")
    code, said = w.task(2)
    assert code == 0 and "cut short" in said and w.published(2), said
    assert w.task(3)[0] == 0 and w.published(3)


def stopped_just_after(w):
    """... or a moment later: every file is new, the lock is gone, the branch has not moved."""
    w.task(0)
    w.update("new code")
    w.git(w.pub, "fetch", "-q")
    w.git(w.pub, "checkout", "-q", "origin/main", "--", ".")
    code, said = w.task(1)
    assert code == 0 and "cut short" in said and w.published(1), said


def same_file_changed_on_github(w):
    """Somebody edits one of the task's files on GitHub: while the task runs, and while a commit of it waits."""
    w.task(0)
    w.git(w.dev, "pull", "-q", "--rebase", "origin", "main")
    here = w.dir.replace("\\", "/")
    w.write("hooks/pre-push", '#!/bin/sh\nif [ ! -f "{0}/raced" ]; then touch "{0}/raced"; cd "{0}/dev" && echo x > data/latest_workday.md && '
            'git commit -qam "an edit" && git push -q origin HEAD:main; fi\n'.format(here), os.path.join(w.pub, ".git"))
    os.chmod(os.path.join(w.pub, ".git", "hooks", "pre-push"), 0o755)
    assert w.task(1)[0] == 1
    code, said = w.task(2)
    assert code == 0 and "dropped" in said and w.published(2), said
    w.outage(1)
    assert w.task(3)[0] == 1
    w.outage(0)
    w.git(w.dev, "pull", "-q", "--rebase", "origin", "main")
    w.write("data/latest_workday.md", "switched off\n")
    w.push("an edit")
    code, said = w.task(4)
    assert code == 0 and w.published(4), said


def yesterday_unpushed(w):
    """Yesterday's commits could not be pushed and today Workday refuses: they still go out."""
    w.task(0)
    w.outage(1)
    code, said = w.task(1)
    assert code == 1 and "the commit stays" in said and not w.published(1), said
    w.outage(0)
    code, said = w.task(2, STUB="refuse")
    assert code == 1 and w.published(1), said


def refused_half_way(w):
    """Workday stops answering after the first employers: what was read goes out, and Egypt is not asked."""
    code, said = w.task(0, STUB="partial")
    assert code == 1 and "it is not asked for Egypt today" in said, said
    with open(w.asked) as fh:
        assert "egypt" not in fh.read()
    assert len(json.loads(w.git(w.origin, "show", "main:data/pc_roles.json"))["workday"]["jobs"]) == 2


def broken_update(w):
    """An update that does not load arrives while a commit waits; the repair still gets in by itself."""
    w.task(0)
    w.outage(1)
    w.task(1)
    w.outage(0)
    good = w.read("engine/util.py")
    w.write("engine/util.py", good + "\n(\n")
    w.push("broken")
    code, said = w.task(2)
    assert code and "does not load" in said, said
    w.write("engine/util.py", good)
    w.push("repaired")
    code, said = w.task(3)
    assert code == 0 and w.published(3), said


def somebody_elses_work(w):
    """A checkout with anybody else's changes or commits is refused, and left as it is."""
    w.task(0)
    w.write("run.py", w.read("run.py", w.pub) + "# mine\n", w.pub)
    code, said = w.task(1)
    assert code == 1 and "other changes" in said and w.read("run.py", w.pub).endswith("# mine\n"), said
    w.git(w.pub, "-c", "user.name=x", "-c", "user.email=x@example.com", "commit", "-qam", "mine")
    head = w.git(w.pub, "rev-parse", "HEAD")
    w.lock()  # not even when a git command of theirs was stopped
    code, said = w.task(2)
    assert code == 1 and "not its own" in said and w.git(w.pub, "rev-parse", "HEAD") == head, said
    # ... or while they are in the middle of a rebase
    w.update("another version of the same line")
    w.git(w.dev, "pull", "-q", "--rebase", "origin", "main")
    w.write("run.py", w.read("run.py") + "# theirs\n")
    w.push("the same line")
    w.git(w.pub, "fetch", "-q")
    w.git(w.pub, "-c", "user.name=x", "-c", "user.email=x@example.com", "rebase", "-q", "origin/main", ok=False)
    w.write("run.py", "solved by hand\n", w.pub)
    code, said = w.task(3)
    assert code and "rebasing" in said and w.read("run.py", w.pub) == "solved by hand\n", said


DAYS = (ordinary_days, stopped_after_writing, stopped_in_git, stopped_while_updating, stopped_just_after, same_file_changed_on_github,
        yesterday_unpushed, refused_half_way, broken_update, somebody_elses_work)


def rehearse(days):
    world = World()
    try:
        days(world)
    except Exception as e:  # which of them, with its reason
        return "%s: %s: %s" % (days.__name__, type(e).__name__, e)
    finally:
        world.close()


def main():
    started = time.time()
    with ThreadPoolExecutor(max_workers=5) as ex:
        failed = [x for x in ex.map(rehearse, DAYS) if x]
    if failed:
        raise SystemExit("\n\n".join(failed))
    print("the PC task survives all %d kinds of bad day (%.0fs)" % (len(DAYS), time.time() - started))


if __name__ == "__main__":
    main()
