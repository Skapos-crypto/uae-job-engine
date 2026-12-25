#!/usr/bin/env python3
"""Collect one country's job postings from employer job systems and job sites, keep the junior
data / analytics / software / AI / IT roles and the wider net's, dedupe them, and write latest.*.

COUNTRY=uae (default): config/ and data/. COUNTRY=egypt: config/egypt/ and data/egypt/ (engine/country.py).
FULL_RUN=1 (default): everything, including JobSpy sites and the weekly board probe.
FULL_RUN=0: employer job systems and known boards only (the morning refresh and every code push).
"""
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import yaml

from engine import portals, sources
from engine.country import ACTIVE as HERE
from engine.country import COUNTRIES
from engine.http import Http, LeftAlone
from engine.job_boards import JOB_BOARDS
from engine.util import (DUBAI, FACTS_VERSION, GRAD_TITLE_RE, INTERN_RE, LANGUAGE_REACH, NO_SPONSOR_RE, OWN_VISA_RE,
                         REPOSTER_RE, SOURCE_RANK, TITLE_NO_VISA_RE,
                         city_of, classify, elsewhere, employer_names, evidence, fresh_ok, gender_restricted, in_country,
                         is_agency, job_key, language_match, min_years, named_employer, nationals, newcomer_years,
                         other_discipline, parse_date, public_text, score, selling_role, seniority, today_dubai, track_of,
                         years_top)

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data", *HERE.folder)
OUTSIDE = "not-%s" % HERE.key  # the rejection reason of a posting in another country ("not-uae")
AGGREGATOR_TYPES = {"indeed", "linkedin", "google", "bayt"} | set(JOB_BOARDS)
PRIVATE_TEXT = set(JOB_BOARDS)  # boards whose postings' words are read for the filters and never written to data/
STALE_DAYS = 21          # aggregator postings older than this are dropped
EMPLOYER_STALE_DAYS = 120  # employer and board postings older than this are dropped: evergreen ads, not openings
KEEP_DAYS = 7            # a role stays in the list this long after it was last seen (the carry-over step in main)
STREAK_SHOW_DAYS = 3     # a failing source that has not run for this long leaves the status panel
FORGET_DAYS = 60         # forget dedupe history after this long
MAX_DETAILS = 600        # cap on full-description fetches per run (each page is read once, then cached)
PROBE_EVERY_DAYS = 6
WORKERS = 32             # threads only wait their turn: the Http client allows one request per host at a time
REJECTED_PER_REASON = 60
STUCK_AFTER = 3          # failed runs in a row before a source is called out in the status panel
MAX_YEARS = 2            # roles asking for more years of experience than this are dropped; unspecified stays
TOO_MANY_YEARS = "%d+ years" % (MAX_YEARS + 1)
WIDE_MAX_YEARS = 0       # the wider net: a role that asks for any years of experience is dropped (30 Nov 2026)
WIDE_TOO_MANY_YEARS = "%d+ years" % (WIDE_MAX_YEARS + 1)
WIDE_NAMED_MAX_YEARS = 1  # ... except at a named employer (engine.util.named_employer), where a year is allowed
WIDE_NAMED_TOO_MANY_YEARS = "%d+ years" % (WIDE_NAMED_MAX_YEARS + 1)
MID_CAREER = "mid-career"  # the wider net: a role the site itself labels mid-career or mid-senior
GENDER = "gender-restricted"    # an ad open to one gender only (engine.util.gender_restricted)
DISCIPLINE = "other-discipline"  # a data or tech title that belongs to another engineering trade
LANGUAGE = "other-language"     # a role that requires a language other than English and Arabic
DESC_REASONS = {"nationals-only", TOO_MANY_YEARS, WIDE_TOO_MANY_YEARS, WIDE_NAMED_TOO_MANY_YEARS, MID_CAREER,
                "no-sponsorship", GENDER, DISCIPLINE, LANGUAGE, "sales"}  # only a page gives these
SHARED_VERDICTS = {GENDER, LANGUAGE}  # what a description says against a role in either list
PC_FILE = "pc_roles.json"  # the roles tools/workday_from_pc.py read from a PC, merged into the list
PC_FRESH_DAYS = 3        # a PC read older than this is no longer merged: its rows age out like any carried row
LINKS_KEEP_DAYS = 30     # how long an employer's job-system link seen on Indeed stays in direct_links.json
SEARCHED = os.path.join(ROOT, ".job-sites-searched")  # left by a run that starts to search the job sites, for
#                          engine/when.py --searched: if this run then fails, the day's searches are still spent
SITE_NAMES = {"linkedin": "LinkedIn", "indeed": "Indeed", "bayt": "Bayt", "google": "Google", "wuzzuf": "Wuzzuf",
              "egyincs": "Egyincs", "freehire": "freehire"}


def log(msg):
    print(msg, flush=True)


def load_json(name, default):
    path = os.path.join(DATA, name)
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_seen():
    """seen.json re-keyed with the current job_key, so a change to how jobs are matched never
    makes known jobs new again: entries that now share a key keep the earliest first_seen."""
    seen = {}
    for v in load_json("seen.json", {}).values():
        k = job_key(v.get("employer"), v.get("title"))
        if k in seen:
            v = dict(v, first_seen=min(seen[k]["first_seen"], v["first_seen"]),
                     last_seen=max(seen[k]["last_seen"], v["last_seen"]))
        seen[k] = v
    return seen


def save_json(name, obj):
    os.makedirs(os.path.dirname(os.path.join(DATA, name)), exist_ok=True)
    with open(os.path.join(DATA, name), "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1, default=str)


def load_yaml(name):
    with open(os.path.join(ROOT, "config", *HERE.folder, name), encoding="utf-8") as fh:
        return yaml.safe_load(fh)


# ---------------------------------------------------------------- collection

def timed(fn):
    """Run fn and return (fn(), ms), with the time taken attached to any exception as .ms."""
    started = time.time()
    try:
        return fn(), int((time.time() - started) * 1000)
    except Exception as e:
        e.ms = int((time.time() - started) * 1000)
        raise


def run_tasks(tasks, health, workers=WORKERS):
    """tasks: list of (source_id, callable). Returns list of raw jobs."""
    raw = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(timed, fn): sid for sid, fn in tasks}
        for fut in as_completed(futs):
            sid = futs[fut]
            entry = {"ok": False, "fetched": 0}
            try:
                (jobs, meta), ms = fut.result()
                entry["ms"] = ms
                raw.extend(jobs)
                entry.update(ok=True, fetched=len(jobs), meta=meta)
                log("ok    %-38s %4d jobs" % (sid, len(jobs)))
            except LeftAlone as e:  # the host refused three times: this source was not asked at all
                entry.update(error=str(e)[:240], not_run=True, ms=getattr(e, "ms", None))
                log("skip  %-38s %s" % (sid, e))
            except sources.NotFound as e:
                entry.update(error=str(e), not_found=True, ms=getattr(e, "ms", None))
                log("404   %-38s %s" % (sid, e))
            except Exception as e:
                entry.update(error="%s: %s" % (type(e).__name__, str(e)[:240]), ms=getattr(e, "ms", None))
                log("FAIL  %-38s %s" % (sid, entry["error"]))
            health[sid] = entry
    return raw


HERE_JOBS = "%s_jobs" % HERE.key  # in discovered.json: a board's jobs in the country ("uae_jobs")


def probe_boards(http, slugs, known, health):
    """Try each slug on each startup ATS. Returns list of boards that answered."""
    tasks, hits = [], []
    for slug in slugs:
        for ats in sources.BOARD_FETCHERS:
            if (ats, slug) in known:
                continue
            board = {"token": slug, "ats": ats}
            tasks.append((ats, board))

    def attempt(ats, board):
        try:
            jobs, meta = sources.BOARD_FETCHERS[ats](http, board)
            return ats, board, jobs, None
        except Exception as e:
            return ats, board, [], e

    found_jobs = []
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for ats, board, jobs, err in ex.map(lambda t: attempt(*t), tasks):
            if err is None and jobs:  # empty boards are often dormant accounts
                here = sum(1 for j in jobs if in_country(j["location"]))
                hits.append({"ats": ats, "token": board["token"], "jobs": len(jobs), HERE_JOBS: here})
                found_jobs.extend(jobs)
                health["%s:%s" % (ats, board["token"])] = {"ok": True, "fetched": len(jobs), "probe": True}
    log("probe: %d candidates tried, %d boards answered" % (len(tasks), len(hits)))
    return hits, found_jobs


