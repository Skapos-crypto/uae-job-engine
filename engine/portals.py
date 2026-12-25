"""Career portals beside those in engine/sources.py: the small-business hiring systems and the career sites that
employers in Egypt use. Any country can list them. Each reader is shaped like the ones there, (http, entry) ->
(jobs, meta), and reads the listing the site's own job search loads, where robots.txt allows it.

BOARDS   boards: rows of employers.yaml ({ats: zohorecruit, token: ..., name: ...}). They are not part of the probe.
READERS  a list of employers under the reader's own name (eightfold: [{name, base, domain}]); see each docstring.
DETAILS  the readers whose list leaves out the description: how one job's page is read. It returns the text, or
         (text, location), or a PageText that also carries the posting date the page states.

An entry's country is the country the process collects for, unless it says otherwise.
"""
import html
import json
import re
from datetime import datetime, timedelta
from urllib.parse import quote, unquote, urljoin, urlparse
from xml.etree import ElementTree

from .country import ACTIVE as HERE
from .sources import (ATTRAX_ITEM_RE, ATTRAX_MAX_PAGES, ATTRAX_TILE_RE, ATTRAX_TITLE_RE, AV_FIELD_RE, SourceError, _board_job, _json,
                      _page)
from .util import clean, in_country, parse_date, strip_html, today_dubai

# ---------------------------------------------------------------- shared by the readers below


def _host(token, suffix):
    """A token is a company's subdomain, or a full host when it has a dot (its own domain, or another
    data centre: "bevatel.zohorecruit.sa")."""
    return token if "." in token else "%s.%s" % (token, suffix)


def _place(*parts):
    """"Nasr City, Cairo, Egypt": the parts that say something, each once."""
    return ", ".join(dict.fromkeys(p for p in (clean(x) for x in parts) if p))


def _stated(**facts):
    """The facts a system keeps in fields of their own, put in front of the description so that the
    description rules (years of experience, entry level) read them: "Work experience: 0-1 year."."""
    return "".join("%s: %s. " % (k.replace("_", " ").capitalize(), clean(v)) for k, v in facts.items() if clean(v))


class PageText(str):
    """The text of one job page. posted (a date) and location are what the page states and its list left
    out: an attribute, so that code expecting a plain description keeps working."""
    posted, location = None, ""


def _page_text(text, posted=None, location=""):
    page = PageText(text)
    page.posted, page.location = parse_date(posted), clean(location)
    return page


# ---------------------------------------------------------------- Zoho Recruit

ZOHO_FIELD_RE = re.compile(r'<input type="hidden" value="([^"]*)"\s*id="(jobs|meta)"')
ZOHO_RECORD_RE = re.compile(r"var jobs = JSON\.parse\('(.*?)'\);", re.S)
JS_ESCAPE_RE = re.compile(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|.)", re.S)
JS_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}


def zohorecruit(http, board):
    """Zoho Recruit career sites: the page holds every opening as JSON in a hidden field. page is the
    career site's own name in its address, "Careers" unless changed. A filled position the site still
    shows is marked Publish: false. Each company chooses the fields its list shows: where it leaves the
    description out (and then mostly the date too), the job page has both (zohorecruit_detail)."""
    host, page = _host(board["token"], "zohorecruit.com"), board.get("page") or "Careers"
    text = _page(http.get("https://%s/jobs/%s" % (host, page)), "zohorecruit %s" % board["token"])
    fields = {name: value for value, name in ZOHO_FIELD_RE.findall(text)}
    try:
        rows = json.loads(html.unescape(fields["jobs"]))
        company = (json.loads(html.unescape(fields.get("meta") or "{}")).get("org_info") or {}).get("company_name")
    except (KeyError, ValueError, AttributeError):
        raise SourceError("zohorecruit %s: no list of openings in the page (no such career site?)" % board["token"])
    if not isinstance(rows, list):
        raise SourceError("zohorecruit %s: the openings are not a list" % board["token"])
    jobs = []
    for j in rows:
        if j.get("Publish") is False or not clean(j.get("id")):
            continue
        place = _place(j.get("City"), j.get("State"), j.get("Country"))
        if j.get("Remote_Job") is True:
            # a remote job often names no place: one paid in Egyptian pounds is Egypt's
            place = "%s (remote)" % place if place else "Remote, Egypt" if clean(j.get("Currency")) == "EGP" else "Remote"
        url = "https://%s/jobs/%s/%s" % (host, page, clean(j.get("id")))
        job = _board_job(board, "zohorecruit", j.get("Posting_Title") or j.get("Job_Opening_Name"), [place],
                         j.get("Date_Opened"), url, _zoho_text(j))
        if not clean(j.get("Job_Description")) or not job["posted"]:
            job["_detail"] = ("zohorecruit", url)
        jobs.append(job)
    return jobs, {"board_total": len(rows), "closed": len(rows) - len(jobs), "company": clean(company)}


def _zoho_text(j):
    return (_stated(work_experience=j.get("Work_Experience"), job_type=j.get("Job_Type"))
            + strip_html(j.get("Job_Description"))).strip()


def _js_string(literal):
    """What a JavaScript string literal says: \\x22 is a quote, \\- a dash; emoji come as two halves."""
    text = JS_ESCAPE_RE.sub(lambda m: chr(int(m.group(1)[1:], 16)) if len(m.group(1)) > 1
                            else JS_ESCAPES.get(m.group(1), m.group(1)), literal)
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def zohorecruit_detail(http, url):
    """The description, opening date and place from a Zoho job page: the page's script holds the job's
    whole record as an escaped JSON string."""
    m = ZOHO_RECORD_RE.search(_page(http.get(url), "zohorecruit detail"))
    try:
        record = json.loads(_js_string(m.group(1)))[0]
    except (AttributeError, IndexError, KeyError, ValueError):
        raise SourceError("zohorecruit detail: no job record in %s" % url)
    return _page_text(_zoho_text(record), record.get("Date_Opened"),
                      _place(record.get("City"), record.get("State"), record.get("Country")))


# ---------------------------------------------------------------- JazzHR

JAZZ_ID_DATE_RE = re.compile(r"^job_(\d{4})(\d{2})(\d{2})\d{6}_")


def jazzhr(http, board):
    """JazzHR (applytojob.com): the XML export feed lists a company's open jobs with descriptions. It has
    no date field, but a job's id starts with the moment it was created (job_20261215115716_...), the
    date the job page itself states as datePosted."""
    text = _page(http.get("https://app.jazz.co/feeds/export/jobs/%s" % board["token"]), "jazzhr %s" % board["token"])
    try:
        root = ElementTree.fromstring(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text).encode("utf-8"))
    except ElementTree.ParseError:
        raise SourceError("jazzhr %s: not the XML feed" % board["token"])
    if root.tag != "jobs":
        raise SourceError("jazzhr %s: unexpected feed <%s>" % (board["token"], root.tag))
    rows, jobs = root.findall("job"), []
    for j in rows:
        if clean(j.findtext("status")).lower() not in ("", "open"):
            continue
        made = JAZZ_ID_DATE_RE.match(clean(j.findtext("id")))
        jobs.append(_board_job(
            board, "jazzhr", j.findtext("title"), [_place(*(j.findtext(k) for k in ("city", "state", "country")))],
            "-".join(made.groups()) if made else None, j.findtext("url"),
            _stated(experience_level=j.findtext("experience"), job_type=j.findtext("type"))
            + strip_html(j.findtext("description"))))
    return jobs, {"board_total": len(rows), "company": clean(root.findtext("company"))}


# ---------------------------------------------------------------- Manatal (careers-page.com)

MANATAL_PAGES = 4
MANATAL_POSTED_RE = re.compile(r'"datePosted":\s*"([^"]+)"')
MANATAL_DAYS = 120  # the API returns no dates but filters by them: run.py's EMPLOYER_STALE_DAYS, asked of the server


def manatal(http, board):
    """Manatal career pages (www.careers-page.com/<token>), through Manatal's documented Career Page
    Public API. Its rows carry no date, so only openings created in the last MANATAL_DAYS are asked for
    (Raya CX: 40 of 168). assume_location stands in where a row names no place at all, for an employer
    whose jobs are in one country; days widens the window for a small employer that keeps standing
    openings. Most job pages state their date (manatal_detail)."""
    url = ("https://api.manatal.com/open/v3/career-page/%s/jobs/?page_size=100&ordering=-created_at"
           "&created_at__gte=%s" % (board["token"], today_dubai() - timedelta(days=board.get("days") or MANATAL_DAYS)))
    jobs, total, unplaced = [], 0, 0
    for page in range(1, MANATAL_PAGES + 1):
        data = _json(http.get("%s&page=%d" % (url, page)), "manatal %s" % board["token"])
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise SourceError("manatal %s: no list of openings in the answer" % board["token"])
        total = data.get("count") or 0
        for j in data["results"]:
            place = _place(j.get("city"), j.get("state"), j.get("country")) or clean(j.get("location_display"))
            unplaced += not place
            page_url = "https://www.careers-page.com/%s/job/%s" % (board["token"], clean(j.get("hash")))
            jobs.append(dict(_board_job(
                board, "manatal", j.get("position_name"), [place or board.get("assume_location", "")], None, page_url,
                _stated(job_type=clean(j.get("contract_details")).replace("_", " ")) + strip_html(j.get("description"))),
                _detail=("manatal", page_url)))
        if not data.get("next") or len(jobs) >= total:
            break
    return jobs, {"board_total": total, "unplaced": unplaced, "capped": len(jobs) < total}


