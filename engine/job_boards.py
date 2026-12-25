"""Job boards that JobSpy does not read, so far all of them for Egypt. Each reader is shaped like those in
engine/sources.py: (http, options) -> (jobs, meta). They run on the full run only, like the other job sites, and are
switched on under job_boards in the country's config/<country>/search.yaml.

What they return for the filters includes the posting's own words; run.py never writes those words into the
repository (PRIVATE_TEXT): a row of these boards is a title, an employer, a place, a date and a link to the board.
"""
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from .sources import SourceError, _json, _page
from .util import clean, parse_date, strip_html, today_dubai

ARABIC_LETTER_RE = re.compile(r"[\u0600-\u06ff]")

# ---------------------------------------------------------------- Wuzzuf (a job board: Egypt)

WUZZUF_GAP = 2.5        # seconds between two of its pages
WUZZUF_HOURS = 36
WUZZUF_MAX_PAGES = 12
WUZZUF_STATE = "Wuzzuf.initialStoreState = "
# Its times are Cairo's. In summer the clock there is an hour ahead of this: the read then goes back an hour more.
EGYPT = timezone(timedelta(hours=2))
# Its career levels in the words the collector's level rule knows (LinkedIn's, as for Bayt). "Experienced" is its
# word for every non-manager with some experience.
WUZZUF_LEVELS = {"student": "internship", "entry level": "entry level", "experienced": "mid-senior level",
                 "manager": "director", "senior management": "executive"}


def _cairo_now():
    return datetime.now(EGYPT).replace(tzinfo=None)


def wuzzuf(http, emp):
    """Each listing page carries its 20 postings whole, as the JSON the page is drawn from: title, employer,
    place, time posted, years of experience, career level, job type, gender asked for, description and
    requirements. So no job page is ever opened.

    robots.txt (24 December 2026, all its "User-agent: *" groups together, wildcards honoured) allows the listing
    pages /a/...-jobs-in-egypt with ?start=N and disallows keyword search (?q=, "Block search queries"), filters and
    tracking parameters. So this never searches: it reads the one listing of everything and stops where the last
    read began. Do not add ?q= or filters to it. emp: list, hours (36), max_pages (12), gap; days_missed (from
    run.py): it then reaches back over the days whose read failed or never ran, three at most."""
    http.set_gap("wuzzuf.net", emp.get("gap", WUZZUF_GAP))
    slug = emp.get("list") or "jobs-in-egypt"
    missed = min(emp.get("days_missed", 0), 3)
    since = _cairo_now() - timedelta(hours=emp.get("hours", WUZZUF_HOURS) + 24 * missed)
    budget = emp.get("max_pages", WUZZUF_MAX_PAGES) + 8 * missed
    jobs, meta = {}, {"list": slug, "pages": 0, "since": since.strftime("%Y-%m-%d %H:%M")}
    for page in range(budget):
        what = "wuzzuf %s page %d" % (slug, page)
        path = "/a/%s%s" % (slug, "?start=%d" % page if page else "")
        rows, total = _wuzzuf_rows(_page(http.get("https://wuzzuf.net" + path), what), path, what)
        meta["pages"] += 1
        meta["total"] = total
        if not rows:
            if not page:
                raise SourceError("%s: no postings on the first page" % what)
            break
        times = [r["_time"] for r in rows if r["_time"]]
        if not times:
            raise SourceError("%s: no posting has a readable date" % what)
        for r in rows:
            when = r.pop("_time")
            if when is None or when >= since:
                jobs.setdefault(r["url"], r)
        in_order = all(a >= b for a, b in zip(times, times[1:]))
        if not in_order:
            meta["out_of_order"] = meta.get("out_of_order", 0) + 1
        # Newest first, so the first posting from before `since` ends the read. If a page is not in order (a
        # promoted ad on top), only a page with nothing new on it does.
        if min(times) < since and (in_order or max(times) < since):
            break
    else:
        meta["capped"] = True  # older postings were left unread: raise max_pages, or read more often
    return list(jobs.values()), meta