# the system a reader reads, as shown
PORTAL_NAMES = {"phenom_country": "phenom", "avature_folders": "avature", "avature_pipelines": "avature", "attrax_country": "attrax",
                "attrax_sitemap": "attrax", "sf_sitemap": "successfactors"}


def named(sid, found):
    """A reader's (jobs, meta) with every job under the source's own id, the one health.json knows it by."""
    for j in found[0]:
        j["source"] = sid
    return found


def collect(http, cfg, search, full, health):
    tasks = []
    for emp in cfg.get("oracle") or []:
        tasks.append(("oracle:%s" % emp["name"], lambda emp=emp: sources.oracle(http, emp)))
    for emp in cfg.get("workday") or []:
        tasks.append(("workday:%s" % emp["name"], lambda emp=emp: sources.workday(http, emp)))
    for kind in ("phenom", "successfactors", "jibe", "avature", "attrax"):
        for emp in cfg.get(kind) or []:
            fetch = getattr(sources, kind)
            tasks.append(("%s:%s" % (kind, emp["name"]), lambda emp=emp, fetch=fetch: fetch(http, emp)))
    for kind, fetch in portals.READERS.items():
        for emp in cfg.get(kind) or []:
            sid = "%s:%s" % (PORTAL_NAMES.get(kind, kind), emp["name"])
            tasks.append((sid, lambda emp=emp, fetch=fetch, sid=sid: named(sid, fetch(http, emp))))
    if cfg.get("ibm"):
        tasks.append(("ibm", lambda: portals.ibm(http, cfg["ibm"])))

    discovered = load_json("discovered.json", {"checked": None, "boards": []})
    checked = discovered.get("checked")
    probe_due = bool(full and cfg.get("probe") and (
        not checked or (today_dubai() - datetime.strptime(checked, "%Y-%m-%d").date()).days >= PROBE_EVERY_DAYS))
    boards = list(cfg.get("boards") or [])
    known = {(b["ats"], b["token"]) for b in boards}
    if not probe_due:
        # between probes, fetch only discovered boards that actually had jobs in the country
        for b in discovered.get("boards", []):
            if b.get(HERE_JOBS, 0) > 0 and (b["ats"], b["token"]) not in known:
                boards.append({"ats": b["ats"], "token": b["token"]})
    for b in boards:
        fetch = sources.BOARD_FETCHERS.get(b["ats"]) or portals.BOARDS[b["ats"]]
        tasks.append(("%s:%s" % (b["ats"], b["token"]), lambda b=b, fetch=fetch: fetch(http, b)))
    if cfg.get("amazon"):
        tasks.append(("amazon", lambda: sources.amazon(http)))
    if cfg.get("deriv"):
        tasks.append(("deriv", lambda: sources.deriv(http)))
    if cfg.get("emirates_group"):
        tasks.append(("emirates_group", lambda: sources.emirates_group(http)))

    if full:  # job boards with a reader of their own (engine/job_boards.py), searched once a day like the others
        streaks = load_json("streaks.json", {})
        for name, options in boards_on(search).items():
            options = dict({"days_missed": days_missed(streaks.get(name))}, **options)
            tasks.append((name, lambda name=name, options=options: JOB_BOARDS[name](http, options)))
        open(SEARCHED, "w").close()

    # JobSpy's sites share no host with the employer systems, so it runs alongside them
    with ThreadPoolExecutor(max_workers=1) as background:
        jobspy = background.submit(run_jobspy, search.get("jobspy") or {}, health) if full else None
        raw = run_tasks(tasks, health)
        if probe_due:
            # re-probe every candidate slug on every startup ATS; the result replaces the old list
            hits, jobs = probe_boards(http, cfg["probe"], known, health)
            raw.extend(jobs)
            save_json("discovered.json", {"checked": str(today_dubai()), "boards": hits})
        if jobspy:
            raw.extend(jobspy.result())
    return raw


def days_missed(streak):
    """The days since a job board was last read that no read covered: 0 when yesterday's run (or none ever) read it.
    A board read by date reaches back over them."""
    last = parse_date((streak or {}).get("last_ok"))
    return max(0, (today_dubai() - last).days - 1) if last else 0


def boards_on(search):
    """The job boards switched on in search.yaml (job_boards: {wuzzuf: true} or a dict of options), with their options."""
    return {name: opts if isinstance(opts, dict) else {} for name, opts in (search.get("job_boards") or {}).items()
            if opts and name in JOB_BOARDS}


def from_job_site(r):
    """Whether a role came from a job site, not from an employer's own system or board."""
    return r["source"].startswith("jobspy") or r.get("source_type") in AGGREGATOR_TYPES


def run_jobspy(sites, health):
    """Each site is its own host, so the sites run side by side; within a site the queries
    stay one at a time with pauses (sources.jobspy_site)."""
    if not sites:
        return []
    try:
        import jobspy  # noqa: F401  imported once here so a broken install fails cleanly, not per thread
    except Exception as e:
        for site in sites:
            health["jobspy:%s" % site] = {"ok": False, "fetched": 0, "error": "import: %s" % str(e)[:200]}
        log("FAIL  jobspy import: %s" % e)
        return []

    def one(site, queries):
        started = time.time()
        try:
            jobs, meta = sources.jobspy_site(site, queries, log)
            entry = {"ok": meta["queries_ok"] > 0, "fetched": len(jobs), "meta": meta}
            if meta["blocked"]:
                entry["blocked"] = meta["blocked"]
        except Exception as e:
            jobs, entry = [], {"ok": False, "fetched": 0, "error": str(e)[:240]}
        entry["ms"] = int((time.time() - started) * 1000)
        return site, jobs, entry

    raw = []
    with ThreadPoolExecutor(max_workers=len(sites)) as ex:
        for site, jobs, entry in ex.map(lambda kv: one(*kv), sites.items()):
            raw.extend(jobs)
            health["jobspy:%s" % site] = entry
            if "error" in entry:
                log("FAIL  jobspy:%s %s" % (site, entry["error"]))
            else:
                m = entry["meta"]
                log("jobspy %-8s %4d jobs (%d/%d queries ok, %d blocked, %d skipped)" % (
                    site, len(jobs), m["queries_ok"], m["queries"], m["blocked"], m.get("skipped", 0)))
    return raw


# ---------------------------------------------------------------- filtering

_KNOWN = None


def known():
    """The employer names config/employers.yaml knows (engine.util.employer_names), read once."""
    global _KNOWN
    if _KNOWN is None:
        _KNOWN = employer_names(load_yaml("employers.yaml"))
    return _KNOWN


def prefilter(job):
    """Cheap checks on title and location. Returns (family, cv, seniority) or (None, reason, None)."""
    if not job.get("title"):
        return None, "no-title", None
    if not in_country(job.get("location")):
        return None, OUTSIDE, None
    own_site = job.get("source_type") in ("employer", "ats")  # whose location field is the employer's own
    if elsewhere(job["title"]) and not (own_site and HERE.trust_own_sites):
        return None, "title-elsewhere", None
    if REPOSTER_RE.search(job.get("employer") or ""):
        return None, "reposting-site", None
    if HERE.visa and TITLE_NO_VISA_RE.search(job["title"]):  # "Mandatory: Own Visa": no sponsorship
        return None, "no-sponsorship", None
    family, cv = classify(job["title"])
    if family is None:
        return None, cv, None
    level = seniority(job["title"])
    if level == "senior":
        return None, "senior", None
    if gender_restricted(job["title"], ""):  # "Customer Service Executive (Female)"
        return None, GENDER, None
    if track_of(family) == "core" and other_discipline(job["title"]):  # "PLC/SCADA Automation Engineer"
        return None, DISCIPLINE, None
    too_many = years_too_many(family, min_years(job["title"]), named_employer(job, known()))
    if too_many:  # "Customer Service Agent (3 Years UAE Experience)"
        return None, too_many, None
    return family, cv, level


def years_too_many(family, years, named=False):
    """The rejection reason when a role asks for more years than its list allows, else None: up to
    MAX_YEARS for data and tech roles; in the wider net none at all, or one at a named employer."""
    if years is None:
        return None
    if track_of(family) == "wide":
        if named:
            return WIDE_NAMED_TOO_MANY_YEARS if years > WIDE_NAMED_MAX_YEARS else None
        return WIDE_TOO_MANY_YEARS if years > WIDE_MAX_YEARS else None
    return TOO_MANY_YEARS if years > MAX_YEARS else None


def is_internship(title):
    """An internship or another student placement by its title, in the words of the country's ads."""
    return bool(INTERN_RE.search(title) or (HERE.internships and HERE.student_re and HERE.student_re.search(title)))