def manatal_detail(http, url):
    """Only the posting date, which most job pages state for search engines (datePosted); the list had
    the description already, so the text is empty."""
    m = MANATAL_POSTED_RE.search(_page(http.get(url), "manatal detail"))
    return _page_text("", m.group(1) if m else None)


# ---------------------------------------------------------------- Breezy HR

BREEZY_CODE_RE = re.compile(r",\s*[A-Z]{2}$")


def breezy(http, board):
    """Breezy HR career portals: every open job as JSON at /json; verbose adds the description."""
    data = _json(http.get("https://%s.breezy.hr/json?verbose=true" % board["token"]), "breezy %s" % board["token"])
    if not isinstance(data, list):
        raise SourceError("breezy %s: not a list of openings" % board["token"])
    jobs, company = [], ""
    for j in data:
        company = company or clean((j.get("company") or {}).get("name"))
        locs = []
        for p in j.get("locations") or [j.get("location") or {}]:
            country = clean((p.get("country") or {}).get("name"))
            name = clean(p.get("name"))  # "Cairo, EG" or "Zamalek, Cairo Governorate"
            locs.append(_place(BREEZY_CODE_RE.sub("", name) if country else name, country)
                        + (" (remote)" if p.get("is_remote") else ""))
        jobs.append(_board_job(
            board, "breezy", j.get("name"), list(dict.fromkeys(locs)), j.get("published_date"), j.get("url"),
            _stated(job_type=(j.get("type") or {}).get("name")) + strip_html(j.get("description"))))
    return jobs, {"board_total": len(data), "company": company}


# ---------------------------------------------------------------- Recruitee

RECRUITEE_LEVELS = {"student_college": "student", "student_school": "student", "entry_level": "entry level",
                    "mid_level": "mid level", "experienced": "experienced", "manager": "manager",
                    "senior_manager": "senior manager", "executive": "executive", "senior_executive": "executive"}


def recruitee(http, board):
    """Recruitee career sites: every published offer as JSON at /api/offers/."""
    data = _json(http.get("https://%s/api/offers/" % _host(board["token"], "recruitee.com")),
                 "recruitee %s" % board["token"])
    if not isinstance(data, dict) or not isinstance(data.get("offers"), list):
        raise SourceError("recruitee %s: no list of offers in the answer" % board["token"])
    jobs, company = [], ""
    for o in data["offers"]:
        company = company or clean(o.get("company_name"))
        locs = [_place(p.get("city") or p.get("name"), p.get("state"), p.get("country"))
                for p in o.get("locations") or []] or [clean(o.get("location"))]
        if o.get("remote"):
            locs = ["%s (remote)" % l if l else "Remote" for l in locs]
        jobs.append(_board_job(
            board, "recruitee", o.get("title"), list(dict.fromkeys(locs)), o.get("published_at"), o.get("careers_url"),
            _stated(experience_level=RECRUITEE_LEVELS.get(o.get("experience_code"), ""))
            + strip_html("%s %s" % (clean(o.get("description")), clean(o.get("requirements"))))))
    return jobs, {"board_total": len(data["offers"]), "company": company}


# ---------------------------------------------------------------- BambooHR

BAMBOO_REMOTE = "1"  # locationType: 0 on site, 1 remote, 2 hybrid


def bamboohr(http, board):
    """BambooHR career pages: the open jobs as JSON at /careers/list, the JSON the page itself loads.
    Many rows name a city and no country ("CAIRO"); the job's own JSON has the country, the description and
    the date (bamboohr_detail). An unknown company is redirected to bamboohr.com, a web page."""
    base = "https://%s.bamboohr.com/careers" % board["token"]
    data = _json(http.get("%s/list" % base), "bamboohr %s" % board["token"])
    if not isinstance(data, dict) or not isinstance(data.get("result"), list):
        raise SourceError("bamboohr %s: no list of openings in the answer" % board["token"])
    jobs = []
    for j in data["result"]:
        there, ats = j.get("location") or {}, j.get("atsLocation") or {}
        place = _place(there.get("city") or ats.get("city"), there.get("state") or ats.get("state") or ats.get("province"),
                       ats.get("country"))
        if j.get("isRemote") or clean(j.get("locationType")) == BAMBOO_REMOTE:
            place = "%s (remote)" % place if place else "Remote"
        jobs.append(dict(_board_job(board, "bamboohr", j.get("jobOpeningName"), [place], None,
                                    "%s/%s" % (base, clean(j.get("id"))), ""),
                         _detail=("bamboohr", base, clean(j.get("id")))))
    return jobs, {"board_total": len(data["result"])}


def bamboohr_detail(http, base, jid):
    data = _json(http.get("%s/%s/detail" % (base, jid)), "bamboohr detail %s" % jid)
    job = ((data.get("result") or {}).get("jobOpening") or {}) if isinstance(data, dict) else {}
    if not job:
        raise SourceError("bamboohr detail %s: no job in the answer" % jid)
    where = job.get("location") or {}
    return _page_text(_stated(minimum_experience=job.get("minimumExperience"), job_type=job.get("employmentStatusLabel"))
                      + strip_html(job.get("description")), job.get("datePosted"),
                      _place(where.get("city"), where.get("state"), where.get("addressCountry")))


# ---------------------------------------------------------------- Taleo (Oracle Taleo Enterprise)

TALEO_PAGE = 25        # the career section's own page size; it ignores any other
TALEO_MAX_PAGES = 24
TALEO_FIELDS_RE = re.compile(r"_hlid:\s*\[([^\]]*)\]")
TALEO_VALUES_RE = re.compile(r"api\.fillList\('requisitionDescriptionInterface',\s*'descRequisition',\s*\[(.*?)\]\);", re.S)
TALEO_STRING_RE = re.compile(r"'((?:[^'\\]|\\.)*)'", re.S)
TALEO_DATES = ("%d/%b/%Y", "%d-%m-%y", "%d/%m/%Y")  # beside the shapes parse_date knows; each seen on a live site


def _taleo_date(value):
    """'Nov 30, 2026', '20/Dec/2026', '22-12-26, 5:51:05 PM' -> date, or None for text that is no date."""
    s = re.sub(r",?\s+\d{1,2}:\d{2}(:\d{2})?\s*([AP]M)?$", "", clean(value))
    for fmt in TALEO_DATES:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return parse_date(s) if re.search(r"\d{4}", s) else None


def _taleo_place(place, country):
    """'Egypt-Cairo-MERRYLAND' as 'Cairo, MERRYLAND, Egypt' is not worth the risk of a wrong split: the text
    stays as the site writes it, with the country added when an employer of one country leaves it out ("Giza")."""
    place = clean(place)
    if country and country.lower() not in place.lower():
        return "%s, %s" % (place, country) if place else country
    return place


def taleo(http, emp):
    """Taleo Enterprise career sections: the JSON their own job search page loads (POST, no session or token),
    25 jobs a page, urgent ones first, then newest first. host, section and portal come from the career
    section's own page: /careersection/{section}/jobsearch.ftl has portalNo in its source.

    A wrong portal number answers "career section unavailable" and no jobs, which is an error here.
    The columns differ by employer: the title is named by linkedColumn, places by locationsColumns, and the
    posting date is the other column that reads as a date (CIB shows none). country is for employers of one
    country, whose places leave it out; assume_location stands in for a list without places (e& Egypt, Elsewedy
    Electric) until a candidate's job page gives the real one (taleo_detail), as for Avature."""
    host, section, portal = emp["host"], emp["section"], str(emp["portal"])
    base = "https://%s/careersection" % host
    country = emp.get("country", "")
    empty = lambda *ids: {"searchFilterSelections": [{"id": i, "selectedValues": []} for i in ids]}  # noqa: E731
    jobs, seen, total = [], set(), 0
    for page in range(1, TALEO_MAX_PAGES + 1):
        body = {"multilineEnabled": False, "pageNo": page,
                "sortingSelection": {"sortBySelectionParam": "3", "ascendingSortingOrder": "false"},
                "fieldData": {"fields": {"KEYWORD": "", "LOCATION": ""}, "valid": True},
                "filterSelectionParam": empty("POSTING_DATE", "LOCATION", "JOB_FIELD"),
                "advancedSearchFiltersSelectionParam": empty("ORGANIZATION", "LOCATION", "JOB_FIELD", "JOB_NUMBER",
                                                             "URGENT_JOB", "JOB_SHIFT")}
        data = _json(http.post("%s/rest/jobboard/searchjobs?lang=en&portal=%s" % (base, portal), json=body,
                               headers={"Content-Type": "application/json", "tz": "GMT+02:00"}),
                     "taleo %s" % emp["name"])
        if data.get("careerSectionUnAvailable"):
            raise SourceError("taleo %s: career section unavailable (switched off, or a wrong portal number)" % emp["name"])
        rows, total = data.get("requisitionList"), (data.get("pagingData") or {}).get("totalCount")
        # an answer without its list is not an employer without openings: that would close all its roles. The count may
        # be a job or two above what the pages hold (CIB 49 for 48)
        if not isinstance(rows, list) or total is None or (not rows and total - len(seen) > (0 if page == 1 else 5)):
            raise SourceError("taleo %s: no list of openings in the answer (page %d)" % (emp["name"], page))
        for q in rows:
            number, cols = clean(q.get("contestNo")), q.get("column") or []
            if not number or number in seen or not cols:
                continue
            seen.add(number)
            at = q.get("linkedColumn") or 0
            title = clean(cols[at]) if at < len(cols) else clean(cols[0])
            places, posted = [], None
            for i, value in enumerate(cols):
                if i in (q.get("locationsColumns") or []):
                    try:
                        places += [clean(x) for x in json.loads(value)]
                    except (TypeError, ValueError):
                        places.append(clean(value))
                elif i != at and posted is None:
                    posted = _taleo_date(value)
            where = "; ".join(_taleo_place(p, country) for p in places if p) or emp.get("assume_location") or country
            jobs.append({
                "source": "taleo:%s" % emp["name"],
                "source_type": "employer",
                "employer": emp["name"],
                "sector": emp.get("sector", ""),
                # e& Egypt writes the section behind the title: "MIS Analyst .Planning & support". One of them reads
                # like a senior's title: "CRM System Analyst.Customer and Partner Management"
                "title": re.sub(r"\s*\.[^.]*\bPartner Management\s*$", "", re.sub(r"\\+", "", title)),
                "location": where,
                "posted": posted,
                "url": "%s/%s/jobdetail.ftl?job=%s&lang=en" % (base, section, quote(number)),
                "desc": "",
                "_detail": ("taleo", base, section, number, country),
            })
        if not rows or page * TALEO_PAGE >= total:  # not by the rows: a page can be one short of 25
            break
    return jobs, {"total": total}