def _wuzzuf_rows(text, path, what):
    """(postings, how many the listing has) of one listing page."""
    i = text.find(WUZZUF_STATE)
    if i < 0:
        raise SourceError("%s: no job data in the page (a new layout, or a bot check)" % what)
    try:
        state, _ = json.JSONDecoder().raw_decode(text, i + len(WUZZUF_STATE))
        entities = state["entities"]
        found = list(state["browsingPage"]["sets"].items())
        postings = entities["job"]["collection"] or {}
        companies = entities["company"]["collection"] or {}
    except (ValueError, KeyError, TypeError) as e:
        raise SourceError("%s: the job data changed shape (%s: %s)" % (what, type(e).__name__, str(e)[:80]))
    if len(found) != 1:
        raise SourceError("%s: %d result lists in the page instead of one" % (what, len(found)))
    address, listing = found[0]
    if address.lower() != path.lower():  # it would read the same page again and again
        raise SourceError("%s: the site answered with %s" % (what, address[:80]))
    order = listing.get("resultsOrder") or []
    rows = [_wuzzuf_job(postings[k], companies) for k in order if k in postings]
    if order and not rows:
        raise SourceError("%s: %d results listed, none of them in the page's data" % (what, len(order)))
    return rows, listing.get("totalResultsCount") or 0


def _hidden(ad):
    """The name of an employer that hides its own: with the ad's number, since a job is known by its employer and title,
    and two hidden employers are not one. No brackets: the comparison of names drops what stands in them."""
    return "Confidential ad %s" % ad


def _wuzzuf_job(posting, companies):
    a = posting["attributes"]
    ref = ((posting.get("relationships") or {}).get("company") or {}).get("data") or {}
    company = (companies.get(str(ref.get("id"))) or {}).get("attributes") or {}
    place = a.get("location") or {}
    level = clean((a.get("careerLevel") or {}).get("name"))
    title, original = _wuzzuf_text(a, "title")
    try:
        when = datetime.strptime(clean(a.get("postedAt")), "%m/%d/%Y %H:%M:%S")
    except ValueError:
        when = None
    desc = [_wuzzuf_facts(a, level), _wuzzuf_text(a, "description")[0], _wuzzuf_text(a, "requirements")[0]]
    skills = [clean(k.get("name")) for k in a.get("keywords") or [] if k]
    if skills:
        desc.append("Skills: %s." % ", ".join(s for s in skills if s))
    if original != title:
        desc.append("Original title: %s." % original)
    job = {
        "source": "wuzzuf",
        "source_type": "wuzzuf",
        "employer": clean(company.get("name")) or _hidden(clean(a.get("uri")).rsplit("/", 1)[-1].split("-")[0]),
        "sector": "",
        "title": title,
        "location": ", ".join(clean((place.get(k) or {}).get("name")) for k in ("area", "city", "country")
                              if clean((place.get(k) or {}).get("name"))),
        "posted": when.date() if when else None,
        "url": "https://wuzzuf.net/" + clean(a.get("uri")).lstrip("/"),
        "url_direct": clean(a.get("redirectUrl")),  # the employer's own posting, where Wuzzuf sends applicants
        "desc": " ".join(d for d in desc if d),
        "_time": when,
    }
    if level.lower() in WUZZUF_LEVELS:
        job["_level"] = WUZZUF_LEVELS[level.lower()]
    return job


def _wuzzuf_text(a, field):
    """(text, the text as posted): Wuzzuf's own English version when the poster wrote in Arabic, because the
    collector's rules read English."""
    posted = strip_html(a.get(field))
    if ARABIC_LETTER_RE.search(posted):
        english = strip_html(((a.get("userContentTranslations") or {}).get(field) or {}).get("en"))
        if english:
            return english, posted
    return posted, posted