def too_old(job, age):
    """True for a posting past its source's age limit. A graduate programme or trainee role on an
    employer's own site is exempt: one that is still listed is still open, however long ago it was posted.
    Not an internship, where a country keeps those: last summer's stay listed long after they are over."""
    if age is None:
        return False
    if job["source_type"] in AGGREGATOR_TYPES:
        return age > STALE_DAYS
    programme = job.get("family") == "graduate" or GRAD_TITLE_RE.search(job["title"])
    return age > EMPLOYER_STALE_DAYS and not (programme and not is_internship(job["title"]))


def text_verdict(family, title, text):
    """What a posting's own words say against it beyond years, nationals and visa: (gender, a required
    language, selling, discipline) as a rejection reason, or None."""
    if gender_restricted(title, text):
        return GENDER
    if language_match(text[:LANGUAGE_REACH]):  # only where the country's ads call for the check
        return LANGUAGE
    if track_of(family) == "wide" and selling_role(text):
        return "sales"
    if track_of(family) == "core" and other_discipline(title, text):
        return DISCIPLINE
    return next((reason for track, reason, rx, reach in HERE.desc_drops
                 if track in (None, track_of(family)) and rx.search(text[:reach])), None)


def finish(job, cache):
    """The marks that need the whole record: whether the employer is a named one, whether anybody read
    the posting's own words, and the score."""
    job["named_employer"] = named_employer(job, known())
    flags = [f for f in job.get("flags", []) if f != "unverified"]
    if not has_description(job, cache):
        flags.append("unverified")
    job["flags"] = flags
    job["score"] = score(job)


def detail_key(job):
    """Cache key for facts read from one posting's own page: its URL, not the job key, so a
    change to how jobs are matched never throws the cache away."""
    return "u:" + hashlib.sha1(job["url"].encode("utf-8")).hexdigest()[:16]


def cached_facts(cache, job):
    """Facts from an earlier full description, if they were worked out with today's patterns."""
    facts = cache.get(detail_key(job))
    return facts if facts and facts.get("v") == FACTS_VERSION else None


def older_facts(cache, job):
    """Facts worked out with earlier patterns, for a LinkedIn page that will not be opened again (its
    role is no longer new): better than treating the role as if nobody had read it. An employer
    page is simply read again instead."""
    facts = cache.get(detail_key(job))
    return facts if facts and (job.get("_detail") or ("",))[0] == "linkedin" else None


def employer_page(job):
    """A job whose own page is read in parallel with the others. LinkedIn pages are not: they
    are read one at a time, and for new roles only (read_linkedin_pages)."""
    return bool(job.get("_detail")) and job["_detail"][0] != "linkedin"


def has_description(job, cache):
    """Whether the posting's own words were checked: a description came with it or was read
    from its page, now or on an earlier run."""
    # facts read under earlier patterns count too: older_facts judged the role on them
    return described_now(job, cache) or bool(older_facts(cache, job))


def described_now(job, cache):
    """Whether the posting's words were judged with today's patterns: a description came with it, or its
    page's facts are of this FACTS_VERSION. A LinkedIn page read under earlier patterns is read again
    when there is room, and only a verdict on today's patterns is passed on to the job's other copies."""
    return bool((job.get("desc") or "").strip()) or bool(cached_facts(cache, job))


DATE_PAGES = {"manatal"}  # readers whose list has the description: their job page is opened for its date


def fetch_details(http, jobs, cache, health):
    """Fill in full descriptions for employer jobs whose list entry has only a summary.
    Jobs already checked on an earlier run are answered from the cache instead."""
    need = [j for j in jobs if employer_page(j) and not cached_facts(cache, j)]
    need = need[:MAX_DETAILS]

    def one(j):
        kind = j["_detail"][0]
        try:
            if kind == "oracle":
                return j, sources.oracle_detail(http, *j["_detail"][1:]), None
            if kind == "workday":
                return j, sources.workday_detail(http, *j["_detail"][1:]), None
            if kind == "phenom":
                return j, sources.phenom_detail(http, *j["_detail"][1:]), None
            if kind == "successfactors":
                return j, sources.successfactors_detail(http, *j["_detail"][1:]), None
            if kind == "avature":
                return j, sources.avature_detail(http, *j["_detail"][1:]), None
            if kind in portals.DETAILS:
                return j, portals.DETAILS[kind](http, *j["_detail"][1:]), None
        except Exception as e:
            return j, "", e
        return j, "", None

    failures = empty = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for j, found, err in ex.map(one, need):
            text, where = found if isinstance(found, tuple) else (found, getattr(found, "location", ""))
            if err is not None:
                failures += 1
            elif not text.strip() and j["_detail"][0] not in DATE_PAGES:
                empty += 1  # a posting without a word, an expired page, a new layout: nobody read it, and it is asked again
            else:
                j["_fresh_detail"] = True
                if getattr(found, "posted", None) and not j.get("posted"):  # the date the list left out
                    j["posted"] = j["_detail_posted"] = found.posted
                if where:  # the job page states the location the list left out
                    j["location"] = j["_detail_location"] = where
                if text:
                    j["desc"] = (j.get("desc") or "") + " " + text
    health["_details"] = {"ok": failures == 0, "fetched": len(need) - failures - empty, "failed": failures, "empty": empty,
                          "skipped_cached": sum(1 for j in jobs if employer_page(j) and cached_facts(cache, j))}
    log("details: %d fetched, %d failed, %d without text" % (len(need) - failures - empty, failures, empty))


def read_linkedin_pages(candidates, seen, cache, health, limit, today_s):
    """LinkedIn search results come without a description, so its roles would skip the
    nationals-only, years and visa checks. Read the page of each one that is new today instead:
    at most `limit` a run, best fit first, one page per job, never twice (the facts are cached),
    and none for a job another site already describes. Stops for the run at the first refusal."""
    searched = health.get("jobspy:linkedin")
    if limit <= 0 or not searched:
        return
    described = {j["key"] for j in candidates if described_now(j, cache)}
    picked, keys = [], set()
    # pages never read come first; one read under earlier patterns is read again only if there is room
    for j in sorted(candidates, key=lambda j: (older_facts(cache, j) is not None, -score(j))):
        first_seen = seen.get(j["key"], {}).get("first_seen", today_s)
        if (j.get("_detail") or ("",))[0] != "linkedin" or j["key"] in described or j["key"] in keys \
                or first_seen != today_s or nationals(j["title"], "") == "only":  # the title already decides
            continue
        picked.append(j)
        keys.add(j["key"])
    entry = {"ok": True, "wanted": len(picked), "tried": 0, "fetched": 0, "read": 0, "empty": 0, "failed": 0,
             "blocked": 0, "skipped": 0, "over_limit": max(0, len(picked) - limit)}
    if not picked:
        health["_linkedin_pages"] = entry
        return
    asked = searched.get("meta") or {}
    if not searched.get("ok") or asked.get("skipped") or searched.get("blocked", 0) >= asked.get("queries", 0) > 0:
        entry.update(ok=False, error="LinkedIn refused the searches this run")
        health["_linkedin_pages"] = entry
        log("linkedin pages: none read, LinkedIn refused the searches this run")
        return
    picked = picked[:limit]
    started = time.time()
    try:
        pages, meta = sources.linkedin_pages([j["_detail"][1] for j in picked], log)
    except Exception as e:  # e.g. a JobSpy release without this page reader: the run goes on without it
        entry.update(ok=False, error="%s: %s" % (type(e).__name__, str(e)[:200]))
        health["_linkedin_pages"] = entry
        log("FAIL  linkedin pages: %s" % entry["error"])
        return
    for j in picked:
        page = pages.get(j["_detail"][1])
        if page:
            j.update(desc=page["text"], _level=page["level"], _fresh_detail=True, _page_read=True)
    entry.update({k: v for k, v in meta.items() if k != "wanted"}, ok=not meta["blocked"],
                 tried=len(picked) - meta["skipped"], fetched=meta["read"], ms=int((time.time() - started) * 1000))
    health["_linkedin_pages"] = entry
    log("linkedin pages: %d of %d read, %d empty, %d failed, %d skipped, %d over the limit" % (
        meta["read"], len(picked), meta["empty"], meta["failed"], meta["skipped"], entry["over_limit"]))