def taleo_detail(http, base, section, number, country=""):
    """(description, location) from a Taleo job page. The page fills itself from a list of values whose names
    are in _hlid, in the same order: reqlistitem.description, .qualification, .primarylocation ..."""
    text = _page(http.get("%s/%s/jobdetail.ftl?job=%s&lang=en" % (base, section, quote(number))), "taleo detail")
    names, values = [], []
    for m in TALEO_FIELDS_RE.finditer(text):
        found = TALEO_STRING_RE.findall(m.group(1))
        if "reqlistitem.title" in found:
            names = found
    m = TALEO_VALUES_RE.search(text)
    if m:
        values = TALEO_STRING_RE.findall(m.group(1))
    fields = {}
    for name, value in zip(names, values):
        value = re.sub(r"\\(.)", r"\1", value)
        if value.startswith("!*!"):  # Taleo's own mark for a value that holds HTML
            value = value[3:]
        fields.setdefault(name.replace("reqlistitem.", ""), strip_html(unquote(value)))
    parts = [fields.get(k) for k in ("description", "qualification")]
    places = [fields.get("primarylocation"), fields.get("otherlocations")]
    where = "; ".join(_taleo_place(p, country) for p in places if p)
    return " ".join(p for p in parts if p), where


# ---------------------------------------------------------------- Recruitera (Egypt, by the makers of Wuzzuf)

RECRUITERA = "https://app.recruitera.ai/api/public/v1"
RECRUITERA_MAX_PAGES = 10


def recruitera(http, emp):
    """Recruitera career sites (app.recruitera.ai/careers/{site}): the platform's public JSON, which the
    career page itself loads, 50 jobs a page with a cursor. It gives days since posting, not a date.
    location is a branch name as the employer typed it ("Head Office"), so country or assume_location is set
    for each employer; a job placed in another country says so ("UAE", "KSA") and keeps that."""
    site, country = emp["site"], emp.get("country", "")
    jobs, cursor, total = [], "", 0
    for _ in range(RECRUITERA_MAX_PAGES):
        data = _json(http.get("%s/%s/opportunities?per_page=50%s" % (
            RECRUITERA, quote(site), "&cursor=%s" % quote(cursor) if cursor else "")), "recruitera %s" % emp["name"])
        rows, meta = data.get("data"), data.get("meta") or {}
        # as for Taleo: an answer without its list must not close the employer's roles
        if not isinstance(rows, list) or "found" not in meta or (not rows and meta["found"] - len(jobs) > (0 if not jobs else 5)):
            raise SourceError("recruitera %s: no list of openings in the answer" % emp["name"])
        total = meta["found"] or total
        for j in rows:
            slug, days = clean(j.get("slug")), j.get("days_since_posting")
            where = clean(j.get("location"))
            if country and country.lower() not in where.lower() and not RECRUITERA_ABROAD_RE.search(
                    "%s %s" % (where, clean(j.get("title")))):
                where = "%s, %s" % (where, country) if where else country
            jobs.append({
                "source": "recruitera:%s" % emp["name"],
                "source_type": "employer",
                "employer": emp["name"],
                "sector": emp.get("sector", ""),
                "title": clean(j.get("title")),
                "location": where,
                "posted": today_dubai() - timedelta(days=int(days)) if isinstance(days, (int, float)) else None,
                "url": "https://app.recruitera.ai/careers/%s/%s" % (site, slug),
                "desc": " ".join(clean(j.get(k)) for k in ("excerpt", "employment_type") if j.get(k)),
                "_detail": ("recruitera", site, slug),
            })
        cursor = clean(meta.get("next_cursor"))
        if not rows or not cursor:
            break
    return jobs, {"total": total}


# places outside Egypt as Recruitera's employers write them, in the location or the title
RECRUITERA_ABROAD_RE = re.compile(
    r"\bUAE\b|emirates|dubai|abu dhabi|\bKSA\b|saudi|riyadh|jeddah|\bqatar\b|doha|kuwait|bahrain|\boman\b|muscat|"
    r"jordan|lebanon|iraq|libya|morocco|kenya|nigeria|\bUK\b|united kingdom|london|الإمارات|السعودية", re.I)


RECRUITERA_COUNTRIES = {"EG": "Egypt", "AE": "United Arab Emirates", "SA": "Saudi Arabia", "QA": "Qatar", "KW": "Kuwait",
                        "BH": "Bahrain", "OM": "Oman", "JO": "Jordan", "LB": "Lebanon", "IQ": "Iraq", "LY": "Libya",
                        "MA": "Morocco", "KE": "Kenya", "NG": "Nigeria", "GB": "United Kingdom"}


def recruitera_detail(http, site, slug):
    """(description, location) of a Recruitera job, from the same public JSON: the list has only the branch's
    name ("Head Office"), the job itself has its city and country code."""
    j = _json(http.get("%s/%s/jobs/%s" % (RECRUITERA, quote(site), quote(slug))), "recruitera detail %s" % slug)
    j = j.get("data") or {}
    place = j.get("location_details") or {}
    code = clean(place.get("country")).upper()
    where = ", ".join(x for x in (clean(place.get("city")), RECRUITERA_COUNTRIES.get(code, code)) if x) if code else ""
    parts = [j.get(k) for k in ("description", "responsibilities", "requirements")]
    level = clean(j.get("experience"))  # "Entry Level", "Experienced", "Manager": the employer's own label
    return strip_html(" ".join([clean(p) for p in parts if p] + (["Experience level: %s." % level] if level else []))), where


# ---------------------------------------------------------------- Eightfold career sites

EF_MAX_PAGES = 30  # the page size is fixed at 10: 300 jobs in one country


def _ef_json(resp, what, api):
    """The JSON of one answer. A site runs one of two front ends and answers 403 on the other one's
    path, naming the feature: that is a wrong 'api' in the config, not a refusal."""
    if resp.status_code == 403 and "PCSX" in (resp.text or "")[:200]:
        raise SourceError("%s: this site uses Eightfold's other front end, set api: %s in its entry" % (
            what, "apply" if api == "pcsx" else "pcsx"))
    data = _json(resp, what)
    if not isinstance(data, dict):
        raise SourceError("%s: unexpected answer, not a JSON object" % what)
    return data


def eightfold(http, emp):
    """Eightfold career sites: the JSON their own job search loads, 10 jobs a page, asked for one
    country, newest first. Sites on the current front end serve /api/pcsx/search, older ones
    (api: apply) /api/apply/v2/jobs. robots.txt there says "Disallow: /" and then allows /careers,
    /api/pcsx and /api/apply; the longest rule wins (RFC 9309), which Python's robotparser ignores."""
    base, domain, api = emp["base"].rstrip("/"), emp["domain"], emp.get("api", "pcsx")
    country, code = emp.get("country") or HERE.place_name, (emp.get("country_code") or HERE.place_code)
    what = "eightfold %s" % emp["name"]
    if api == "pcsx":
        url = "%s/api/pcsx/search?domain=%s&query=&location=%s&sort_by=timestamp&start=%%d" % (
            base, quote(domain), quote(country).replace("%", "%%"))
    else:
        url = "%s/api/apply/v2/jobs?domain=%s&location=%s&sort_by=timestamp&num=10&start=%%d" % (
            base, quote(domain), quote(country).replace("%", "%%"))
    here = re.compile(r"\b%s\b|(^|,\s*)%s\s*$" % (re.escape(country), re.escape(code)), re.I)
    jobs, seen, start, total, inside = [], set(), 0, 0, 0
    meta = {}
    for _ in range(EF_MAX_PAGES):
        data = _ef_json(http.get(url % start), what, api)
        block = data.get("data") if api == "pcsx" else data
        if not isinstance(block, dict) or not isinstance(block.get("positions"), list) or "count" not in block:
            raise SourceError("%s: no positions or count in the answer" % what)
        total = block["count"] or 0
        rows = block["positions"]
        if total and not rows and not jobs:
            raise SourceError("%s: says %d jobs but lists none" % (what, total))
        new = 0
        for p in rows:
            pid = clean(p.get("id"))
            if not pid or pid in seen:
                continue
            seen.add(pid)
            new += 1
            locs = [clean(x).strip(" ,") for x in (p.get("locations") or [p.get("location")]) if clean(x).strip(" ,")]
            coded = [clean(x) for x in (p.get("standardizedLocations") or []) if clean(x)]
            named = any(here.search(x) for x in locs)
            if not named and any(here.search(x) for x in coded):
                locs.append(country)  # "6th of October Plant" with the country only in the coded form
                named = True
            inside += named
            jobs.append({
                "source": "eightfold:%s" % emp["name"],
                "source_type": "employer",
                "employer": emp["name"],
                "sector": emp.get("sector", ""),
                "title": clean(p.get("name")),
                "location": "; ".join(dict.fromkeys(locs)),
                # the older front end's t_update is the time of a nightly sync, the same for every job
                "posted": parse_date(p.get("postedTs") if api == "pcsx" else p.get("t_create")),
                "url": "%s/careers/job/%s" % (base, pid),
                "desc": "",
                "_detail": ("eightfold", base, domain, api, pid),
            })
        start += len(rows)
        if total > EF_MAX_PAGES * 10 and not inside:
            # a whole page of other places, and more pages than are read: the country was ignored
            raise SourceError("%s: asked for %s, got %d jobs worldwide" % (what, country, total))
        if not rows or not new or start >= total:
            break
    else:
        meta["capped"] = True
    # a few postings come back for a country they do not name (Teva, Softtek): run.py's location check
    # drops them, this only counts them
    meta.update(total=total, elsewhere=len(jobs) - inside)
    return jobs, meta