def _wuzzuf_facts(a, level):
    """What the poster filled in beside the text, first and in the words the collector's rules look for
    ("Experience needed: 1 to 3 years", "Gender: females only")."""
    years = a.get("workExperienceYears") or {}
    low, high = years.get("min"), years.get("max")
    facts = []
    if low is not None and high is not None and high > low:
        facts.append("Experience needed: %d to %d years" % (low, high))
    elif low is not None:
        facts.append("Experience needed: %d%s years" % (low, "" if low == high or not low else "+"))
    elif high is not None:
        facts.append("Experience needed: 0 to %d years" % high)
    if level:
        facts.append("Career level: %s" % level)
    kinds = [clean(w.get("displayedName") or w.get("name")).replace("_", " ") for w in a.get("workTypes") or [] if w]
    if a.get("jobType") == "internship" and not any("intern" in k.lower() for k in kinds):
        kinds.append("Internship")
    if kinds:
        facts.append("Job type: %s" % ", ".join(kinds))
    gender = clean((a.get("candidatePreferences") or {}).get("gender"))
    if gender and not a.get("hideGender"):
        facts.append("Gender: %s" % gender.replace("_", " "))
    return "%s." % ". ".join(facts) if facts else ""


# ---------------------------------------------------------------- Egyincs (internships and first jobs: Egypt)

EGYINCS_API = "https://egyincs.com/wp-json/wp/v2"
EGYINCS_FIELDS = "id,date,link,title,content,class_list,felan-jobs_select_company"
EGYINCS_GAP = 2.0
EGYINCS_DAYS = 7
EGYINCS_MAX_PAGES = 3  # 100 opportunities a page; a week has about 50


def egyincs(http, emp):
    """egyincs.com: internships, graduate programmes and first jobs, picked by its editors from employers'
    announcements. Two requests to the public API its pages name (/wp-json/, allowed by robots.txt on 24 December
    2026): the opportunities of the last days, and the names of the employers behind them. Only EGYINCS_FIELDS may be
    asked for: they are what its public pages show. The API also answers with what the pages keep behind a sign-in
    (the employer's apply link) and with candidates' profiles; neither is this reader's business."""
    http.set_gap("egyincs.com", EGYINCS_GAP)
    after = today_dubai() - timedelta(days=emp.get("days", EGYINCS_DAYS))
    posts, page = [], 1
    while page <= EGYINCS_MAX_PAGES:
        resp = http.get("%s/jobs?per_page=100&page=%d&orderby=date&order=desc&after=%sT00:00:00&_fields=%s"
                        % (EGYINCS_API, page, after, EGYINCS_FIELDS))
        rows = _json(resp, "egyincs opportunities")
        if not isinstance(rows, list):
            raise SourceError("egyincs: the answer is not a list: %s" % str(rows)[:120])
        posts += rows
        if page >= int(resp.headers.get("X-WP-TotalPages") or 1):
            break
        page += 1
    if not posts:
        raise SourceError("egyincs: nothing posted since %s, which has not happened: the API changed" % after)

    ids = sorted({str(p.get("felan-jobs_select_company") or "") for p in posts} - {"", "0"}, key=int)
    names = {}
    for i in range(0, len(ids), 100):
        rows = _json(http.get("%s/company?per_page=100&_fields=id,title&include=%s"
                              % (EGYINCS_API, ",".join(ids[i: i + 100]))), "egyincs employers")
        names.update({str(c.get("id")): strip_html((c.get("title") or {}).get("rendered"))
                      for c in rows if isinstance(c, dict)})

    jobs, others = [], 0
    for p in posts:
        tags = _egyincs_tags(p.get("class_list"))
        if not tags["type"] & {"job", "internship"}:  # a course, a scholarship, an initiative
            others += 1
            continue
        jobs.append(_egyincs_job(p, tags, names.get(str(p.get("felan-jobs_select_company")), "")))
    return jobs, {"since": str(after), "posts": len(posts), "not_jobs": others, "employers_named": len(names)}