def final_checks(job, today, cache):
    """Description-level checks. Returns a rejection reason, or None and fills in flags."""
    desc = job.get("desc") or ""
    complete = job.get("_fresh_detail") or not job.get("_detail")
    facts = None if complete else (cached_facts(cache, job) or older_facts(cache, job))
    if facts is None:
        facts = {"nat": nationals(job["title"], desc), "yrs": min_years(desc), "top": years_top(desc),
                 "ns": bool(NO_SPONSOR_RE.search(desc)), "ov": bool(OWN_VISA_RE.search(desc)),
                 "fr": fresh_ok(desc), "tx": text_verdict(job["family"], job["title"], desc),
                 "trk": track_of(job["family"])}  # selling and trade words are judged per list
        if HERE.marks:
            facts["mk"] = [mark.flag for mark in HERE.marks if mark.on(job["title"], desc)]
        if job.get("_level"):  # LinkedIn's own seniority label, read from the job page
            facts["lvl"] = job["_level"]
        if job.get("_detail_location"):
            facts["loc"] = job["_detail_location"]
        if job.get("_detail_posted"):
            facts["pd"] = str(job["_detail_posted"])
        if job.get("_fresh_detail"):  # only a job page's facts are worth keeping; lists are re-read
            cache[detail_key(job)] = dict(facts, d=str(today), v=FACTS_VERSION)
    else:
        facts["d"] = str(today)
    if facts.get("loc"):
        job["location"] = facts["loc"]
    if facts.get("pd") and not job.get("posted"):
        job["posted"] = parse_date(facts["pd"])
    if not in_country(job["location"]):  # only a job page can say so; the list passed the check
        return OUTSIDE
    nat, yrs = facts.get("nat"), facts.get("yrs")
    if nationals(job["title"], "") == "only":
        nat = "only"
    if nat == "only":
        return "nationals-only"
    level = facts.get("lvl") or ""
    intern = is_internship(job["title"]) or (level == "internship" and not GRAD_TITLE_RE.search(job["title"]))
    if level == "internship" and (HERE.internships or GRAD_TITLE_RE.search(job["title"])):
        level = ""  # LinkedIn files many graduate programmes under "Internship": the title decides
    site = SITE_NAMES.get(job.get("source_type"), "LinkedIn")
    if level == "internship" or level in ("director", "executive"):
        job["_why"] = "%s lists its seniority level as: %s" % (site, level)
        return "internship" if level == "internship" else "senior"
    if level == "mid-senior level" and track_of(job["family"]) == "wide":
        # the wider net is for roles without experience: a site's own "Mid-Senior level" (LinkedIn) or
        # "Mid Career" (Bayt) label says otherwise (decided 30 November 2026)
        job["_why"] = "%s lists its seniority level as: %s" % (site, "mid career" if site == "Bayt" else level)
        return MID_CAREER
    too_many = years_too_many(job["family"], yrs, named_employer(job, known()))
    if too_many:
        return too_many
    if facts.get("ns") and HERE.visa:
        return "no-sponsorship"
    # a verdict cached for the other list is not today's, except the ones both lists share
    if facts.get("tx") and (facts["tx"] in SHARED_VERDICTS
                            or facts.get("trk", track_of(job["family"])) == track_of(job["family"])):
        return facts["tx"]
    posted = job.get("posted")
    age = (today - posted).days if posted else None
    if too_old(job, age):
        return "stale"
    flags = []
    if is_agency(job["employer"]):
        flags.append("agency")
    if nat == "preferred":
        flags.append("nationals_preferred")
    if facts.get("ov") and HERE.visa:
        flags.append("own_visa_preferred")
    if intern:  # kept only where internships are (HERE.internships): the row says what it is
        flags.append("internship")
    flags += facts.get("mk") or []
    # what tells a junior-friendly role from one that only leaves the experience out
    if newcomer_years(yrs, facts.get("top")) or facts.get("fr") or level == "entry level":
        flags.append("entry_level")
    elif level == "mid-senior level" and job["seniority"] != "junior":
        flags.append("mid_senior")
    job.update(flags=flags, age_days=age, min_years=yrs, max_years=facts.get("top"), nat=nat)
    return None


def recheck(r, today, cache=None):
    """Today's title rules, applied to a record carried over from an earlier run, so that a rule
    change reaches the digest at once instead of waiting for the row's source to run again.
    False when the row no longer passes; otherwise its lane, level, age, flags and score are
    refreshed. What only a description can say (years, visa, nationals in the text) is kept."""
    family, cv, level = prefilter(r)
    named = named_employer(r, known())
    if family is None or nationals(r["title"], "") == "only" or years_too_many(family, r.get("min_years"), named):
        return False
    words = r.get("snippet") or ""  # the opening of the description, all a record keeps of it
    # A record written since 13 December 2026 (it has max_years) was judged on its whole description,
    # its site's level label and the page's facts when it was read: the snippet (280 characters) and
    # this run's cache cannot judge it again, and doing so flipped marks and verdicts from run to run.
    # An older record had none of these checks, so the snippet is all there is.
    legacy = "max_years" not in r
    if legacy and text_verdict(family, r["title"], words):
        return False
    posted = datetime.strptime(r["posted"], "%Y-%m-%d").date() if r.get("posted") else None
    age = (today - posted).days if posted else None
    if too_old(dict(r, family=family), age):
        return False
    flags = [f for f in r.get("flags", []) if f not in ("agency", "stretch_3y", "unverified")]
    if "mid_senior" in flags and track_of(family) == "wide":
        return False  # the site labelled it mid-career, which the wider net no longer keeps
    flags += ["agency"] if is_agency(r["employer"]) else []
    top = r.get("max_years") or years_top(words)
    if newcomer_years(r.get("min_years"), top) and "entry_level" not in flags:
        flags.append("entry_level")  # a row kept before this mark existed: its years are on record
    elif legacy and r.get("min_years") is not None and not newcomer_years(r["min_years"], top) and not fresh_ok(words):
        flags = [f for f in flags if f != "entry_level"]  # "1 to 3 years": marked before ranges were read
    if "unverified" in r.get("flags", []) or (legacy and not words.strip() and not (cache or {}).get(detail_key(r))):
        flags.append("unverified")  # nobody read the posting's own words
    r.update(family=family, cv=cv, seniority=level, age_days=age, flags=flags, track=track_of(family),
             is_new=r["first_seen"] == str(today), named_employer=named)
    r.setdefault("max_years", None)
    r["score"] = score(r)
    return True


def day_of(r):
    """The date a row is ordered by: its posting date, or the day it was first seen when it has none. A
    row a PC read before this list took it in was seen on the day of that read (its last_seen)."""
    return r.get("posted") or min(r["first_seen"], r.get("last_seen") or r["first_seen"])


def within_day(r):
    """The order of rows that share a date: in the wider net a named employer before the others, then
    the higher score. Never used across dates."""
    return (r.get("track") == "wide" and not r.get("named_employer"), -r["score"], r["title"])


def newest_first(rows):
    """The order of latest.md's tables and of latest.json (asked for 16 and 30 November and 13 December
    2026): the newest posting first, so a role posted today is at the top whatever its rank. Rank only
    orders the rows of one date (within_day)."""
    return sorted(sorted(rows, key=within_day), key=day_of, reverse=True)