def eightfold_detail(http, base, domain, api, pid):
    if api == "pcsx":
        url = "%s/api/pcsx/position_details?position_id=%s&domain=%s&hl=en" % (base, quote(pid), quote(domain))
        data = _ef_json(http.get(url), "eightfold detail %s" % pid, api).get("data") or {}
        return strip_html(data.get("jobDescription"))
    url = "%s/api/apply/v2/jobs/%s?domain=%s" % (base, quote(pid), quote(domain))
    return strip_html(_ef_json(http.get(url), "eightfold detail %s" % pid, api).get("job_description"))


# ---------------------------------------------------------------- Avature folder portals

AVF_MAX_PAGES = 40  # Siemens lists 6 jobs a page whatever is asked for: 240 jobs in one country
AVF_PAGE = 50        # what a page is asked to hold (Omterra honours it)
AVF_ARTICLE_RE = re.compile(r'<article class="article article--result[^"]*"[^>]*>(.*?)</article>', re.S)
AVF_LINK_RE = re.compile(r'<a class="[^"]*" href="([^"]+/(?:Job|Folder)Detail/[^"]+)"[^>]*>(.*?)</a>', re.S)
# Siemens: city, state and country in spans of their own, up to the job ID; Omterra: one paragraph
AVF_PLACE_RE = re.compile(r'class="list-item-location">(.*?)(?=<span class="separator"[^>]*>&nbsp;|<span class="list-item-jobId|</div>)|'
                          r'header__text__location[^"]*">(.*?)</p>', re.S)
AVF_DATE_RE = re.compile(r"(?:Date Posted|Posted since)\s*:?\s*(?:<[^>]+>\s*)*(\d{1,2}-[A-Z][a-z]{2}-\d{4})")
AVF_TEXT_RE = re.compile(r'<p class="article__header__text__description">(.*?)</p>', re.S)
AVF_TOTAL_RE = re.compile(r"\b(\d+)\+?\s+results\b", re.I)  # "1 - 6 of 76 results", "13 results"
AVF_NONE_RE = re.compile(r"no results match|no jobs found", re.I)  # what an empty search says instead


def _avf_place(value):
    """"Cairo , Al Qahirah , Egypt" -> "Cairo, Al Qahirah, Egypt"."""
    return re.sub(r"\s*,\s*", ", ", strip_html(value)).strip(" ,")


def avature_folders(http, emp):
    """Avature folder portals: the HTML list of the portal's own keyword search for the country, newest
    first (its RSS feed stops at 20 jobs and cannot be paged). The word matches anywhere in a posting, so
    run.py's location check drops the ones that only mention the country."""
    base, country = emp["base"].rstrip("/"), emp.get("country") or HERE.place_name
    what = "avature %s" % emp["name"]
    url = ("%s/%s/%s?folderRecordsPerPage=%d&folderSort=postedDate&folderSortDirection=DESC&folderOffset=%%d"
           % (base, emp.get("list", "SearchJobs"), quote(country).replace("%", "%%"), AVF_PAGE))
    jobs, seen, offset, total, meta = [], set(), 0, None, {}
    for _ in range(AVF_MAX_PAGES):
        text = _page(http.get(url % offset), what)
        found = [(AVF_LINK_RE.search(row), row) for row in AVF_ARTICLE_RE.findall(text)]
        rows = [(link, row) for link, row in found if link]
        words = strip_html(re.sub(r"<(script|style|svg)[^>]*>.*?</\1>", " ", text, flags=re.S))
        m = AVF_TOTAL_RE.search(words)
        if m:
            total = int(m.group(1))
        elif total is None:
            if not AVF_NONE_RE.search(words):
                raise SourceError("%s: the page states no number of results, its layout changed" % what)
            total = 0
        if total and not rows and not jobs:
            raise SourceError("%s: says %d jobs but no row could be read" % (what, total))
        new = 0
        for link, row in rows:
            href = html.unescape(link.group(1))
            if href in seen:
                continue
            seen.add(href)
            new += 1
            place, date, teaser = AVF_PLACE_RE.search(row), AVF_DATE_RE.search(row), AVF_TEXT_RE.search(row)
            where = _avf_place(place.group(1) or place.group(2)) if place else ""
            if not where or where.lower() == "multiple locations":
                # found by the country's name; the job page gives the real places (avature_folders_detail)
                where = "Multiple locations; %s" % country
            jobs.append({
                "source": "avature:%s" % emp["name"],
                "source_type": "employer",
                "employer": emp["name"],
                "sector": emp.get("sector", ""),
                "title": strip_html(link.group(2)),
                "location": where,
                "posted": parse_date(date.group(1)) if date else None,  # Siemens' list has no dates
                "url": href,
                "desc": strip_html(teaser.group(1)) if teaser else "",
                "_detail": ("avature_folders", href),
            })
        offset += len(rows)
        if not rows or not new or offset >= total:
            break
    else:
        meta["capped"] = True
    meta["total"] = total
    return jobs, meta


def avature_folders_detail(http, url):
    """(description, location) from a folder portal's job page."""
    text = _page(http.get(url), "avature detail")
    # "Location(s): New Cairo - Al Qahirah - Egypt", or "Any Siemens location in: Egypt" where the list says
    # "Multiple Locations". Omterra's page has no labelled location; its list has one already.
    where = [strip_html(re.sub(r"</(li|p|div|span)>", "; ", value)) for label, value in AV_FIELD_RE.findall(text)
             if re.search(r"\blocations?\b", strip_html(label), re.I)]
    i = text.find("article__content__view")
    if i < 0:
        return _page_text("")
    body = re.sub(r"<(style|script|svg)[^>]*>.*?</\1>", " ", text[text.rfind("<", 0, i):i + 60000], flags=re.S)
    text = strip_html(body)
    return _page_text(text, avature_folders_posted(text), re.sub(r"(\s*;\s*)+", "; ", "; ".join(clean(w) for w in where)).strip("; "))


def avature_folders_posted(text):
    """The posting date in a job page's text ("Posted since 18-Dec-2026"), or None."""
    m = AVF_DATE_RE.search(text or "")
    return parse_date(m.group(1)) if m else None


# ---------------------------------------------------------------- IBM

IBM_API = "https://www-api.ibm.com/search/api/v2"  # app and scope are the ones ibm.com/careers/search names
IBM_FIELDS = {"country": "field_keyword_05", "level": "field_keyword_18", "place": "field_keyword_19"}
IBM_PAGE, IBM_MAX_PAGES = 100, 5
# IBM's own level, for the postings whose title does not say it ("Data Engineer-Data Warehouse" is an
# internship). Written like the labels LinkedIn gives, which run.py's final_checks() reads as _level.
IBM_LEVELS = {"internship": "internship", "entry level": "entry level"}