def _egyincs_tags(classes):
    """The labels the editors gave a post: {"type": {"job", "full-time"}, "career": {"fresh-graduate"}, ...}."""
    tags = {k: set() for k in ("type", "career", "experience", "gender", "place", "area")}
    for c in classes if isinstance(classes, list) else (classes or {}).values():
        for key, start in (("type", "jobs-type-"), ("career", "jobs-career-"), ("experience", "jobs-experience-"),
                           ("gender", "jobs-gender-"), ("place", "felan_location-"), ("area", "felan_state-")):
            if c.startswith(start):
                tags[key].add(c[len(start):])
    return tags


def _egyincs_job(p, tags, employer):
    whole = strip_html((p.get("title") or {}).get("rendered"))
    company = _english_part(employer) or employer
    title = _without_employer(_english_part(whole), company) or whole
    job = {
        "source": "egyincs",
        "source_type": "egyincs",
        "employer": company or _hidden(clean(p.get("id"))),
        "sector": "",
        "title": title,
        "location": ", ".join(_egyincs_places(tags) + ["Egypt"]),
        "posted": parse_date(p.get("date")),
        "url": clean(p.get("link")),
        "desc": " ".join(x for x in (_egyincs_facts(tags), strip_html((p.get("content") or {}).get("rendered"))) if x),
    }
    career = tags["career"]
    if career == {"student"}:
        job["_level"] = "internship"  # for people still enrolled: a graduate cannot take it
    elif career & {"fresh-graduate", "entry-level"}:
        job["_level"] = "entry level"
    elif "manager-lead" in career:
        job["_level"] = "director"
    return job


def _english_part(text):
    """The English half of a two-language title: what follows its last Arabic letter, less a leading year."""
    tail = ARABIC_LETTER_RE.split(text)[-1]
    return re.sub(r"^[\s–\-|:/()]*((19|20)\d\d\b)?[\s–\-|:/()]*", "", tail).strip()


TOKEN_RE = re.compile(r"[^\s\-–|:,()]+")


def _without_employer(title, company):
    """'Amazon Egypt Software Dev Engineer Internship' as 'Software Dev Engineer Internship'. The board writes some
    employers with both their names ('Abu Dhabi Islamic Bank ADIB Egypt'), and a title starts with either."""
    def plain(word):
        return word.lower().replace("’", "'").replace("‘", "'")
    name = TOKEN_RE.findall(company)
    short = next((i for i, w in enumerate(name) if i and re.fullmatch(r"[A-Z&]{2,}", w)), None)
    names = [name] + ([name[:short], name[short:]] if short else [])
    words = list(TOKEN_RE.finditer(title))
    skip = 1 if words and plain(words[0].group(0)) == "the" else 0
    cut = 0
    for n in names + [n[:-1] for n in names if len(n) > 1 and plain(n[-1]) in ("egypt", "eg", "misr", "group")]:
        start = words[skip: skip + len(n)]
        if n and [plain(m.group(0)) for m in start] == [plain(w) for w in n]:
            cut = max(cut, start[-1].end())
    if cut:
        title = re.sub(r"^[\s–\-|:,]*((egypt|eg)\b)?[\s–\-|:,]*", "", title[cut:], flags=re.I) or title
    return re.sub(r"[\s–\-]*\bjobs?$", "", title, flags=re.I).strip() or title


def _egyincs_places(tags):
    def name(slug):
        return " ".join(w if w[:1].isdigit() or w in ("of", "al") else w.capitalize() for w in slug.split("-"))
    areas = [name(s) for s in sorted(tags["area"]) if not s.startswith("egypt")]
    places = [name(s) for s in sorted(tags["place"]) if not s.startswith("egypt")]
    return list(dict.fromkeys(places + areas))[:4]