def merge_pc(records, seen, judged_out, cache, health, today):
    """Adds the roles a PC read (data/pc_roles.json, written by tools/workday_from_pc.py) to the list,
    as rows of their own sources. A read older than PC_FRESH_DAYS is not merged: its rows stay only as
    long as any row whose source did not run (KEEP_DAYS after they were last seen). A job the list has
    already takes the employer's own copy from the PC, as the dedupe of this run's postings does. A
    damaged file, part or row is reported in health.json and skipped: the file comes from outside this
    run and must never stop it. Returns (rows added, the sources a fresh PC read covered, each with the
    day of that read: {"workday:<employer>": "YYYY-MM-DD"} for each employer that answered it, so a role
    of theirs last seen by that day and missing from the read is known to have closed)."""
    try:
        parts = load_json(PC_FILE, {})
    except (OSError, ValueError) as e:
        health["pc"] = {"ok": False, "fetched": 0, "error": "%s/%s unreadable: %s" % (HERE.data_label, PC_FILE, str(e)[:120])}
        return 0, {}
    if not isinstance(parts, dict):
        health["pc"] = {"ok": False, "fetched": 0, "error": "%s/%s is not a JSON object" % (HERE.data_label, PC_FILE)}
        return 0, {}
    by_key, added, covered, today_s = {r["key"]: r for r in records}, 0, {}, str(today)
    # the employer's own copies first (Workday), then the job site's (Bayt)
    for name, part in sorted(parts.items(), key=lambda kv: (kv[0] != "workday", kv[0])):
        try:
            read = str(part.get("read") or "")
            read_day = datetime.strptime(read[:10], "%Y-%m-%d").date()
            rows = [x for x in part.get("jobs") or [] if isinstance(x, dict)]
            answered = [a for a in part.get("answered") or [] if isinstance(a, str)]
        except (AttributeError, TypeError, ValueError) as e:
            health["pc:%s" % name] = {"ok": False, "fetched": 0, "error": "unreadable part: %s" % str(e)[:120]}
            continue
        fresh = (today - read_day).days <= PC_FRESH_DAYS
        entry = {"ok": fresh, "fetched": len(rows), "meta": {"read": read}}
        if not fresh:
            entry["error"] = "last read from the PC on %s" % read
        health["pc:%s" % name] = entry
        if not fresh:
            continue
        for a in answered:
            covered["%s:%s" % (name, a)] = max(covered.get("%s:%s" % (name, a), ""), str(read_day))
        for row in rows:
            try:
                check_pc_row(row)
                r = dict(row, key=job_key(row["employer"], row["title"]))
                if (health.get(r["source"]) or {}).get("ok") or r["key"] in judged_out:
                    continue  # this run read that source itself, or judged the job out
                if r["key"] in by_key:
                    adopt_pc_copy(by_key[r["key"]], r, today)
                    continue
                r["first_seen"] = seen.get(r["key"], {}).get("first_seen", today_s)  # new the day it joins this list
                r["last_seen"] = str(read_day)
                if not recheck(r, today, cache):
                    continue
            except (AttributeError, KeyError, TypeError, ValueError):
                entry["skipped"] = entry.get("skipped", 0) + 1
                continue
            r.setdefault("apply_url", "")
            r["snippet"] = public_text(r.get("snippet"))
            # a row without a date is ordered by the day it was first seen: for later runs that is the
            # day of the PC's first read of it, not the day it joined this list (still marked new that day)
            first = r["first_seen"] if r.get("posted") else min(r["first_seen"], str(read_day))
            seen[r["key"]] = {"first_seen": first, "last_seen": today_s, "title": r["title"],
                              "employer": r["employer"]}
            records.append(r)
            by_key[r["key"]] = r
            added += 1
    return added, covered


def source_read(r, pc_covered, health):
    """Whether a carried row's source was read today, by this run or by a fresh PC read, so that a role
    it no longer lists has closed. A PC read says so only of the roles last seen by the day of that read:
    one this list saw after it is not closed by it. Nor does a reader that saw only a part of the list (Talentera's ten
    newest, a read stopped at its limit of pages) say that the rest has closed."""
    h = health.get(r["source"]) or {}
    part = (h.get("meta") or {}).get("partial") or (h.get("meta") or {}).get("capped")
    return pc_covered.get(r["source"], "") >= r["last_seen"] or bool(h.get("ok") and not part)


def check_pc_row(row):
    """Raises ValueError (or TypeError) unless a row of data/pc_roles.json has what this run later reads
    from a record unchecked. tools/workday_from_pc.py writes its rows through to_record, so a row that
    fails here was damaged on the way, and taking it would stop this run (table_row) or a later one (the
    recheck of a carried row)."""
    for field in ("title", "employer", "url", "source", "source_type"):
        if not isinstance(row.get(field), str) or not row[field].strip():
            raise ValueError("no %s" % field)
    for field in ("city", "location"):
        if not isinstance(row.get(field), str):
            raise ValueError("no %s" % field)
    if "posted" not in row:
        raise ValueError("no posted")
    if row["posted"] is not None:
        datetime.strptime(row["posted"], "%Y-%m-%d")  # not a date: TypeError or ValueError
    for field in ("min_years", "max_years"):
        if row.get(field) is not None and (isinstance(row[field], bool) or not isinstance(row[field], int)):
            raise ValueError("%s is not a number" % field)
    for field in ("flags", "seen_on"):
        if not isinstance(row.get(field) or [], list):
            raise ValueError("%s is not a list" % field)
    for field in ("snippet", "sector"):
        if not isinstance(row.get(field) or "", str):
            raise ValueError("%s is not text" % field)


def adopt_pc_copy(old, r, today):
    """A PC row whose job the list already has. The employer's own copy (Workday) wins over a job
    site's, as in the dedupe of this run's postings, and when nobody read the listed copy's words, the
    PC's reading of the employer's page takes their place."""
    old["seen_on"] = sorted(set(old.get("seen_on") or [old["source"]]) | {r["source"]})
    if SOURCE_RANK.get(r.get("source_type"), 9) >= SOURCE_RANK.get(old.get("source_type"), 9):
        return
    for field in ("url", "source", "source_type", "sector", "employer"):
        if r.get(field):
            old[field] = r[field]
    old["apply_url"] = ""
    if r.get("posted") and (not old.get("posted") or r["posted"] < old["posted"]):
        old["posted"] = r["posted"]
        old["age_days"] = (today - datetime.strptime(r["posted"], "%Y-%m-%d").date()).days
    if "unverified" in (old.get("flags") or []) and "unverified" not in (r.get("flags") or []):
        for field in ("min_years", "max_years", "snippet"):
            old[field] = r.get(field)
        old["flags"] = list(r.get("flags") or [])
    old["named_employer"] = named_employer(old, known())
    old["score"] = score(old)


def query_yield(raw, candidates, accepted, merged, health):
    """Per search query on a job site: its results, how many were roles in a target lane, how
    many were kept, and how many of those are new today. A job two queries found counts for both.
    Written into data/health.json (meta.by_query), to tell a query worth its place from one that is not."""
    fit, kept = {id(j) for j in candidates}, {id(j) for j in accepted}
    for j in raw:
        meta = (health.get(j.get("source")) or {}).get("meta")
        if not j.get("query") or meta is None:
            continue
        q = meta.setdefault("by_query", {}).setdefault(j["query"], {"results": 0, "fit": 0, "kept": 0, "new": 0})
        q["results"] += 1
        q["fit"] += id(j) in fit
        if id(j) in kept:
            q["kept"] += 1
            q["new"] += bool(merged[j["key"]]["is_new"])


def direct_links(candidates, today):
    """Where Indeed's "apply on company site" links lead, for the roles in a target lane: the
    employers' own job systems, counted over the last 30 days. A host that keeps turning up is an
    employer worth collecting directly (config/employers.yaml). Returns data/direct_links.json."""
    links, today_s = load_json("direct_links.json", {}), str(today)
    for j in candidates:
        host = urlparse(j.get("url_direct") or "").netloc.lower()
        if host:
            entry = links.setdefault(host, {"jobs": {}})
            entry["jobs"][j["key"]] = [today_s, j["employer"][:60]]
            entry["sample"] = j["url_direct"].split("?")[0][:200]
    keep = str(today - timedelta(days=LINKS_KEEP_DAYS))
    out = {}
    for host, entry in links.items():
        jobs = {k: v for k, v in entry.get("jobs", {}).items() if v[0] >= keep}
        if jobs:
            out[host] = {"roles": len(jobs), "employers": sorted({v[1] for v in jobs.values()})[:8],
                         "last": max(v[0] for v in jobs.values()), "sample": entry.get("sample", ""), "jobs": jobs}
    return dict(sorted(out.items(), key=lambda kv: (-kv[1]["roles"], kv[0])))


# ---------------------------------------------------------------- output

def update_streaks(health, today):
    """Failed runs in a row per source, kept across runs (a source that did not run this time
    keeps its count), so one that keeps failing stands out from a one-off."""
    today_s = str(today)
    streaks = load_json("streaks.json", {})
    for sid, h in health.items():
        if sid.startswith("_") or h.get("probe") or h.get("not_run"):
            continue
        s = streaks.setdefault(sid, {"fails": 0, "last_ok": None})
        s["ran"] = today_s
        if h.get("ok"):
            s.update(fails=0, last_ok=today_s)
            s.pop("error", None)
        else:
            s["fails"] += 1
            s["error"] = (h.get("error") or ("blocked" if h.get("blocked") else "no query succeeded"))[:120]
    keep = str(today - timedelta(days=14))
    return {k: v for k, v in streaks.items() if v.get("ran", today_s) >= keep}