def ibm(http, emp=None):
    """IBM: the JSON of its careers search, one country, newest first, whole descriptions included."""
    emp = emp if isinstance(emp, dict) else {}
    name, country = emp.get("name", "IBM"), emp.get("country") or HERE.place_name
    at = IBM_FIELDS["country"]
    jobs, seen, total, offset, meta = [], set(), 0, 0, {}
    for _ in range(IBM_MAX_PAGES):
        body = {"appId": "careers", "scopes": ["careers2"], "lang": "zz", "sm": {"query": "", "lang": "zz"},
                "query": {"bool": {"must": []}}, "post_filter": {"term": {at: country}},
                # counted before the filter: tells "no job there" from "the country field was renamed"
                "aggs": {"countries": {"terms": {"field": at, "size": 200}}},
                "size": IBM_PAGE, "from": offset, "sort": [{"dcdate": "desc"}],
                "_source": ["title", "url", "body", "dcdate"] + sorted(IBM_FIELDS.values())}
        data = _json(http.post(IBM_API, json=body, headers={"Content-Type": "application/json"}), "ibm")
        block = data.get("hits") if isinstance(data, dict) else None
        if not isinstance(block, dict) or not isinstance(block.get("hits"), list):
            raise SourceError("ibm: no hits in the answer")
        found = block.get("total")
        total = int(found.get("value") or 0) if isinstance(found, dict) else int(found or 0)
        countries = ((data.get("aggregations") or {}).get("countries") or {}).get("buckets") or []
        if not total and not countries:
            raise SourceError("ibm: no job in any country, the search's fields may have changed")
        rows = block["hits"]
        if total and not rows and not jobs:
            raise SourceError("ibm: says %d jobs but lists none" % total)
        for hit in rows:
            s = hit.get("_source") or {}
            url, title = clean(s.get("url")), clean(s.get("title"))
            if not url or not title or url in seen:
                continue
            if clean(s.get(at)) != country:
                raise SourceError("ibm: asked for %s and got a job in %s" % (country, clean(s.get(at)) or "no country"))
            seen.add(url)
            place = clean(s.get(IBM_FIELDS["place"])).rsplit(",", 1)[0]  # "Giza, EG"
            job = {
                "source": "ibm",
                "source_type": "employer",
                "employer": name,
                "sector": emp.get("sector", "big tech"),
                "title": title,
                "location": ", ".join(p for p in (place, country) if p),
                "posted": parse_date(s.get("dcdate")),
                "url": url,
                "desc": strip_html(s.get("body")),
            }
            level = IBM_LEVELS.get(clean(s.get(IBM_FIELDS["level"])).lower())
            if level:
                job["_level"] = level
            jobs.append(job)
        offset += len(rows)
        if not rows or offset >= total:
            break
    else:
        meta["capped"] = True
    if total and not jobs:
        raise SourceError("ibm: %d jobs listed, none with a title and a link" % total)
    meta["total"] = total
    return jobs, meta


# ---------------------------------------------------------------- Phenom, one country

PHENOM_COUNTRY_PAGE = 100
PHENOM_COUNTRY_MAX = 500


def phenom_country(http, emp):
    """Phenom sites answer their country filter with JSON at /widgets (robots.txt disallows apply,
    chatbot and tracking paths, not this one). country is written as the site writes it ("EGYPT" at
    Orange, "Egypt" elsewhere); a name the site does not know finds nothing, so "countries" in the
    answer's meta says what it does know."""
    base = emp["base"].rstrip("/")
    u = urlparse(base)
    place, lang = (u.path.strip("/").split("/") + ["en"])[:2]
    jobs, seen, offset, total = [], set(), 0, 0
    known = {}
    while offset < PHENOM_COUNTRY_MAX:
        body = {"ddoKey": "refineSearch", "pageName": "search-results", "siteType": "external",
                "deviceType": "desktop", "country": place, "lang": "%s_%s" % (lang, place), "from": offset,
                "size": PHENOM_COUNTRY_PAGE, "jobs": True, "counts": True, "all_fields": ["country"],
                "keywords": "", "global": True, "clearAll": False, "jdsource": "facets",
                "selected_fields": {"country": [emp["country"]]}, "locationData": {}}
        data = _json(http.post("%s://%s/widgets" % (u.scheme, u.netloc), json=body,
                               headers={"Accept": "application/json"}), "phenom %s" % emp["name"])
        found = data.get("refineSearch") if isinstance(data, dict) else None
        if not isinstance(found, dict) or found.get("status") not in (200, "200", None):
            raise SourceError("phenom %s: no search result" % emp["name"])
        total = found.get("totalHits") or 0
        block = found.get("data") or {}
        for a in block.get("aggregations") or []:
            if a.get("field") == "country":
                known = a.get("value") or {}
        page = block.get("jobs") or []
        for j in page:
            jid = clean(j.get("jobId"))
            if not jid or jid in seen:
                continue
            seen.add(jid)
            locs = [clean(j.get("location"))] + [clean(x) for x in (j.get("multi_location") or [])]
            if emp["country"].lower() not in " ".join(locs).lower():  # HPE: "Cairo, 11865"
                locs.append(emp["country"])
            jobs.append({
                "source": "phenom:%s" % emp["name"],
                "source_type": "employer",
                "employer": emp["name"],
                "sector": emp.get("sector", ""),
                "title": clean(j.get("title")),
                "location": "; ".join(dict.fromkeys(l for l in locs if l)),
                "posted": parse_date(j.get("postedDate")),
                "url": "%s/job/%s" % (base, jid),
                "desc": clean(j.get("descriptionTeaser")),
                "_detail": ("phenom", base, jid),
            })
        offset += len(page)
        if not page or offset >= total:
            break
    if not total and known and emp["country"] not in known:
        raise SourceError("phenom %s: the site knows no country %r; it knows %s"
                          % (emp["name"], emp["country"], ", ".join(sorted(known))[:160]))
    if total and not jobs:
        raise SourceError("phenom %s: says %d jobs but lists none" % (emp["name"], total))
    return jobs, {"total": total}


# ---------------------------------------------------------------- Concentrix

CONCENTRIX_JOBS_RE = re.compile(r'<script[^>]*\bid="jobsData"[^>]*>(.*?)</script>', re.S)


def concentrix(http, emp):
    """jobs.concentrix.com writes its search result into the page as JSON (<script id="jobsData">): one
    request returns every open job of the country asked for, with its description. robots.txt allows
    everything and asks for 10 seconds between requests."""
    base = emp["base"].rstrip("/")
    http.set_gap(urlparse(base).netloc, emp.get("crawl_delay") or 10)
    country = emp.get("country") or HERE.place_name
    text = _page(http.get("%s/job-search/?country=%s" % (base, quote(country)), headers={"Accept": "text/html"}),
                 "concentrix")
    m = CONCENTRIX_JOBS_RE.search(text)
    try:
        data = json.loads(m.group(1)) if m else {}
    except ValueError:
        data = {}
    if not data.get("ok") or not isinstance(data.get("data"), list):
        raise SourceError("concentrix: no job list in the page")
    jobs, hidden = [], 0
    for j in data["data"]:
        jid, title = clean(j.get("ats_external_id")), clean(j.get("job_title")) or clean(j.get("campaign_title"))
        if clean(j.get("publish_on_job_listing")) == "0" or clean(j.get("allow_applications")) == "0" \
                or "#righthead" in clean(j.get("long_description")).lower():  # the site hides these itself
            hidden += 1
            continue
        if not jid or not title:
            continue
        place = [clean(j.get(k)) for k in ("city", "state", "country")]
        jobs.append({
            "source": "concentrix",
            "source_type": "employer",
            "employer": emp["name"],
            "sector": emp.get("sector", ""),
            "title": title,
            "location": ", ".join(dict.fromkeys(p for p in place if p)),
            "posted": parse_date(j.get("created_at")),
            "url": "%s/job/?id=%s" % (base, quote(jid)),
            "desc": strip_html(" ".join(clean(j.get(k)) for k in ("short_description", "long_description"))),
        })
    return jobs, {"listed": len(data["data"]), "hidden": hidden}


# ---------------------------------------------------------------- Shazamme (Sutherland)

SHAZAMME = "https://shazamme.io/Job-Listing/src/php/actions?dudaSiteID=%s&action=Get%%20Jobs"


def shazamme(http, emp):
    """Career sites built with the Shazamme plugin: the JSON their own results page falls back on,
    every open job with its description in one answer (3.4 MB for Sutherland's 480 jobs worldwide).
    It takes no country, so emp["country"] keeps one country's jobs. site_id is the "SiteAlias" in
    the site's page source. No robots.txt rule on either host (24 Dec 2026)."""
    data = _json(http.get(SHAZAMME % emp["site_id"], timeout=90), "shazamme %s" % emp["name"])
    if not isinstance(data, list) or (data and not isinstance(data[0].get("data"), dict)):
        raise SourceError("shazamme %s: not a list of jobs" % emp["name"])
    base, wanted = emp["base"].rstrip("/"), clean(emp.get("country")).lower()
    jobs = []
    for row in data:
        j = row.get("data") or {}
        title, slug, country = clean(j.get("jobName")), clean(row.get("page_item_url")), clean(j.get("country"))
        if not title or not slug or j.get("activeStatus") is False:
            continue
        if wanted and country.lower() != wanted:
            continue
        # "//ALEXANDRIA GOVERNORATE" is how a few postings write the state
        place = [clean(j.get(k)).strip("/ ") for k in ("city", "state", "country")]
        jobs.append({
            "source": "shazamme:%s" % emp["name"],
            "source_type": "employer",
            "employer": emp["name"],
            "sector": emp.get("sector", ""),
            "title": title,
            "location": ", ".join(dict.fromkeys(p for p in place if p)),
            "posted": _us_date(j.get("postedDate")) or parse_date(j.get("addedOnUTC")),
            "url": "%s/job-details/%s" % (base, slug),
            "desc": strip_html(j.get("fullDescription")),
        })
    if not jobs:  # a wrong or changed site_id is answered with an empty list, not with an error
        raise SourceError("shazamme %s: %d jobs in the feed, none in %s: the site id or the country field changed"
                          % (emp["name"], len(data), emp.get("country") or "any country"))
    return jobs, {"all_jobs": len(data), "country_jobs": len(jobs)}


def _us_date(value):
    """'12-24-2026' -> a date (parse_date does not read month-first dates)."""
    try:
        return datetime.strptime(clean(value), "%m-%d-%Y").date()
    except ValueError:
        return None


# ---------------------------------------------------------------- TalentBrew (Radancy) career sites