def _egyincs_facts(tags):
    """The editors' labels in the words the collector's rules look for, ahead of the (mostly Arabic) text."""
    facts, spans = [], []
    for e in tags["experience"]:
        m = re.match(r"(\d{1,2})-(\d{1,2})$", e)
        if m:
            spans.append((int(m.group(1)), int(m.group(2))))
        elif e in ("0-exp", "no-experience"):
            spans.append((0, 0))
    if spans:
        low, high = min(s[0] for s in spans), max(s[1] for s in spans)
        facts.append("Experience needed: %s years" % ("%d to %d" % (low, high) if high > low else low))
    if tags["career"]:
        facts.append("Open to: %s" % ", ".join(sorted(c.replace("-", " ") for c in tags["career"])))
    kinds = sorted(t.replace("-", " ") for t in tags["type"] if t != "job")
    if kinds:
        facts.append("Job type: %s" % ", ".join(kinds))
    if len(tags["gender"]) == 1:
        facts.append("Gender: %s only" % {"female": "females", "male": "males"}.get(min(tags["gender"]), "any"))
    return "%s." % ". ".join(facts) if facts else ""


# ---------------------------------------------------------------- freehire (employers' job systems, one API)

FREEHIRE_API = "https://freehire.me/api/v1/agent/jobs/search"
FREEHIRE_CORE = ("software_engineering,backend,fullstack,devops,qa,data_engineering,data_science,data_analytics,ml_ai,"
                 "ai_engineering,it_support,system_administration,solutions_engineering,product,business_analysis")
FREEHIRE_WIDE = "support,customer_success,administration,operations,logistics,finance"
FREEHIRE_DAYS = 3
FREEHIRE_MAX_PAGES = 5
FREEHIRE_GAP = 1.5


def freehire(http, emp):
    """freehire.me: an open aggregator of employers' own job systems, with a public API made for programs (no key).
    Its terms give it free for personal, non-commercial use and name one's own job search. robots.txt allows
    /api/v1/ and disallows /api/v1/go/, its counted redirect to the employer's page: a link for people, never
    requested here. Its copies of LinkedIn, Bayt and the like are not asked for (source_type ats, company)."""
    http.set_gap("freehire.me", FREEHIRE_GAP)
    query = {"countries": emp.get("country", "eg"), "countries_only": "true", "source_type": "ats,company",
             "open_within_days": emp.get("days", FREEHIRE_DAYS), "category": emp.get("categories", FREEHIRE_CORE),
             "seniority_exclude": "senior,lead,staff,principal,c_level", "description_format": "text",
             "sort": "posted_at", "limit": 100}
    jobs, total = [], 0
    for page in range(FREEHIRE_MAX_PAGES):
        data = _json(http.get("%s?%s" % (FREEHIRE_API, urlencode(dict(query, offset=100 * page), safe=","))),
                     "freehire")
        meta = data.get("meta") or {}
        # its own warning: a filter it does not know is dropped, and the answer is then the whole world's jobs
        if meta.get("ignored_params") or meta.get("ignored_values"):
            raise SourceError("freehire: a filter was not understood: %s" % str(
                meta.get("ignored_params") or meta.get("ignored_values"))[:160])
        rows = data.get("data")
        if not isinstance(rows, list) or "total" not in meta:
            raise SourceError("freehire: the answer changed shape: %s" % str(data)[:120])
        total = meta["total"]
        for j in rows:
            kind = clean((j.get("enrichment") or {}).get("employment_type")).replace("_", " ")
            link = clean(j.get("apply_url"))
            jobs.append({
                "source": "freehire",
                "source_type": "freehire",
                "employer": clean(j.get("company")),
                "sector": "",
                "title": strip_html(j.get("title")),
                "location": clean(j.get("location")),
                "posted": parse_date(j.get("posted_at")),
                "url": "https://freehire.me/jobs/%s" % clean(j.get("public_slug")),
                "url_direct": link if link.startswith("http") else "",  # its redirect to the employer's posting
                "desc": " ".join(x for x in ("Job type: %s." % kind if kind else "",
                                             strip_html(j.get("description"))) if x),
                "_system": clean(j.get("source")),  # workday, oracle, zohorecruit ...: worth a reader of its own
            })
        if not rows or len(jobs) >= total:
            break
    else:
        return jobs, {"total": total, "capped": True}
    return jobs, {"total": total}


JOB_BOARDS = {"wuzzuf": wuzzuf, "egyincs": egyincs, "freehire": freehire}