def run_status(health, streaks, records, today):
    """What the status panel shows: sources answering, failing and blocked, sources failing
    run after run, and where the last 7 days' new roles came from."""
    srcs = {k: v for k, v in health.items() if not k.startswith("_") and not v.get("probe")}
    blocked = {k: "%d of %d queries blocked%s" % (v["blocked"], v["meta"]["queries"], ", %d skipped" %
                                                   v["meta"]["skipped"] if v["meta"].get("skipped") else "")
               for k, v in srcs.items() if v.get("blocked")}
    failing = {k: (v.get("error") or "")[:100] for k, v in srcs.items()
               if not v.get("ok") and k not in blocked and not v.get("not_run")}
    not_run = sorted(k for k, v in srcs.items() if v.get("not_run"))
    week = {"jobspy": 0, "employer": 0}
    for back in range(1, 7):
        for r in load_json(os.path.join("history", "%s.json" % (today - timedelta(days=back))), []):
            week["jobspy" if from_job_site(r) else "employer"] += 1
    for r in records:
        if r["is_new"]:
            week["jobspy" if from_job_site(r) else "employer"] += 1
    status = {"sources": len(srcs), "ok": sum(1 for v in srcs.values() if v.get("ok")), "failing": failing,
              "blocked": blocked, "not_run": not_run,
              # a source switched off in the config drops out of the panel after a few days
              "failing_in_a_row": {k: v["fails"] for k, v in streaks.items() if v.get("fails", 0) >= STUCK_AFTER
                                   and v.get("ran", "") >= str(today - timedelta(days=STREAK_SHOW_DAYS))},
              "new_last_7_days": week}
    pages = health.get("_linkedin_pages")
    if pages:
        status["linkedin_pages"] = {k: pages.get(k) for k in (
            "wanted", "tried", "read", "empty", "failed", "blocked", "skipped", "over_limit", "dropped", "error")}
    if any(k.startswith("workday:") for k in failing) and workday_from_pc():
        status["workday_from_pc"] = workday_from_pc()
    if read_from_pc("latest_bayt.md"):  # Bayt refuses these servers, so this run never searches it
        status["bayt_from_pc"] = read_from_pc("latest_bayt.md")
        if not (load_yaml("search.yaml") or {}).get("pc_bayt"):
            status["bayt_off"] = True  # switched off on 24 Dec 2026: from 11 Dec Bayt refused the PC too
    return status


def workday_from_pc():
    """When data/latest_workday.md was last read ("2026-11-17 12:15"), or None when there is no such
    file. tools/workday_from_pc.py writes it from a PC while Workday refuses the servers this run is on;
    this run only points to it."""
    return read_from_pc("latest_workday.md")


def read_from_pc(name):
    """When a file that tools/workday_from_pc.py writes from a PC was last read, from its first lines."""
    try:
        with open(os.path.join(DATA, name), encoding="utf-8") as fh:
            head = fh.read(300)
    except OSError:
        return None
    return head.split("<!-- read: ", 1)[1].split(" -->", 1)[0] if "<!-- read: " in head and " -->" in head else None


def sample_rejected(rejected, per_reason=REJECTED_PER_REASON):
    """Up to per_reason rows for each reason, taken in turn from each source, so rare reasons
    and small sources are not crowded out by the first big employer."""
    groups = {}
    for x in rejected:
        groups.setdefault(x["reason"], {}).setdefault(x["source"], []).append(x)
    out = []
    for reason in sorted(groups):
        queues, picked = list(groups[reason].values()), []
        while queues and len(picked) < per_reason:
            picked += [q.pop(0) for q in queues][:per_reason - len(picked)]
            queues = [q for q in queues if q]
        out += picked
    return out


def short_place(location):
    """A location in at most 160 characters that still name the country: a remote role open in twenty countries can
    name this one last, and a kept row is judged again by what is written here (recheck)."""
    cut = location[:160]
    return cut if in_country(cut) or not in_country(location) else ("%s; %s" % (HERE.label, location))[:160]


def to_record(j):
    return {
        "key": j["key"], "title": j["title"], "employer": j["employer"], "sector": j.get("sector") or "",
        "city": city_of(j["location"]), "location": short_place(j["location"]), "family": j["family"],
        "cv": j["cv"], "seniority": j["seniority"], "url": j["url"], "source": j["source"],
        "source_type": j["source_type"], "seen_on": sorted(j.get("seen_on", [j["source"]])),
        "posted": str(j["posted"]) if j.get("posted") else None, "age_days": j.get("age_days"),
        "min_years": j.get("min_years"), "flags": j.get("flags", []), "first_seen": j["first_seen"],
        "last_seen": j["last_seen"], "is_new": j["is_new"], "score": j["score"],
        "snippet": "" if j.get("_private_text") else public_text((j.get("desc") or "")[:600])[:280], "apply_url": apply_url(j),
        "track": track_of(j["family"]),
        # added 13 December 2026, beside the fields above
        "max_years": j.get("max_years"), "named_employer": bool(j.get("named_employer")),
    }


def apply_url(j):
    """The employer's own posting when a job site named it (Indeed's "apply on company site"),
    for a role whose `url` is the job site's page. Empty otherwise."""
    link = (j.get("url_direct") or "").strip()
    return link[:600] if link.startswith("http") and link != j["url"] and from_job_site(j) else ""


FAMILY_LABEL = {
    "data_analyst": "Data analyst", "bi": "BI / reporting", "data_science": "Data science",
    "ai_ml": "AI / ML", "data_eng": "Data engineering", "product": "Product", "business": "Business analysis",
    "software": "Software / backend", "it": "IT", "analyst": "Analyst (other)", "graduate": "Graduate programme",
    "customer": "Customer service / call centre", "collections": "Collections / AR / AP",
    "operations": "Operations / logistics", "admin": "Admin / coordination",
}
if HERE.internships:
    FAMILY_LABEL["graduate"] = "Graduate programme / internship"


def md_escape(text):
    return (text or "").replace("|", "/").replace("\n", " ").strip()


def md_url(url):
    """A link that cannot break a Markdown table cell."""
    return url.replace(" ", "%20").replace("|", "%7C").replace("(", "%28").replace(")", "%29")


def found_on(r):
    """The sites a job was seen on, its own link's site first: "oracle", "linkedin + indeed"."""
    names = []
    for s in [r["source"]] + list(r.get("seen_on") or []):
        name = s.split(":")[1] if s.startswith("jobspy:") else s.split(":")[0]
        if name not in names:
            names.append(name)
    return " + ".join(names)


def status_lines(status, full):
    st, week = status, status["new_last_7_days"]
    names = st.get("job_sites") or ["LinkedIn", "Indeed"]
    sites = " and ".join([", ".join(names[:-1])] * (len(names) > 1) + names[-1:])  # "A, B and C"
    lines = ["## Status", "",
             "- **Sources:** %d of %d answered%s" % (st["ok"], st["sources"], "" if full else
                                                       " (career systems only; %s are searched once a day)"
                                                       % sites)]
    if st["failing"]:
        lines.append("- **Failing this run:** " + failing_line(st["failing"]))
    if st.get("not_run"):
        lines.append("- **Not asked this run:** %d sources whose host had refused three times in a row (%s)" % (
            len(st["not_run"]), ", ".join(sorted({k.split(":")[0] for k in st["not_run"]}))))
    if st.get("workday_from_pc"):
        lines.append("- **Workday:** it refuses the servers this run is on, so its roles are read from a PC into "
                     "[latest_workday.md](latest_workday.md), last on %s" % st["workday_from_pc"])
    if st.get("bayt_from_pc") and st.get("bayt_off"):
        lines.append("- **Bayt:** not searched: it refuses the servers this run is on and, since 11 December 2026, "
                     "the PC too (`pc_bayt` in config/search.yaml is empty). The last roles read from the PC are in "
                     "[latest_bayt.md](latest_bayt.md), last on %s" % st["bayt_from_pc"])
    elif st.get("bayt_from_pc"):
        lines.append("- **Bayt:** it refuses the servers this run is on, so its roles are read from a PC into "
                     "[latest_bayt.md](latest_bayt.md), last on %s" % st["bayt_from_pc"])
    if st["blocked"]:
        lines.append("- **Blocked:** " + "; ".join("%s, %s" % kv for kv in sorted(st["blocked"].items())))
    if st["failing_in_a_row"]:
        lines.append("- **⚠️ Failing %d or more runs in a row:** %s" % (STUCK_AFTER, streak_line(
            st["failing_in_a_row"])))
    pages = st.get("linkedin_pages")
    if pages:
        lines.append("- **LinkedIn pages:** " + linkedin_pages_line(pages))
    lines += ["- **New roles in the last 7 days:** %d from %s; %d from employer sites and boards"
              % (week["jobspy"], sites, week["employer"]), ""]
    return lines