TB_MAX_PAGES = 15
TB_PLACE, TB_PLACE_ID = "egypt-jobs", "357994"
TB_RESULTS_RE = re.compile(r'<section[^>]*\bid="search-results"[^>]*>')
TB_ITEM_RE = re.compile(r'<li\b[^>]*>(?:(?!</li>).)*?<a\b[^>]*href="([^"]*/job/[^"]+)"[^>]*data-job-id="(\d+)"[^>]*>(.*?)</a>'
                        r'(.*?)</li>', re.S)
TB_TITLE_RE = re.compile(r"<h[23][^>]*>(.*?)</h[23]>", re.S)
TB_LOCATION_RE = re.compile(r'<span[^>]*class="[^"]*\bjob-location\b[^"]*"[^>]*>(.*?)</span>', re.S)
TB_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b")
TB_LD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


def _tb_number(tag, name):
    m = re.search(r'%s="(\d+)"' % name, tag)
    return int(m.group(1)) if m else None


def talentbrew(http, emp):
    """TalentBrew (Radancy) career sites. Their job search (/search-jobs/) is often disallowed by
    robots.txt, but every site also has a plain page per country, /location/egypt-jobs/{org}/{country}/2,
    which lists that country's jobs, 8 to 15 a page, and links its next pages as .../2/2, .../2/3."""
    base = emp["base"].rstrip("/")
    place, place_id = emp.get("place") or TB_PLACE, emp.get("place_id") or TB_PLACE_ID
    first = "%s/location/%s/%s/%s/2" % (base, place, emp["org"], place_id)
    jobs, seen, total, pages = [], set(), None, 1
    page = 1
    while page <= min(pages, TB_MAX_PAGES):
        text = _page(http.get(first if page == 1 else "%s/%d" % (first, page)), "talentbrew %s" % emp["name"])
        tag = TB_RESULTS_RE.search(text)
        if not tag or _tb_number(tag.group(0), "data-total-results") is None:
            raise SourceError("talentbrew %s: no result list in the page" % emp["name"])
        if 'data-facet-term="%s"' % place_id not in tag.group(0):
            raise SourceError("talentbrew %s: the page is not limited to the country" % emp["name"])
        total = _tb_number(tag.group(0), "data-total-results")
        pages = _tb_number(tag.group(0), "data-total-pages") or 1
        if not total:
            break
        block = text[tag.end():]
        block = block[block.find('id="search-results-list"'):].split('id="search-filters"', 1)[0]
        new = 0
        for href, jid, inside, after in TB_ITEM_RE.findall(block):
            title, where = TB_TITLE_RE.search(inside), TB_LOCATION_RE.search(inside + after)
            if jid in seen or not title:
                continue
            seen.add(jid)
            new += 1
            date = TB_DATE_RE.search(strip_html(inside + after))
            url = urljoin(first, html.unescape(href))
            jobs.append({
                "source": "talentbrew:%s" % emp["name"],
                "source_type": "employer",
                "employer": emp["name"],
                "sector": emp.get("sector", ""),
                "title": strip_html(title.group(1)),
                "location": _tb_place(where, emp.get("country") or HERE.place_name),
                "posted": _tb_date(date) if date else None,  # TTEC's list has no dates, the job page does
                "url": url,
                "desc": "",
                "_detail": ("talentbrew", url),
            })
        if not new:
            raise SourceError("talentbrew %s: %d jobs announced, none found on page %d" % (emp["name"], total, page))
        page += 1
    return jobs, {"total": total, "pages": pages}


def _tb_place(where, country):
    """The location a result shows. The page lists one country only, so a result that shows none, or
    "Multiple Locations", gets the country's name."""
    text = re.sub(r"^Locations?:\s*", "", strip_html(where.group(1)) if where else "", flags=re.I)
    return text if country.lower() in text.lower() else "; ".join(x for x in (text, country) if x)


def _tb_date(m):
    """06/28/2026 is month first on these sites; 28/06/2026 can only be day first."""
    a, b, y = (int(x) for x in m.groups())
    try:
        return datetime(y, a, b).date() if a <= 12 else datetime(y, b, a).date()
    except ValueError:
        return None


def talentbrew_detail(http, url):
    """The description, location and posting date from the JobPosting data every TalentBrew job page carries."""
    text = _page(http.get(url), "talentbrew detail")
    for block in TB_LD_RE.findall(text):
        try:
            d = json.loads(block)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("@type") == "JobPosting" and d.get("description"):
            places = d.get("jobLocation") or []
            names = []
            for p in places if isinstance(places, list) else [places]:
                a = (p or {}).get("address") or {}
                names.append(", ".join(dict.fromkeys(
                    clean(a.get(k)) for k in ("addressLocality", "addressCountry") if clean(a.get(k)))))
            return _page_text(strip_html(d["description"]), d.get("datePosted"), "; ".join(n for n in dict.fromkeys(names) if n))
    i = text.find('class="ats-description')
    return strip_html(text[i:i + 40000].split("</section>", 1)[0].split(">", 1)[-1]) if i >= 0 else ""


# ---------------------------------------------------------------- Talentera career sites

TALENTERA_BOX_RE = re.compile(r"<article\b[^>]*latest_jobs_box[^>]*>(.*?)</article>", re.S)
TALENTERA_DATE_RE = re.compile(r"\b\d{1,2}-[A-Z][a-z]{2}-20\d\d\b")
TALENTERA_YEARS_RE = re.compile(r"Years of Experience\s*Min:\s*(\d+)(?:\s*Max:\s*(\d+))?", re.I)


def talentera(http, emp):
    """Talentera career sites. Their job search is drawn by a script that needs a visit token, and
    robots.txt disallows its addresses with a query; the home page, however, shows the newest vacancies
    (ten at Pulse) with city and date, which is enough for a site read every day: a role that ten newer ones pushed off
    the page has not closed ("partial" in the answer's meta, see run.source_read)."""
    base, country = emp["base"].rstrip("/"), clean(emp.get("country")).lower() or "egypt"
    text = _page(http.get(base + "/", headers={"Accept": "text/html"}), "talentera %s" % emp["name"])
    boxes = TALENTERA_BOX_RE.findall(text)
    if not boxes:
        raise SourceError("talentera %s: no vacancies on the home page" % emp["name"])
    if not any(re.search(r'<a href="/en/[a-z-]+/jobs/', box) for box in boxes):
        raise SourceError("talentera %s: no job link in the vacancy boxes" % emp["name"])
    jobs = []
    for box in boxes:
        link = re.search(r'<a href="(/en/([a-z-]+)/jobs/[^"]+-\d+/)"[^>]*>(.*?)</a>', box, re.S)
        if not link or link.group(2) != country:
            continue
        where = re.search(r"i-location.*?<h4[^>]*>(.*?)</h4>", box, re.S)
        date = TALENTERA_DATE_RE.search(strip_html(box))
        url = urljoin(base, html.unescape(link.group(1)))
        jobs.append({
            "source": "talentera:%s" % emp["name"],
            "source_type": "employer",
            "employer": emp["name"],
            "sector": emp.get("sector", ""),
            "title": strip_html(link.group(3)),
            "location": ", ".join(x for x in (strip_html(where.group(1)) if where else "", country.title()) if x),
            "posted": parse_date(date.group(0)) if date else None,
            "url": url,
            "desc": "",
            "_detail": ("talentera", url),
        })
    return jobs, {"shown": len(boxes), "partial": True}


def talentera_detail(http, url):
    """The description of a Talentera job page. "Years of Experience Min: 3 Max: 7" is written out as
    "3-7 years of experience", the way the years rule reads it."""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ",
                  _page(http.get(url, headers={"Accept": "text/html"}), "talentera detail"), flags=re.S)
    i = text.find('class="job-desc')
    if i < 0:
        return ""
    body = strip_html("<div " + text[i:i + 60000])
    m = TALENTERA_YEARS_RE.search(body)
    if m:
        years = "%s-%s" % (m.group(1), m.group(2)) if m.group(2) else "%s+" % m.group(1)
        body = "%s years of experience. %s" % (years, body)
    return body


# ---------------------------------------------------------------- DXC Luxoft

LUXOFT_MAX_PAGES = 6
LUXOFT_JOB_RE = re.compile(r'<a href="(/jobs/[^"]+)" class="jobs__list__job">(.*?)</a>', re.S)
LUXOFT_LD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