def failing_line(failing):
    """The failing sources in one line. A job system that is down for many employers at once (Workday
    during its weekly maintenance, Saturday morning UTC) is named once, not once per employer."""
    by_kind = {}
    for sid, error in sorted(failing.items()):
        by_kind.setdefault(sid.split(":")[0], []).append((sid.split(":", 1)[-1], md_escape(error) or "error"))
    parts = []
    for kind, rows in by_kind.items():
        if len(rows) > 3:
            parts.append("%d %s sources, %s and %d more (%s)" % (
                len(rows), kind, ", ".join(name for name, _ in rows[:3]), len(rows) - 3,
                rows[0][1].rsplit(": ", 1)[-1]))
        else:
            parts += ["%s (%s)" % (name if name == kind else "%s:%s" % (kind, name), error) for name, error in rows]
    return "; ".join(parts)


def streak_line(streaks):
    """'jobspy:bayt (4), 17 workday sources (4)': a job system failing for many employers is named once."""
    by_kind = {}
    for sid, runs in sorted(streaks.items()):
        by_kind.setdefault(sid.split(":")[0], []).append((sid, runs))
    parts = []
    for kind, rows in by_kind.items():
        if len(rows) > 3:
            parts.append("%d %s sources (%d)" % (len(rows), kind, max(runs for _, runs in rows)))
        else:
            parts += ["%s (%d)" % row for row in rows]
    return ", ".join(parts)


def linkedin_pages_line(p):
    """'12 of 14 new roles read; 3 dropped after reading (2 nationals-only, 1 3+ years); ...'"""
    if not p["tried"]:
        return "none to read" if not p.get("error") else "none read (%s)" % md_escape(p["error"])
    parts = ["%d of %d new roles read" % (p["read"], p["wanted"])]
    dropped = p.get("dropped") or {}
    if dropped:
        parts.append("%d dropped after reading (%s)" % (sum(dropped.values()), ", ".join(
            "%d %s" % (n, reason) for reason, n in sorted(dropped.items(), key=lambda kv: -kv[1]))))
    if p["empty"] or p["failed"]:
        parts.append("%d gave no description" % (p["empty"] + p["failed"]))
    if p["blocked"]:
        parts.append("stopped at a refusal (%s), %d not tried" % (md_escape(p.get("error")), p["skipped"]))
    if p["over_limit"]:
        parts.append("%d over the daily limit" % p["over_limit"])
    return "; ".join(parts)


def write_markdown(records, summary, health_rows, status, full):
    now = datetime.now(DUBAI).strftime("%d %b %Y %H:%M")
    out = "Sales and HR roles, senior and second-level titles, "
    if not HERE.internships:
        out += "internships, "
    if HERE.nationals:
        out += "nationals-only and "
    if HERE.language_desc_re:
        out += "roles that need a language other than English or Arabic, and "
    others = ["[%s](%s%s)" % (c.label, "../" * len(HERE.folder), "/".join(tuple(c.folder) + ("latest.md",)))
              for c in COUNTRIES.values() if c.key != HERE.key]
    lines = [
        "# %s junior roles: %d open, %d new today" % (HERE.label, summary["total"], summary["new_today"]),
        "",
        "**Another list:** %s" % ", ".join(others),
        "",
        "Updated %s Dubai time. Two lists, each sorted by date, newest first, and by fit within a day (a "
        "posting without a date counts from the day it was first seen, shown as \"seen\"): data and tech "
        "roles (data, BI, data science, AI/ML, data engineering, product, business analysis, software/backend, "
        "IT, graduate programmes%s), then a wider net (customer service and call centre, operations and "
        "logistics, admin, collections and accounts). %sfrontend/mobile roles are filtered out, and "
        "so are roles asking for %s; in the wider net, roles asking for any years at all (more than one at a "
        "named employer) or labelled mid-career by the site, and ads that sell under a service title. Within a "
        "day, the wider net lists named employers first. Roles read from a PC (Workday, Bayt) are in the lists "
        "too. A role stays for %d days after it was last seen."
        % (now, ", internships" if HERE.internships else "", out, TOO_MANY_YEARS, KEEP_DAYS),
        "",
    ] + status_lines(status, full)
    today = today_dubai()
    core = newest_first(r for r in records if r.get("track", "core") == "core")
    wide = newest_first(r for r in records if r.get("track") == "wide")
    for heading, rows in (("Data, AI, software, IT and graduate programmes%s"
                           % (", internships included" if HERE.internships else ""), core),
                          ("Wider net: customer service, operations, admin, collections", wide)):
        lines += ["## %s (%d, %d new today)" % (heading, len(rows), sum(1 for r in rows if r["is_new"])), "",
                  "| # | New | Role | Employer | City | Lane | Posted | Found on | Notes |",
                  "|---|---|---|---|---|---|---|---|---|"]
        shown, folded = fold(rows)
        lines += [table_row(i, r, today) for i, r in enumerate(shown, 1)] + [""]
        if folded:
            lines += ["Not shown, to keep the table readable (all of them are in latest.json): %s." % "; ".join(
                "%d more at %s (%s)" % (n, md_escape(e), FAMILY_LABEL.get(f, f)) for (e, f), n in folded), ""]
    lines += ["## Sources this run", "", "| Source | Status | Jobs fetched |", "|---|---|---|"]
    for sid, h in health_rows:
        status = "ok" if h.get("ok") else ("not found" if h.get("not_found") else "failed")
        if h.get("blocked") and h.get("meta"):
            status += ", %d of %d queries blocked" % (h["blocked"], h["meta"]["queries"])
            if h["meta"].get("skipped"):
                status += ", %d skipped" % h["meta"]["skipped"]
        elif h.get("blocked"):  # LinkedIn pages: refused part way
            status = "refused after %d" % h.get("fetched", 0)
        lines.append("| %s | %s | %s |" % (sid, status, h.get("fetched", 0)))
    with open(os.path.join(DATA, "latest.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def fold(rows):
    """(the rows to show, [((employer, lane), how many more)]): at most HERE.fold of one lane at one employer, the
    first ones in the list's order."""
    seen, shown = {}, []
    for r in rows:
        k = (r["employer"], r["family"])
        seen[k] = seen.get(k, 0) + 1
        if not HERE.fold or seen[k] <= HERE.fold:
            shown.append(r)
    return shown, [(k, n - HERE.fold) for k, n in seen.items() if HERE.fold and n > HERE.fold]


def table_row(i, r, today):
    """One role as a row of latest.md; Notes says what the posting itself gave away."""
    notes = []
    if "nationals_preferred" in r["flags"]:
        notes.append("UAE nationals preferred")
    if "own_visa_preferred" in r["flags"]:
        notes.append("prefers own visa")
    if "agency" in r["flags"]:
        notes.append("agency or unnamed employer")
    if "internship" in r["flags"]:
        notes.append("internship")
    notes += [mark.note for mark in HERE.marks if mark.flag in r["flags"]]
    if r.get("min_years") is not None:
        notes.append("asks %d yr%s" % (r["min_years"], "" if r["min_years"] == 1 else "s"))
    if "entry_level" in r["flags"] and (r.get("min_years") is None or r["min_years"] > 1):
        notes.append("entry level")
    if "unverified" in r["flags"]:
        notes.append("description not read")
    if "mid_senior" in r["flags"]:
        notes.append({"bayt": "Bayt says mid career", "wuzzuf": "Wuzzuf says experienced"}.get(
            r.get("source_type"), "LinkedIn says mid-senior"))
    if r.get("apply_url"):
        notes.append("[employer site](%s)" % md_url(r["apply_url"]))
    unseen = (today - datetime.strptime(r["last_seen"], "%Y-%m-%d").date()).days
    if unseen >= 2:  # kept although no run has seen it since: it may have closed
        notes.append("last seen %d days ago" % unseen)
    return "| %d | %s | [%s](%s) | %s | %s | %s | %s | %s | %s |" % (
        i, "🆕" if r["is_new"] else "", md_escape(r["title"]), r["url"], md_escape(r["employer"]),
        r["city"], FAMILY_LABEL.get(r["family"], r["family"]), r["posted"] or "seen %s" % day_of(r),
        found_on(r), "; ".join(notes))


# ---------------------------------------------------------------- main

def main():
    full = os.environ.get("FULL_RUN", "1") == "1"
    cfg = load_yaml("employers.yaml")
    search = load_yaml("search.yaml")
    today = today_dubai()
    http = Http(min_interval=1.0)
    health = {}
    t0 = time.time()

    raw = collect(http, cfg, search, full, health)
    log("collected %d raw postings in %.0fs" % (len(raw), time.time() - t0))

    seen = load_seen()
    cache = load_json("detail_cache.json", {})
    rejected = []
    candidates = []
    for j in raw:
        family, cv_or_reason, level = prefilter(j)
        if family is None:
            if cv_or_reason != OUTSIDE:
                rejected.append({"title": j.get("title"), "employer": j.get("employer"),
                                 "source": j.get("source"), "reason": cv_or_reason, "url": j.get("url")})
            continue
        j.update(family=family, cv=cv_or_reason, seniority=level, key=job_key(j["employer"], j["title"]))
        if j["source_type"] in PRIVATE_TEXT:
            j["_private_text"] = True
        candidates.append(j)

    fetch_details(http, candidates, cache, health)
    read_linkedin_pages(candidates, seen, cache, health, int(search.get("linkedin_pages") or 0), str(today))

    accepted, verdicts, page_drops, judged_out = [], {}, {}, set()
    for j in candidates:
        reason = final_checks(j, today, cache)
        if not reason:
            accepted.append(j)
            continue
        if reason != "stale":  # an old ad says nothing about the role: a fresh copy elsewhere may stay
            judged_out.add(j["key"])
        entry = {"title": j["title"], "employer": j["employer"], "source": j["source"], "reason": reason,
                 "url": j.get("url")}
        if reason in DESC_REASONS:
            facts = cached_facts(cache, j) or {}
            words = "" if j.get("_private_text") else evidence(j["title"], public_text(j.get("desc")), reason)
            entry["why"] = words or facts.get("w", "")
            if entry["why"] and facts and j.get("_fresh_detail"):
                facts["w"] = entry["why"]  # kept with the page's facts, for the runs that use the cache
            if described_now(j, cache):
                verdicts.setdefault(j["key"], entry)
        if j.get("_why"):
            entry["why"] = j["_why"]
        if j.get("_page_read"):
            page_drops[reason] = page_drops.get(reason, 0) + 1
        rejected.append(entry)
    # the same job on a site that gave no description takes the verdict of a posting that had one
    shared, kept = 0, []
    for j in accepted:
        v = verdicts.get(j["key"])
        if v and not has_description(j, cache):
            rejected.append({"title": j["title"], "employer": j["employer"], "source": j["source"],
                             "reason": v["reason"], "url": j.get("url"), "from": v["source"], "why": v["why"]})
            shared += 1
        else:
            kept.append(j)
    accepted = kept
    if health.get("_linkedin_pages"):
        health["_linkedin_pages"]["dropped"] = page_drops

    # dedupe across sources: keep the employer's own link when we have it
    if HERE.newest_repost:  # the employer's own copies first, the newest of them first
        accepted.sort(key=lambda j: str(j.get("posted") or ""), reverse=True)
        accepted.sort(key=lambda j: SOURCE_RANK.get(j["source_type"], 9))
    merged = {}
    for j in accepted:
        k = j["key"]
        if k not in merged:
            j["seen_on"] = {j["source"]}
            merged[k] = j
            continue
        m = merged[k]
        page_read = has_description(m, cache)  # asked of m's own link, before it may take j's
        m["seen_on"].add(j["source"])
        if SOURCE_RANK.get(j["source_type"], 9) < SOURCE_RANK.get(m["source_type"], 9):
            for field in ("url", "source", "source_type", "sector", "employer"):
                if j.get(field):
                    m[field] = j[field]
        # the oldest copy says when a job was posted, unless both are ads of one site: then the linked one's date stays
        repost = HERE.newest_repost and j["source"] == m["source"]
        if j.get("posted") and (not m.get("posted") or (j["posted"] < m["posted"] and not repost)):
            m["posted"] = j["posted"]
        if not (m.get("desc") or "").strip() and (j.get("desc") or "").strip():
            # the snippet of the one with words, and its facts unless m's own page was read on an earlier run
            if not page_read:
                m.update(min_years=j.get("min_years"), max_years=j.get("max_years"))
            m.update(desc=j["desc"], _private_text=j.get("_private_text"))
        m["flags"] = m.get("flags", []) + [f for f in j.get("flags", []) if f not in m.get("flags", [])]
        if j.get("url_direct") and not m.get("url_direct"):
            m["url_direct"] = j["url_direct"]

    # stamp first/last seen, score
    today_s = str(today)
    for k, j in merged.items():
        prev = seen.get(k, {})
        j["first_seen"] = prev.get("first_seen", today_s)
        j["last_seen"] = today_s
        j["is_new"] = j["first_seen"] == today_s
        j["age_days"] = (today - j["posted"]).days if j.get("posted") else None  # posted may come from a twin
        finish(j, cache)
        seen[k] = {"first_seen": j["first_seen"], "last_seen": today_s, "title": j["title"],
                   "employer": j["employer"]}

    records = [to_record(j) for j in merged.values()]
    query_yield(raw, candidates, accepted, merged, health)

    # A role stays for KEEP_DAYS after it was last seen. Kept: roles from a source that failed or did
    # not run this time (the morning run skips the job sites), and roles from the job sites that
    # today's searches no longer return, since those show only the newest postings of three days. Not
    # kept: a role its employer's own site stopped listing (it closed), one this run looked at and
    # rejected, and one that no longer passes today's rules.
    from_pc, pc_covered = merge_pc(records, seen, judged_out, cache, health, today)
    last = load_json("latest.json", {})
    previous = last.get("jobs", [])
    have, links = {r["key"] for r in records}, {r["url"] for r in records}
    carried = 0
    for r in previous:
        r["key"] = job_key(r["employer"], r["title"])  # records saved under an older key
        if r["key"] in have or r["key"] in judged_out or r["url"] in links:  # the same ad under an edited name
            continue
        recent = (today - datetime.strptime(r["last_seen"], "%Y-%m-%d").date()).days <= KEEP_DAYS
        if recent and (not source_read(r, pc_covered, health) or r["source_type"] in AGGREGATOR_TYPES) \
                and recheck(r, today, cache):
            r.setdefault("apply_url", "")
            r["snippet"] = public_text(r.get("snippet"))  # kept from before a mask existed
            records.append(r)
            have.add(r["key"])
            carried += 1

    records = newest_first(records)

    cutoff = today - timedelta(days=FORGET_DAYS)
    seen = {k: v for k, v in seen.items()
            if datetime.strptime(v["last_seen"], "%Y-%m-%d").date() >= cutoff}
    cache = {k: v for k, v in cache.items()  # "u:" keys only: older entries were keyed by job key
             if k.startswith("u:") and datetime.strptime(v.get("d", today_s), "%Y-%m-%d").date() >= cutoff}

    by_family, by_source, by_track = {}, {}, {"core": 0, "wide": 0}
    for r in records:
        by_family[r["family"]] = by_family.get(r["family"], 0) + 1
        by_source[r["source"].split(":")[0]] = by_source.get(r["source"].split(":")[0], 0) + 1
        by_track[r.get("track", "core")] += 1
    summary = {
        "total": len(records), "new_today": sum(1 for r in records if r["is_new"]),
        "carried_over": carried, "from_pc": from_pc, "raw_postings": len(raw), "by_family": by_family, "by_track": by_track,
        "by_source": by_source, "http_calls": http.calls, "verdicts_shared": shared,
        "rejected": {},
    }
    for x in rejected:
        summary["rejected"][x["reason"]] = summary["rejected"].get(x["reason"], 0) + 1
    streaks = update_streaks(health, today)
    summary["status"] = run_status(health, streaks, records, today)
    summary["status"]["job_sites"] = [SITE_NAMES.get(s, s) for s in list(search.get("jobspy") or {}) + list(boards_on(search))]

    generated = {"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "dubai": datetime.now(DUBAI).strftime("%Y-%m-%d %H:%M"), "full_run": full}
    # when the job sites were last searched: engine/when.py reads it to pick the next full run. Data
    # written before this field existed counts its last run of any kind, so no day is searched twice.
    before = last.get("generated") or {}
    generated["last_full"] = generated["dubai"] if full else before.get("last_full", before.get("dubai"))
    save_json("latest.json", {"generated": generated, "summary": summary, "jobs": records})
    if full:
        save_json("direct_links.json", direct_links(candidates, today))
    save_json("seen.json", seen)
    save_json("detail_cache.json", cache)
    save_json("health.json", {"generated": generated, "sources": health})
    save_json("streaks.json", streaks)
    save_json("rejected_sample.json", sample_rejected(rejected))
    save_json(os.path.join("history", "%s.json" % today_s), [r for r in records if r["is_new"]])
    health_rows = sorted(health.items(), key=lambda kv: (kv[1].get("ok", False), kv[0]))
    write_markdown(records, summary, [(k, v) for k, v in health_rows if not v.get("probe")], summary["status"], full)
    log("done: %d jobs (%d new), %d carried, %d HTTP calls, %.0fs" % (
        summary["total"], summary["new_today"], carried, http.calls, time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