def luxoft(http, emp):
    """career.luxoft.com filtered to one country: plain HTML, 15 jobs a page. The list has no dates (the
    job page shows one)."""
    base, country = emp["base"].rstrip("/"), emp.get("country") or HERE.place_name
    jobs, seen = [], set()
    for page in range(1, LUXOFT_MAX_PAGES + 1):
        text = _page(http.get("%s/jobs?keyword=&country%%5B%%5D=%s%s" % (
            base, quote(country), "&page=%d" % page if page > 1 else ""), headers={"Accept": "text/html"}), "luxoft")
        if "jobs__list" not in text:
            raise SourceError("luxoft: no job list in the page")
        new = 0
        for href, block in LUXOFT_JOB_RE.findall(text):
            title = re.search(r"<h2[^>]*>(.*?)</h2>", block, re.S)
            url = urljoin(base, html.unescape(href))
            if url in seen or not title:
                continue
            seen.add(url)
            new += 1
            field = re.search(r"</h2>\s*<p[^>]*>(.*?)</p>", block, re.S)
            tags = re.search(r"details__tags__location[^>]*>(.*?)</div>", block, re.S)
            places = [strip_html(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", tags.group(1) if tags else "", re.S)]
            jobs.append({
                "source": "luxoft",
                "source_type": "employer",
                "employer": emp["name"],
                "sector": emp.get("sector", ""),
                "title": strip_html(title.group(1)),
                "location": ", ".join(dict.fromkeys(p for p in places if p)) or country,
                "posted": None,
                "url": url,
                "desc": strip_html(field.group(1)) if field else "",
                "_detail": ("luxoft", url),
            })
        if page == 1 and not new and 'class="jobs__list__job' in text:
            raise SourceError("luxoft: job cards found, none could be read")
        if new < 15:
            break
    return jobs, {"pages": page}


def luxoft_detail(http, url):
    """The description from the JobPosting data of a Luxoft job page, with its line on experience, and the posting date."""
    for block in LUXOFT_LD_RE.findall(_page(http.get(url, headers={"Accept": "text/html"}), "luxoft detail")):
        try:
            d = json.loads(block)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("@type") == "JobPosting":
            return _page_text(strip_html("%s %s" % (clean(d.get("description")), clean(d.get("experienceRequirements")))), d.get("datePosted"))
    return ""


# ---------------------------------------------------------------- job pages with schema.org data (Attrax, Rabbit)

LD_RE = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)


def _utf8(resp, what):
    """The page's text, for the sites that send UTF-8 without saying so (requests would read it as Latin-1)."""
    resp.encoding = "utf-8"
    return _page(resp, what)


def posting_detail(http, url):
    """The description and posting date from the JobPosting data in a job page, for the sites whose list has neither."""
    for block in LD_RE.findall(_utf8(http.get(url), "job page")):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        for d in data if isinstance(data, list) else data.get("@graph") or [data]:
            if isinstance(d, dict) and d.get("@type") == "JobPosting" and d.get("description"):
                return _page_text(strip_html(d["description"]), clean(d.get("datePosted"))[:10])
    return _page_text("")


def _posting(kind, emp, title, location, url, posted=None, desc="", detail=None):
    job = {"source": "%s:%s" % (kind, emp["name"]), "source_type": "employer", "employer": emp["name"],
           "sector": emp.get("sector", ""), "title": clean(title), "location": location, "posted": posted, "url": url, "desc": desc}
    if detail:
        job["_detail"] = (detail, url)
    return job


# ---------------------------------------------------------------- Attrax, one country

def attrax_country(http, emp):
    """An Attrax site whose list can be limited to a country: query is the site's own filter for it ("options=845" is
    Egypt at Delivery Hero, whose talabat and InstaShop jobs these are). The first page without a new job is the last.
    The brand of a job is its employer; its date is on the job page."""
    root = "{0.scheme}://{0.netloc}".format(urlparse(emp["base"]))
    jobs, seen = [], set()
    for page in range(1, ATTRAX_MAX_PAGES + 1):
        text = _utf8(http.get("%s?%s&page=%d" % (emp["base"], emp["query"], page)), "attrax %s" % emp["name"])
        new = 0
        for jid, tile in ATTRAX_TILE_RE.findall(text):
            title = ATTRAX_TITLE_RE.search(tile)
            if jid in seen or not title:
                continue
            seen.add(jid)
            new += 1
            items = {}
            for label, value in ATTRAX_ITEM_RE.findall(tile):
                items.setdefault(strip_html(label).lower(), strip_html(value))
            job = _posting("attrax", emp, strip_html(title.group(2)), items.get("location", ""),
                           urljoin(root, html.unescape(title.group(1))), desc=items.get("description", ""), detail="posting")
            jobs.append(dict(job, employer=items.get("brand") or emp["name"]))
        if not new:
            break
    if not jobs and ("attrax-vacancy" not in text or "attrax-vacancy-tile" in text):
        raise SourceError("attrax %s: no result list in the page, or none that could be read" % emp["name"])
    return jobs, {"pages": page}


# ---------------------------------------------------------------- Attrax, by the site's list of vacancies

ATS_JOB_RE = re.compile(r"<loc>\s*([^<]*?/job/([^</]+?)-jid-(\d+))\s*</loc>")
ATS_SHORT_RE = re.compile(r"\b(it|hr|f b|ii|iii|vip|vvip)\b", re.I)  # not "It", "Hr"


def _ats_words(text):
    """"it coordinator" -> "IT Coordinator"."""
    return ATS_SHORT_RE.sub(lambda m: m.group(0).upper(), " ".join(w[0].upper() + w[1:] for w in text.split()))


def attrax_sitemap(http, emp):
    """A worldwide Attrax site (Accor: 6,180 jobs, 12 a page) cannot be paged through, and its robots.txt disallows the
    country filter; the same file names a vacancy sitemap instead: one request, one address a job,
    "/job/{title}-in-{hotel}-{town}-{country}-jid-{number}". So titles have no accents or punctuation, and the
    description and date come from the job page."""
    links = ATS_JOB_RE.findall(_page(http.get(emp["sitemap"], timeout=60), "attrax %s" % emp["name"]))
    if not links:
        raise SourceError("attrax %s: no vacancy in the sitemap" % emp["name"])
    jobs, seen = [], set()
    for url, slug, number in links:
        title, cut, place = re.sub(r"-+", " ", unquote(html.unescape(slug))).strip().partition(" in ")
        if not cut or number in seen or not in_country(place):
            continue
        seen.add(number)
        where = _ats_words(place)
        jobs.append(_posting("attrax", emp, _ats_words(re.sub(r"^en ", "", title)),
                             where if HERE.place_name.lower() in where.lower() else "%s, %s" % (where, HERE.place_name),
                             html.unescape(url), detail="posting"))
    return jobs, {"total": len(links)}


# ---------------------------------------------------------------- SuccessFactors, by the site's sitemap

SFM_LOC_RE = re.compile(r"<loc>\s*([^<]*?/job/([^</]+)/(\d+)/?)\s*</loc>")
SFM_ITEM_RE = re.compile(r"<item>(.*?)</item>", re.S)
SFM_US_RE = re.compile(r"\b[A-Z]{2} \d{5}$")  # ".../Alexandria-Account-Manager-VA-22312/": Alexandria, Virginia
SFM_TOWN_WORDS = 5                              # "10th of Ramadan City", "Dubai, United Arab Emirates"
SFM_TOKEN_RE = re.compile(r'joblayouttoken-label"[^>]*>(.*?)</span>\s*<span[^>]*>(.*?)</span>', re.S)
SFM_SLASH_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})$")


def _sfm_field(item, name):
    m = re.search(r"<%s>(.*?)</%s>" % (name, name), item, re.S)
    return html.unescape(re.sub(r"^<!\[CDATA\[|\]\]>$", "", m.group(1).strip())) if m else ""


def _sfm_place(slug):
    """(place, title) from "Nasr City Site Engineer", or None when the address names no town of the country: the town
    is the shortest run of leading words that is a place there. An address may also end with the country's name."""
    words, country = slug.split(), HERE.place_name
    if SFM_US_RE.search(slug):
        return None
    for n in range(1, min(SFM_TOWN_WORDS, len(words) - 1) + 1):
        town = " ".join(words[:n]).strip(" ,")
        if in_country(town):
            rest = words[n:]
            if rest[0].lower() == "city":
                town, rest = town + " City", rest[1:]
            title = " ".join(rest)
            if title.lower().startswith(country.lower() + " "):  # "Dubai, United Arab Emirates Security Manager"
                title = title[len(country) + 1:]
            return "%s, %s" % (town, country), title
    return (country, slug) if slug.lower().endswith(" " + country.lower()) else None


def sf_sitemap(http, emp):
    """The newer SuccessFactors sites answer the HTML search with an empty page whose script asks /services/, which
    robots.txt disallows. Each still publishes /sitemap.xml: either a job feed (title, place and description of every
    job), or one address a job, /job/{Town}-{Job-title}/{number}/, which gives the town and the title; the job page
    then has the date and the description. An address without a town says nothing about the country: left out."""
    base = "{0.scheme}://{0.netloc}".format(urlparse(emp["base"]))
    text = _utf8(http.get(base + "/sitemap.xml", timeout=60), "successfactors %s" % emp["name"])
    items, links = SFM_ITEM_RE.findall(text), SFM_LOC_RE.findall(text)
    if not items and not links:
        raise SourceError("successfactors %s: no job in its sitemap" % emp["name"])
    jobs, seen = [], set()
    for item in items:
        place, url, title = (clean(_sfm_field(item, k)) for k in ("g:location", "link", "title"))
        if url and url not in seen and in_country(place):
            seen.add(url)
            if title.endswith("(%s)" % place):
                title = title[:-len(place) - 2].strip()
            jobs.append(_posting("successfactors", emp, title, place, url, desc=strip_html(_sfm_field(item, "description"))))
    for url, slug, number in links:
        found = _sfm_place(clean(re.sub(r"[-_\s]+", " ", unquote(html.unescape(slug)))))
        if found and number not in seen:
            seen.add(number)
            jobs.append(_posting("successfactors", emp, found[1], found[0], html.unescape(url), detail="sf_sitemap"))
    return jobs, {"total": len(items) or len(links), "feed": bool(items)}


def _sfm_date(value):
    """A job page writes the date as its site does. 12/19/26 can only be month first, 24/12/2026 only day first; of
    05/12/2026 the order is unknown, so it is left out."""
    value = clean(value)
    m = SFM_SLASH_RE.match(value)
    if not m:
        return parse_date(value.replace("-", " ") if re.search(r"[A-Za-z]{4,}", value) else value)
    a, b, y = (int(x) for x in m.groups())
    if (a > 12) == (b > 12) and a != b:
        return None
    try:
        return datetime(y + 2000 if y < 100 else y, *((b, a) if a > 12 else (a, b))).date()
    except ValueError:
        return None


def sf_sitemap_detail(http, url):
    """The description of a newer SuccessFactors job page, with the date and place it states in labelled fields."""
    text = _utf8(http.get(url), "successfactors detail")
    i = text.find("jobDisplayShell")
    if i < 0:
        return _page_text("")
    block = re.sub(r"<(style|script)\b[^>]*>.*?</\1>", " ", text[i:], flags=re.S)
    block = re.split(r'id="(?:footer|similar-jobs|job-?alert)[^"]*"|class="[^"]*\b(?:footer|similarJobs)\b', block, maxsplit=1)[0]
    facts = {strip_html(k).strip(" :").lower(): strip_html(v) for k, v in SFM_TOKEN_RE.findall(block)}
    posted = next((v for k, v in facts.items() if re.search(r"start date|post(?:ed|ing) date|date posted", k) and "end" not in k.split()), "")
    places = [v for k, v in facts.items() if re.match(r"(job )?(location|country)\b", k) and v]
    return _page_text(strip_html(re.sub(r"<[^>]*$", "", block.split(">", 1)[-1])), _sfm_date(posted), ", ".join(dict.fromkeys(places)))


# ---------------------------------------------------------------- Avature pipelines (Deloitte Middle East)

AVP_LINK_RE = re.compile(r'<a\b[^>]*href="([^"]+/(?:Job|Pipeline)Detail/[^"]+)"[^>]*>(.*?)</a>', re.S)
AVP_PLACE_RE = re.compile(r'<span class="list-item-(?:location|country|jobCountry)">\s*(.*?)\s*</span>', re.S)
AVP_DATE_RE = re.compile(r"\b\d{1,2}-[A-Z][a-z]{2}-20\d\d\b")


def avature_pipelines(http, emp):
    """An Avature portal that calls its openings pipelines: the list of its own search for the country's name, 6 a page.
    It states no number of results, so the first page without a new one is the last. Its job pages read like those of
    the folder portals (avature_folders_detail)."""
    country, what = emp.get("country") or HERE.place_name, "avature %s" % emp["name"]
    base, jobs, seen, text = "%s/SearchJobs/%s/" % (emp["base"].rstrip("/"), quote(country)), [], set(), ""
    for _ in range(AVF_MAX_PAGES):
        text = _page(http.get("%s?pipelineRecordsPerPage=6&pipelineOffset=%d" % (base, len(seen))), what)
        if 'name="search"' not in text:
            raise SourceError("%s: not a search page" % what)
        before = len(seen)
        for row in AVF_ARTICLE_RE.findall(text):
            link = AVP_LINK_RE.search(row)
            url = html.unescape(link.group(1)) if link else ""
            if not url or url in seen:
                continue
            seen.add(url)
            place, date = AVP_PLACE_RE.search(row), AVP_DATE_RE.search(strip_html(row))
            where = strip_html(place.group(1)) if place else ""
            if not where or "multiple" in where.lower():
                where = "Multiple locations; %s" % country
            jobs.append(_posting("avature", emp, strip_html(link.group(2)), where, url,
                                 parse_date(date.group(0)) if date else None, detail="avature_folders"))
        if len(seen) == before:
            break
    else:
        return jobs, {"total": len(jobs), "capped": True}
    if not jobs and re.search(r"/(?:Job|Pipeline)Detail/|article--result", text):
        raise SourceError("%s: its rows could not be read" % what)
    return jobs, {"total": len(jobs)}


# ---------------------------------------------------------------- SAP

SAP_JOBS_RE = re.compile(r'\\"jobs\\":(\[.*?\]),\\"brands\\"', re.S)
SAP_COUNT_RE = re.compile(r'\\"totalPages\\":(\d+),\\"totalJobs\\":(\d+)')


def sap(http, emp):
    """jobs.sap.com/en/jobs/?country=Egypt: the result list is JSON inside the page. robots.txt disallows keywords and
    places in the address, not the country. The list has no descriptions, and job pages are not opened."""
    jobs, page, pages, total = [], 1, 1, 0
    while page <= min(pages, 10):
        text = _page(http.get("%s/en/jobs/?country=%s%s" % (emp["base"].rstrip("/"), quote(emp.get("country") or HERE.place_name),
                                                           "&page=%d" % page if page > 1 else "")), "sap")
        found, count = SAP_JOBS_RE.search(text), SAP_COUNT_RE.search(text)
        try:
            rows = json.loads(json.loads('"%s"' % found.group(1)))
            pages, total = int(count.group(1)), int(count.group(2))
        except (AttributeError, ValueError):
            raise SourceError("sap: no job list in the page")
        jobs += [_posting("sap", emp, j.get("title"), clean(j.get("locations")), urljoin(emp["base"], clean(j.get("url"))),
                          parse_date(clean(j.get("displayDate"))[:10])) for j in rows]
        page += 1
    if total and not jobs:
        raise SourceError("sap: says %d jobs but lists none" % total)
    return jobs, {"total": total}


# ---------------------------------------------------------------- Danone

DANONE_CARD_RE = re.compile(r'<article class="cmp-contentfragment [^>]*danone-job-model"(.*?)</article>', re.S)
DANONE_FILTER = "841462520_group.propertyvalues"  # the name the site's own country filter has in its address
DANONE_PAGE, DANONE_MAX = 12, 240


def danone(http, emp):
    """careers.danone.com with its own country filter, 12 jobs a page: each card carries the title, city, country, date
    and text of a job."""
    country, jobs = emp.get("country") or HERE.place_name, []
    for offset in range(0, DANONE_MAX, DANONE_PAGE):
        text = _utf8(http.get("%s?%s.property=jcr%%3Acontent%%2Fdata%%2Fmaster%%2Fcountry&%s.operation=equals&%s.0_values=%s&p.offset=%d&p.limit=%d"
                              % (emp["base"], DANONE_FILTER, DANONE_FILTER, DANONE_FILTER, quote(country), offset, DANONE_PAGE)), "danone")
        if DANONE_FILTER not in text:
            raise SourceError("danone: the country filter is gone")
        cards = DANONE_CARD_RE.findall(text)
        if not cards and not jobs and "danone-job-model" in text:
            raise SourceError("danone: its cards could not be read")
        for card in cards:
            d = {k: html.unescape(v) for k, v in re.findall(r'\b(title|city|country|posted|description)="([^"]*)"', card)}
            link = re.search(r'href="([^"]*/jobs/[^"]+)"', card)
            if not link or not d.get("title") or d.get("country") != country:
                raise SourceError("danone: a card could not be read, or the country filter was not applied")
            jobs.append(_posting("danone", emp, d["title"], _place(d.get("city"), country), urljoin(emp["base"], html.unescape(link.group(1))),
                                 parse_date(int(d["posted"])) if clean(d.get("posted")).isdigit() else None, strip_html(d.get("description"))))
        if len(cards) < DANONE_PAGE:
            break
    return jobs, {"total": len(jobs)}


# ---------------------------------------------------------------- Rabbit

RABBIT_CARD_RE = re.compile(r'<div class="cats-card"([^>]*)>\s*<a class="cats-card-inner" href="([^"]+)"', re.S)


def rabbit(http, emp):
    """rabbitmart.com/careers/: a card for each opening, whose data- attributes carry the whole posting; the date is on
    the job page. Its shops are all in Egypt, which a place leaves out ("Interested in Rabbit?" is no opening)."""
    text = _page(http.get(emp["base"]), "rabbit")
    jobs, cards = [], RABBIT_CARD_RE.findall(text)
    if not cards:  # the standing "Interested in Rabbit?" is always there
        raise SourceError("rabbit: no card in the page")
    for attrs, url in cards:
        f = {k: clean(html.unescape(v)) for k, v in re.findall(r'\bdata-([a-z-]+)="([^"]*)"', attrs)}
        if f.get("title") and not f["title"].lower().startswith("interested in"):
            place, country = f.get("location") or "", emp.get("country") or HERE.place_name
            jobs.append(_posting("rabbit", emp, f["title"], place if country.lower() in place.lower() else _place(place, country), html.unescape(url),
                                 desc=strip_html(" ".join(f.get(k, "") for k in ("description", "responsibilities", "requirements"))), detail="posting"))
    return jobs, {"total": len(jobs)}


BOARDS = {"zohorecruit": zohorecruit, "jazzhr": jazzhr, "manatal": manatal, "breezy": breezy, "recruitee": recruitee,
          "bamboohr": bamboohr}
READERS = {"taleo": taleo, "recruitera": recruitera, "eightfold": eightfold, "avature_folders": avature_folders, "phenom_country": phenom_country,
          "concentrix": concentrix, "shazamme": shazamme, "talentbrew": talentbrew, "talentera": talentera, "luxoft": luxoft,
           "attrax_country": attrax_country, "attrax_sitemap": attrax_sitemap, "sf_sitemap": sf_sitemap, "avature_pipelines": avature_pipelines,
           "sap": sap, "danone": danone, "rabbit": rabbit}
DETAILS = {"zohorecruit": zohorecruit_detail, "manatal": manatal_detail, "bamboohr": bamboohr_detail, "taleo": taleo_detail, "recruitera": recruitera_detail,
          "eightfold": eightfold_detail, "avature_folders": avature_folders_detail, "talentbrew": talentbrew_detail, "talentera": talentera_detail, "luxoft": luxoft_detail,
           "posting": posting_detail, "sf_sitemap": sf_sitemap_detail}
