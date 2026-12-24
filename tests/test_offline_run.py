"""End-to-end run against canned API responses (no network). Run: python -m tests.test_offline_run"""
import json
import logging
import os
from datetime import date, timedelta
import random
import shutil
import sys
import tempfile
import types

import run
from engine import http as http_mod
from engine import sources
from engine import util
from tools import workday_from_pc

TODAY = date(2026, 11, 10)  # the day the fixtures were written: frozen, so their dates never age out

FAILING = set()  # board tokens that answer 404, to exercise carry-over
SCRAPES = {"linkedin": 0, "bayt": 0}  # JobSpy calls per site, to check that a blocked site is left alone
LINKEDIN = {"open": False}  # False: LinkedIn refuses every search. True: it answers, without descriptions
LI_ROWS = [(9001, "Gulf Bank", "Graduate Data Analyst Programme"), (9002, "Acme AI", "Junior Data Scientist"),
           (9003, "ADIB - Abu Dhabi Islamic Bank", "MIS Analyst"),  # Oracle's job 105, nationals only
           (9004, "Ziina", "Junior Python Developer"),  # on Ashby, with a description
           (9005, "OldCo", "Data Engineer Trainee"),  # seen on an earlier day
           (9006, "Acme Robotics", "Junior AI Engineer"), (9007, "Beta Labs", "Junior BI Developer"),
           (9008, "Emirates", "Business Insights Analyst - Emiratization Graduate Programme"),  # the title decides
           (9009, "dnata", "Data Analyst, dnata Cargo"),  # on the group's own site under another brand name
           # three roles whose pages carry LinkedIn's own seniority label and no number of years
           (9010, "Gamma Co", "Reporting Analyst"), (9011, "Delta Co", "Business Analyst"),
           (9012, "Epsilon Co", "Data Analyst (Dubai Office)"),
           (9013, "Zeta Co", "AI Agent Engineer Graduate")]  # a graduate role LinkedIn files under "Internship"
LI_PAGES = {"9001": (200, "/jobs/view/9001", "Join our graduate programme. This programme is open to UAE Nationals only."),
            "9002": (200, "/jobs/view/9002", "About the job. 0-1 years of experience with Python. Fresh graduates welcome."),
            "9006": (429, "/jobs/view/9006", "")}
LI_PAGES.update({"9010": (200, "/jobs/view/9010", "Build dashboards for the sales team."),
                 "9011": (200, "/jobs/view/9011", "Own the requirements for banking projects."),
                 "9012": (200, "/jobs/view/9012", "Support the analytics team for six months.")})
LI_LEVELS = {"9002": "Entry level", "9010": "Entry level", "9011": "Mid-Senior level", "9012": "Internship",
             "9013": "Internship"}
LI_ASKED = []  # LinkedIn job pages requested, in order
WIDE_ROWS = []  # (title, employer, description[, posted days ago]): more Bayt results, for the wider net


class FakeLinkedIn:
    """Stands in for JobSpy's LinkedIn scraper: like its _fetch_details, it reads the page through
    self.session.get and returns {} when the page is refused or redirected."""

    def __init__(self):
        self.session = types.SimpleNamespace(get=self.answer)

    @staticmethod
    def answer(url, **kw):
        jid = url.rsplit("/", 1)[1]
        LI_ASKED.append(jid)
        status, path, text = LI_PAGES.get(jid, (200, "/jobs/view/" + jid, "A good role."))
        return types.SimpleNamespace(status_code=status, url="https://www.linkedin.com" + path, text=text)

    def _fetch_details(self, jid):
        resp = self.session.get("https://www.linkedin.com/jobs/view/%s" % jid)
        if resp.status_code != 200 or "/jobs/view/" not in resp.url:
            return {}
        level = LI_LEVELS.get(jid)
        return {"description": resp.text, "job_level": level.lower() if level else None}  # as JobSpy does


class FakeFrame:
    def __init__(self, rows):
        self.rows = rows

    def to_dict(self, orient):
        return self.rows


def fake_scrape_jobs(site_name, search_term, **kw):
    """Stands in for jobspy.scrape_jobs: LinkedIn is 'blocked'. Bayt returns a UAE job, plus
    Ziina's Ashby job again under another employer spelling and word order."""
    site = site_name[0]
    SCRAPES[site] += 1
    if site == "linkedin":
        if not LINKEDIN["open"]:
            logging.getLogger("jobspy.linkedin").error("response status code 429 (blocked: use a proxy)")
            return FakeFrame([])
        return FakeFrame([{"job_url": "https://www.linkedin.com/jobs/view/%d" % n, "company": company, "title": title,
                           "location": "Dubai, United Arab Emirates", "date_posted": run.today_dubai(),
                           "description": None} for n, company, title in LI_ROWS] if search_term == "data analyst" else [])
    assert kw.get("location") == "UAE", kw  # Bayt must be asked for the UAE, not every country
    return FakeFrame([{"job_url": "https://www.bayt.com/en/uae/jobs/data-analyst-1/", "company": "Acme Recruitment",
                       "title": "Junior Data Analyst", "location": "Dubai, UAE", "date_posted": run.today_dubai(),
                       "description": "1-2 years of experience with SQL",
                       "job_url_direct": "https://acme.wd3.myworkdayjobs.com/AcmeCareers/job/Dubai/Junior_R1?src=x"},
                      {"job_url": "https://www.bayt.com/en/uae/jobs/python-developer-2/", "company": "Ziina Technologies",
                       "title": "Python Developer - Junior", "location": "Abu Dhabi, UAE",
                       "date_posted": run.today_dubai(), "description": ""}] + [
                      {"job_url": "https://www.bayt.com/en/uae/jobs/wide-%d/" % n, "company": row[1], "title": row[0],
                       "location": "Dubai, UAE", "description": row[2],
                       "date_posted": run.today_dubai() - timedelta(days=row[3] if len(row) > 3 else 0)}
                      for n, row in enumerate(WIDE_ROWS)])


class FakeResp:
    def __init__(self, payload, status=200, text=None):
        self.status_code = status
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload)
        self.headers = {}

    def json(self):
        return self._payload


PHENOM_JOBS = [
    {"jobId": "77", "title": "Junior BI Analyst", "location": "Abu Dhabi, United Arab Emirates",
     "postedDate": "2026-10-30T06:44:10.000+0000", "descriptionTeaser": "Build Power BI reports"},
    {"jobId": "78", "title": "Reporting Analyst", "location": "Dubai, United Arab Emirates",
     "postedDate": "2026-10-30T06:44:10.000+0000", "descriptionTeaser": "Reporting"}]
PHENOM_DETAIL = {"77": "<p>0-1 years of experience with SQL</p>",
                 "78": "<p>Reporting Analyst (For UAEN applicants) Embark on a journey</p>"}
SF_SEARCH = ('<span class="paginationLabel">Results <b>1 – 2</b> of <b>2</b></span><table>'
             '<tr class="data-row"><td><span class="jobTitle hidden-phone"><a href="/job/Dubai-AI-Engineer/123/" '
             'class="jobTitle-link">AI Engineer - Graduate</a></span></td><td class="colLocation">'
             '<span class="jobLocation"> Dubai, AE </span></td><td><span class="jobDate">Oct 28, 2026 </span></td></tr>'
             '<tr class="data-row"><td><a class="jobTitle-link" href="/job/London-Analyst/124/">Data Analyst, London</a>'
             '</td><td><span class="jobLocation"> London, GB </span></td></tr></table>')
SF_DETAIL = ('<span class="jobdescription"><p>Fresh graduates welcome.</p><style>p {margin: 0}</style></span>'
             '</div><div class="clear"></div><footer>Our partners bring 10 years of experience</footer>')
TT_RSS = ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:tt="https://teamtailor.com/locations">'
          '<channel><title>TT</title><item><title>Junior Analytics Engineer</title>'
          '<description>&lt;p&gt;Fresh graduates&lt;/p&gt;</description>'
          '<pubDate>Mon, 02 Nov 2026 12:05:49 +0400</pubDate>'
          '<link>https://careers.example-tt.com/jobs/1-junior-analytics-engineer</link>'
          '<tt:locations><tt:location><tt:city>Dubai</tt:city><tt:country>United Arab Emirates</tt:country>'
          '</tt:location></tt:locations></item></channel></rss>')


AV_LIST = ('<p>2 results</p><div class="results">' + "".join(
    '<article class="article article--result %d" id="article--%d"><h3><a class="link" '
    'href="https://example-avature.net/en_US/portal/JobDetail/%s/%d" data-au="x"> %s </a></h3>'
    '<span class="paragraph paragraph--inline"> · </span><span class="paragraph paragraph--inline"> Holding Co '
    '</span><span class="paragraph paragraph--inline"> Technology </span><span class="paragraph paragraph--inline">'
    ' 09-Oct-2026 </span></article>' % (n, n, slug, n, title)
    for n, slug, title in ((11, "Graduate-Data-Analyst", "Graduate Data Analyst"),
                           (12, "Junior-BI-Developer", "Junior BI Developer"))) + "</div>")
AV_DETAIL = ('<div class="article__content__view"><div class="article__content__view__field ">'
             '<div class="article__content__view__field__label" > Location </div>'
             '<div class="article__content__view__field__value"> %s </div></div>'
             '<div class="article__content__view__field__value"><p>Fresh graduates welcome.</p></div></div>')
ATTRAX_PAGE = "".join(
    '<div class="attrax-vacancy-tile sector-x" data-jobid="%s"><a class="attrax-vacancy-tile__title '
    'attrax-button" href="/job/%s-jid-%s">%s</a><div class="attrax-vacancy-tile__location-freetext">'
    '<p class="attrax-vacancy-tile__item-label"> Location </p><p class="attrax-vacancy-tile__item-value"> %s </p>'
    '</div><div><p class="attrax-vacancy-tile__item-label"> Description </p>'
    '<p class="attrax-vacancy-tile__item-value"> Entry level role </p></div></div>' % (jid, slug, jid, title, loc)
    for jid, slug, title, loc in (("501", "junior-analyst", "Junior Analyst, Logistics Performance", "Dubai, UAE"),
                                  ("502", "category-manager", "Category Manager", "Muscat, Oman")))
DERIV_JOBS = [
    {"id": "d1", "title": "Junior Python Engineer", "status": "open", "location": "Dubai, United Arab Emirates",
     "locations": [{"location": "Dubai, United Arab Emirates"}], "description": "## About\n0-2 years of experience",
     "requirements": None, "created_at": None},
    {"id": "d2", "title": "Applied AI Engineer", "status": "open", "location": "Cyberjaya, Malaysia",
     "locations": [{"location": "Cyberjaya, Malaysia"}], "description": "", "requirements": None}]


def fake_request(self, method, url, retries=2, **kw):
    self.calls += 1
    if "example-avature.net" in url:
        if "/SearchJobs/" in url:
            return FakeResp(None, text=AV_LIST if "jobOffset=0" in url else "<p>2 results</p>")
        return FakeResp(None, text=AV_DETAIL % ("United Kingdom" if url.endswith("/12") else "United Arab Emirates"))
    if "example-attrax.com" in url:
        return FakeResp(None, text=ATTRAX_PAGE)  # every page repeats the same tiles: paging must stop
    if "join.deriv.careers/api/job-openings" in url:
        return FakeResp(DERIV_JOBS)
    if "example-phenom.com" in url:
        if "/search-results" in url:
            ddo = {"eagerLoadRefineSearch": {"status": 200, "totalHits": 2, "data": {"jobs": PHENOM_JOBS}}}
        else:
            ddo = {"jobDetail": {"data": {"job": {"description": PHENOM_DETAIL[url.rsplit("/", 1)[1]]}}}}
        return FakeResp(None, text="<script>phApp.ddo = %s; phApp.sessionParams = {};</script>" % json.dumps(ddo))
    if "example-sf.com" in url:
        return FakeResp(None, text=SF_SEARCH if "/search/" in url else SF_DETAIL)
    if "emiratesgroupcareers.com/api/v1/jobs" in url:
        return FakeResp({"status": "success", "data": [
            {"reqid": "e1", "title": "Data Analyst, dnata Cargo", "brand": "dnata Cargo", "city": "Dubai",
             "state": "Dubai", "country": "United Arab Emirates", "postingdate": 1794355200000,
             "jobdescription": "<h5>Job Purpose</h5><p>0-2 years of experience with SQL</p>"},
            {"reqid": "e2", "title": "Data Analyst, dnata Singapore", "brand": "dnata", "city": "Singapore", "state": "",
             "country": "Singapore", "postingdate": 1794355200000, "jobdescription": ""},
            {"reqid": "e3", "title": "IT Graduate Programme - Emiratisation", "brand": "Emirates Group", "city": "Dubai",
             "state": "Dubai", "country": "United Arab Emirates", "postingdate": None, "jobdescription": ""},
            {"reqid": "e4", "title": "Data Analytics Internship Programme", "brand": "Emirates Group", "city": "Dubai",
             "state": "Dubai", "country": "United Arab Emirates", "postingdate": None, "jobdescription": ""}]})
    if "example-jibe2.com/api/jobs" in url:
        assert "country=United%20Arab%20Emirates" in url, url  # a worldwide site is asked for one country
        return FakeResp({"totalCount": 1, "jobs": [{"data": {
            "slug": "77", "title": "Junior Automation Engineer", "posted_date": "November 08, 2026",
            "full_location": "Dubai Silicon Oasis, United Arab Emirates", "description": "<p>Fresh graduates</p>"}}]})
    if "example-jibe.com/api/jobs" in url:
        return FakeResp({"totalCount": 1, "jobs": [{"data": {
            "slug": "9", "title": "IT Support Specialist", "full_location": "", "tags2": ["Abu Dhabi"],
            "tags3": ["United Arab Emirates"], "posted_date": "2026-11-01T12:20:00+0000",
            "description": "<p>Support users</p>", "qualifications": "<p>1 year of experience</p>"}}]})
    if "pinpointhq.com/jobs.json" in url:
        if "//tabbyx." not in url:
            return FakeResp({}, 404)
        return FakeResp({"data": [
            {"title": "Data Scientist II", "location": {"name": "UAE"}, "url": "https://tabbyx.pinpointhq.com/en/jobs/1",
             "description": "<p>2 years of experience</p>"},
            {"title": "Data Analyst", "location": {"name": "KSA"}, "url": "https://tabbyx.pinpointhq.com/en/jobs/2"}]})
    if url.endswith("/jobs.rss"):
        if "example-tt.com" not in url:
            return FakeResp(None, 404, text="not found")
        return FakeResp(None, text=TT_RSS)
    if "recruitingCESites" in url:
        return FakeResp({"items": [{"SiteNumber": "CX_1", "SiteName": "Careers", "StatusCode": "ORA_ACTIVE"},
                                   {"SiteNumber": "CX", "SiteName": "Old", "StatusCode": "ORA_INACTIVE"}]})
    if "recruitingCEJobRequisitionDetails" in url:
        jid = url.split("Id=%22")[1].split("%22")[0]
        text = {"101": "<p>0-2 years of experience in HR analytics</p>",
                "104": "<p>Minimum 6 years of experience</p>",
                "105": "<p>This role is open to UAE Nationals only.</p>"}.get(jid, "<p>Good role</p>")
        return FakeResp({"items": [{"ExternalQualificationsStr": text}]})
    if "recruitingCEJobRequisitions" in url:
        if "offset=0" not in url:
            return FakeResp({"items": [{"TotalJobsCount": 5, "requisitionList": []}]})
        reqs = [
            {"Id": "101", "Title": "HR Data Analyst", "PostedDate": "2026-10-22",
             "PrimaryLocation": "Abu Dhabi, Abu Dhabi, United Arab Emirates", "ShortDescriptionStr": "HR data"},
            {"Id": "102", "Title": "Senior Data Engineer", "PostedDate": "2026-10-20",
             "PrimaryLocation": "Dubai, United Arab Emirates"},
            {"Id": "103", "Title": "Data Analyst", "PostedDate": "2026-10-20",
             "PrimaryLocation": "Cairo, Egypt"},
            {"Id": "104", "Title": "Data Scientist", "PostedDate": "2026-10-25",
             "PrimaryLocation": "Dubai, United Arab Emirates"},
            {"Id": "105", "Title": "MIS Analyst", "PostedDate": "2026-10-26",
             "PrimaryLocation": "Dubai, United Arab Emirates"},
        ]
        return FakeResp({"items": [{"TotalJobsCount": 5, "requisitionList": reqs}]})
    if "/wday/cxs/fallbackco/" in url and method == "POST":
        # a tenant whose UAE facet finds nothing when applied (Baker Hughes): the text search is used
        body = kw.get("json") or {}
        if body.get("appliedFacets"):
            return FakeResp({"total": 0, "jobPostings": []})
        if body.get("searchText") == "United Arab Emirates":
            return FakeResp({"total": 2, "jobPostings": [
                {"title": "Junior Data Engineer, Text Search", "externalPath": "/job/AE-DUBAI/Junior-DE_R-9",
                 "locationsText": "AE-DUBAI-TECHNO PARK", "postedOn": "Posted 3 Days Ago"},
                {"title": "Data Analyst", "externalPath": "/job/x/Data-Analyst_R-10",
                 "locationsText": "2 Locations", "postedOn": "Posted Today"}]})  # nothing says this one is UAE
        return FakeResp({"total": 600, "jobPostings": [], "facets": [
            {"facetParameter": "locationMainGroup", "values": [
                {"facetParameter": "locationHierarchy1", "descriptor": "Country", "values": [
                    {"descriptor": "Dubai", "id": "h1", "count": 2}]}]}]})
    if "/wday/cxs/" in url and method == "POST":
        body = kw.get("json") or {}
        if not body.get("appliedFacets"):
            return FakeResp({"total": 900, "jobPostings": [], "facets": [
                {"facetParameter": "locationMainGroup", "values": [
                    {"facetParameter": "locations", "values": [
                        {"descriptor": "Dubai, United Arab Emirates", "id": "loc1", "count": 2},
                        {"descriptor": "London, UK", "id": "loc2", "count": 50}]}]}]})
        assert body["appliedFacets"] == {"locations": ["loc1"]}, body
        return FakeResp({"total": 3, "jobPostings": [
            {"title": "Associate Analyst, Data & Services", "externalPath": "/job/Dubai/Associate-Analyst_R-1",
             "locationsText": "Dubai, United Arab Emirates", "postedOn": "Posted 2 Days Ago"},
            {"title": "Director, Product", "externalPath": "/job/Dubai/Director_R-2",
             "locationsText": "Dubai, United Arab Emirates", "postedOn": "Posted Today"},
            {"title": "Junior Data Engineer", "externalPath": "/job/Dubai/Junior-Data-Engineer_R-3",
             "locationsText": "2 Locations", "postedOn": "Posted Yesterday"}]})
    if "/wday/cxs/" in url:
        return FakeResp({"jobPostingInfo": {"jobDescription": "<p>1+ years of experience with SQL</p>"}})
    if "boards-api" in url:
        if "/boards/careem/" not in url or "careem" in FAILING:
            return FakeResp({"error": "not found"}, 404)
        return FakeResp({"jobs": [
            {"id": 1, "title": "Data Scientist", "location": {"name": "Dubai, United Arab Emirates"},
             "absolute_url": "https://boards.greenhouse.io/careem/jobs/1", "first_published": "2026-10-30T09:00:00Z",
             "content": "&lt;p&gt;2+ years of experience with Python&lt;/p&gt;"},
            {"id": 2, "title": "Backend Engineer", "location": {"name": "Berlin, Germany"},
             "absolute_url": "https://boards.greenhouse.io/careem/jobs/2", "content": ""}]})
    if "api.lever.co" in url:
        if "/postings/aldar" not in url:
            return FakeResp({"ok": False, "error": "Document not found"}, 404)
        return FakeResp([{"text": "Graduate Programme - Data & Technology", "hostedUrl": "https://jobs.lever.co/aldar/abc",
                          "createdAt": 1793000000000, "categories": {"location": "Abu Dhabi"},
                          "descriptionPlain": "For recent graduates. Company visa provided."}])
    if "api.ashbyhq.com" in url:
        if "/job-board/ziina" not in url:
            return FakeResp({}, 404)
        return FakeResp({"jobs": [{"title": "Junior Python Developer", "location": "Dubai", "isListed": True,
                                   "publishedAt": "2026-10-31T10:00:00Z", "jobUrl": "https://jobs.ashbyhq.com/ziina/1",
                                   "descriptionPlain": "1-2 years of experience. Candidates on own visa preferred."}]})
    if "apply.workable.com" in url:
        if "/accounts/bayutdubizzle" not in url:
            return FakeResp({}, 404)
        return FakeResp({"name": "dubizzle Group", "jobs": [
            {"title": "Data Analyst", "city": "Dubai", "country": "United Arab Emirates",
             "url": "https://apply.workable.com/bayutdubizzle/j/ABC/", "published_on": "2026-10-28",
             "description": "<p>2 years of experience</p>"},
            {"title": "Backend Developer", "city": "Dubai", "country": "United Arab Emirates",  # a 2023 ad
             "url": "https://apply.workable.com/bayutdubizzle/j/OLD/", "published_on": "2023-09-05",
             "description": "<p>1 year of experience</p>"}]})
    if "amazon.jobs" in url:
        assert "normalized_country_code" in url, url
        return FakeResp({"hits": 1, "jobs": [
            {"title": "Business Intelligence Engineer", "normalized_location": "Dubai, ARE",
             "job_path": "/en/jobs/123/bie", "posted_date": "October 29, 2026",
             "basic_qualifications": "3+ years of experience in analytics"}]})
    return FakeResp({}, 404)


def main():
    # a job system down for many employers at once is named once in the status panel
    down = {"workday:%s" % n: "SourceError: workday %s: HTTP 521, a web page instead of data, site down or in "
            "maintenance" % n.lower() for n in ("Acme", "Beta", "Gamma", "Delta", "Epsilon")}
    line = run.failing_line(dict(down, **{"oracle:NoSites": "SourceError: no sites set", "amazon": "timeout"}))
    assert line == ("amazon (timeout); oracle:NoSites (SourceError: no sites set); 5 workday sources, Acme, Beta, "
                    "Delta and 2 more (HTTP 521, a web page instead of data, site down or in maintenance)"), line
    assert run.streak_line(dict({"workday:%s" % n: 4 for n in "ABCDE"}, **{"jobspy:bayt": 4, "oracle:NoSites": 7})) \
        == "jobspy:bayt (4), oracle:NoSites (7), 5 workday sources (4)"
    tmp = tempfile.mkdtemp()
    try:
        run.DATA = os.path.join(tmp, "data")
        os.makedirs(run.DATA)
        cfg = {
            "oracle": [{"name": "ADIB", "sector": "banking", "host": "x.oraclecloud.com", "sites": ["CX_1"]},
                       {"name": "NoSites", "host": "y.oraclecloud.com", "sites": []}],
            "workday": [{"name": "Mastercard", "sector": "payments", "tenant": "mastercard", "wd": "wd1",
                         "site": "CorporateCareers"},
                        {"name": "FallbackCo", "tenant": "fallbackco", "wd": "wd5", "site": "Careers"}],
            "phenom": [{"name": "PhenomCo", "base": "https://careers.example-phenom.com/global/en"}],
            "successfactors": [{"name": "SFCo", "base": "https://careers.example-sf.com"}],
            "jibe": [{"name": "JibeCo", "base": "https://careers.example-jibe.com", "crawl_delay": 5},
                     {"name": "JibeWorld", "base": "https://careers.example-jibe2.com",
                      "country": "United Arab Emirates"}],
            "emirates_group": True,
            "avature": [{"name": "AvCo", "base": "https://example-avature.net/en_US/portal",
                         "assume_location": "United Arab Emirates"}],
            "attrax": [{"name": "AtCo", "base": "https://careers.example-attrax.com/co-jobs"}],
            "deriv": True,
            "boards": [{"ats": "greenhouse", "token": "careem", "name": "Careem"},
                       {"ats": "lever", "token": "aldar", "name": "Aldar"},
                       {"ats": "ashby", "token": "ziina", "name": "Ziina"},
                       {"ats": "workable", "token": "bayutdubizzle"},
                       {"ats": "pinpoint", "token": "tabbyx", "name": "TabbyX"},
                       {"ats": "teamtailor", "token": "careers.example-tt.com", "name": "TTCo"}],
            "amazon": True,
            "probe": ["nosuchco"],
        }
        search = {"jobspy": {"linkedin": ["data analyst", "data scientist", "data engineer"], "bayt": ["data analyst"]}}
        run.load_yaml = lambda name: cfg if name == "employers.yaml" else search
        run.today_dubai = util.today_dubai = lambda: TODAY
        http_mod.Http.request = fake_request
        sys.modules["jobspy"] = types.ModuleType("jobspy")
        sys.modules["jobspy"].scrape_jobs = fake_scrape_jobs
        sources._linkedin_scraper = FakeLinkedIn
        random.uniform = lambda a, b: 0  # no pauses between the fake JobSpy queries
        os.environ["FULL_RUN"] = "1"  # exercises the probe and JobSpy
        run.main()

        latest = json.load(open(os.path.join(run.DATA, "latest.json")))
        titles = {j["title"]: j for j in latest["jobs"]}
        print("\nkept:", sorted(titles))
        print("rejected:", latest["summary"]["rejected"])
        expect_kept = {"HR Data Analyst", "Associate Analyst, Data & Services", "Data Scientist",
                       "Graduate Programme - Data & Technology", "Junior Python Developer", "Data Analyst",
                       "Junior Data Engineer", "Junior Data Analyst",
                       "Junior BI Analyst", "AI Engineer - Graduate", "IT Support Specialist",
                       "Junior Analytics Engineer", "Graduate Data Analyst", "Junior Analyst, Logistics Performance",
                       "Junior Python Engineer", "Junior Data Engineer, Text Search", "Data Analyst, dnata Cargo",
                       "Junior Automation Engineer"}
        assert set(titles) == expect_kept, set(titles) ^ expect_kept
        # Avature: the job page gave the location; the candidate whose page says United Kingdom is out
        assert titles["Graduate Data Analyst"]["location"] == "United Arab Emirates"
        assert titles["Graduate Data Analyst"]["posted"] == "2026-10-09"
        assert latest["summary"]["rejected"].get("not-uae") == 1
        # a 2023 employer ad is dropped as stale; the live one from the same board stays
        assert latest["summary"]["rejected"].get("stale") == 1
        # a tenant whose UAE facet finds nothing is asked by text; only postings that say UAE are kept
        assert titles["Junior Data Engineer, Text Search"]["location"] == "AE-DUBAI-TECHNO PARK"
        assert titles["Junior Data Engineer, Text Search"]["city"] == "Dubai"
        health0 = json.load(open(os.path.join(run.DATA, "health.json")))["sources"]
        assert health0["workday:FallbackCo"]["fetched"] == 1 and health0["workday:FallbackCo"]["meta"]["by_text"]
        assert not health0["workday:Mastercard"]["meta"].get("by_text")
        # a 32-day-old posting is kept, ranked a point lower than the same posting would be fresh:
        # data analyst 3.0 + junior 1.2 + new 1.0 - older than 30 days 1.0 + employer 0.6
        assert titles["Graduate Data Analyst"]["age_days"] == 32
        # ... + 1.0 because its page says "Fresh graduates welcome", + 1.0 for a graduate title
        assert titles["Graduate Data Analyst"]["score"] == 6.8, titles["Graduate Data Analyst"]["score"]
        # junior signals: a posting that asks for a year at most or welcomes fresh graduates is marked
        assert "entry_level" in titles["HR Data Analyst"]["flags"]  # "0-2 years of experience"
        assert "entry_level" in titles["AI Engineer - Graduate"]["flags"]  # "Fresh graduates welcome."
        assert "entry_level" in titles["Graduate Programme - Data & Technology"]["flags"]  # "For recent graduates."
        assert "entry_level" not in titles["Data Analyst"]["flags"]  # "2 years of experience"
        # the employer's own posting, where a job site named it; none for a row found on the employer's site
        direct = "https://acme.wd3.myworkdayjobs.com/AcmeCareers/job/Dubai/Junior_R1?src=x"
        assert titles["Junior Data Analyst"]["apply_url"] == direct and titles["HR Data Analyst"]["apply_url"] == ""
        md1 = open(os.path.join(run.DATA, "latest.md"), encoding="utf-8").read()
        assert "[employer site](%s)" % direct in md1, [l for l in md1.splitlines() if "Junior Data Analyst" in l]
        assert "| asks 0 yrs |" in md1 and "| entry level |" in md1, [l[-60:] for l in md1.splitlines() if "🆕" in l]
        # agency flag: the Bayt poster is a recruitment agency
        assert "agency" in titles["Junior Data Analyst"]["flags"], titles["Junior Data Analyst"]
        assert "agency" not in titles["HR Data Analyst"]["flags"]
        assert titles["Junior Analyst, Logistics Performance"]["url"] == \
            "https://careers.example-attrax.com/job/junior-analyst-jid-501"
        assert titles["Junior Python Engineer"]["url"] == "https://join.deriv.careers/jobs/d1"
        # new collectors: links, dates and locations come through
        assert titles["Junior BI Analyst"]["url"] == "https://careers.example-phenom.com/global/en/job/77"
        assert titles["AI Engineer - Graduate"]["url"] == "https://careers.example-sf.com/job/Dubai-AI-Engineer/123/"
        assert titles["AI Engineer - Graduate"]["posted"] == "2026-10-28"
        assert titles["AI Engineer - Graduate"]["min_years"] is None  # the page footer is not description
        assert titles["IT Support Specialist"]["location"] == "Abu Dhabi, United Arab Emirates"
        assert titles["Junior Analytics Engineer"]["posted"] == "2026-11-02"
        # a role asking for 3 years is out (Amazon's), and so are a second-level title and an internship
        assert "Business Intelligence Engineer" not in titles and "Data Scientist II" not in titles
        assert latest["summary"]["rejected"].get("internship") == 1 and latest["summary"]["rejected"].get("senior") == 2
        assert "own_visa_preferred" in titles["Junior Python Developer"]["flags"]
        assert titles["HR Data Analyst"]["url"].endswith("/sites/CX_1/job/101")
        # a Workday posting listed as "2 Locations" is kept under the UAE facet it came from
        assert titles["Junior Data Engineer"]["location"] == "2 Locations; Dubai, United Arab Emirates"
        assert latest["summary"]["rejected"].get("nationals-only") == 3  # ADIB 105, Phenom 78, Emirates e3
        # Emirates Group's own feed: brand as employer, the job's page as link, places from its fields
        dnata = titles["Data Analyst, dnata Cargo"]
        assert dnata["employer"] == "dnata Cargo" and dnata["location"] == "Dubai, United Arab Emirates", dnata
        assert dnata["url"] == "https://www.emiratesgroupcareers.com/search-and-apply/e1/"
        assert dnata["posted"] == "2026-11-11" and dnata["min_years"] == 0 and dnata["source"] == "emirates_group"
        assert titles["Junior Automation Engineer"]["location"] == "Dubai Silicon Oasis, United Arab Emirates"
        # when the job sites were last searched, for the wake-up logic
        assert latest["generated"]["last_full"] == latest["generated"]["dubai"] and latest["generated"]["full_run"]
        # what each search query brought, and where the job sites' apply links lead
        by_query = json.load(open(os.path.join(run.DATA, "health.json")))["sources"]["jobspy:bayt"]["meta"]["by_query"]
        assert by_query == {"data analyst": {"results": 2, "fit": 2, "kept": 2, "new": 2}}, by_query
        links = json.load(open(os.path.join(run.DATA, "direct_links.json")))
        assert list(links) == ["acme.wd3.myworkdayjobs.com"], links
        acme = links["acme.wd3.myworkdayjobs.com"]
        assert acme["roles"] == 1 and acme["employers"] == ["Acme Recruitment"], acme
        assert acme["sample"] == "https://acme.wd3.myworkdayjobs.com/AcmeCareers/job/Dubai/Junior_R1"
        assert "from LinkedIn and Bayt;" in open(os.path.join(run.DATA, "latest.md"), encoding="utf-8").read()
        assert latest["summary"]["rejected"].get("3+ years") == 2  # "Minimum 6 years" and "3+ years"
        assert "4+ years" not in latest["summary"]["rejected"]
        assert os.path.exists(os.path.join(run.DATA, "latest.md"))
        cache = json.load(open(os.path.join(run.DATA, "detail_cache.json")))
        assert len(cache) >= 4
        health = json.load(open(os.path.join(run.DATA, "health.json")))["sources"]
        # an Oracle entry without sites fails and names the active sites instead of guessing one
        assert not health["oracle:NoSites"]["ok"] and "CX_1 (Careers)" in health["oracle:NoSites"]["error"]
        assert "CX (Old)" not in health["oracle:NoSites"]["error"]
        # a blocked JobSpy site is recorded as blocked, not as an ok run with no jobs, and after two
        # blocks in a row its third query is never sent
        assert not health["jobspy:linkedin"]["ok"] and health["jobspy:linkedin"]["blocked"] == 2
        assert health["jobspy:linkedin"]["meta"]["skipped"] == 1 and SCRAPES["linkedin"] == 2, SCRAPES
        # the same job on Ashby and Bayt (another employer spelling, other word order, other city) is one
        # row, with the employer's own link
        ziina = titles["Junior Python Developer"]
        assert ziina["seen_on"] == ["ashby:ziina", "jobspy:bayt"] and ziina["url"].startswith("https://jobs.ashbyhq.com")
        md = open(os.path.join(run.DATA, "latest.md"), encoding="utf-8").read()
        assert "## Status" in md and "ashby + bayt" in md
        status = latest["summary"]["status"]
        assert "oracle:NoSites" in status["failing"] and "jobspy:linkedin" in status["blocked"], status
        assert status["new_last_7_days"]["employer"] + status["new_last_7_days"]["jobspy"] == len(titles)
        assert health["jobspy:bayt"]["ok"] and health["jobspy:bayt"]["fetched"] == 2
        assert health["attrax:AtCo"]["meta"]["pages"] == 2, health["attrax:AtCo"]  # page 2 had nothing new
        sample = json.load(open(os.path.join(run.DATA, "rejected_sample.json")))
        assert {"senior", "nationals-only", "3+ years", "internship"} <= {x["reason"] for x in sample}

        # second run the same day: details come from the cache; first_seen is kept
        run.main()
        latest2 = json.load(open(os.path.join(run.DATA, "latest.json")))
        assert {j["title"] for j in latest2["jobs"]} == expect_kept
        assert all(j["first_seen"] == latest["jobs"][0]["first_seen"] for j in latest2["jobs"])
        health = json.load(open(os.path.join(run.DATA, "health.json")))["sources"]
        assert health["_details"]["fetched"] == 0, health["_details"]

        # facts cached under older description patterns are stale: those details are fetched again
        cache_path = os.path.join(run.DATA, "detail_cache.json")
        with open(cache_path) as fh:
            cache = json.load(fh)
        for facts in cache.values():
            facts["v"] = "old"
        with open(cache_path, "w") as fh:
            json.dump(cache, fh)
        run.main()
        health = json.load(open(os.path.join(run.DATA, "health.json")))["sources"]
        assert health["_details"]["fetched"] == 11, health["_details"]  # every candidate with a detail page

        # midday run: JobSpy is skipped and one board fails; their jobs are carried and stay new today.
        # A carried row must still pass today's rules: a Bayt row with a title the filters now exclude
        # (planted in latest.json as if an older run had kept it) is not carried
        latest_path = os.path.join(run.DATA, "latest.json")
        with open(latest_path) as fh:
            planted = json.load(fh)
        planted["jobs"].append(dict(titles["Junior Data Analyst"], key="planted", title="Quality Control Analyst",
                                    url="https://www.bayt.com/en/uae/jobs/qc-analyst-3/"))
        with open(latest_path, "w") as fh:
            json.dump(planted, fh)
        streaks_path = os.path.join(run.DATA, "streaks.json")
        with open(streaks_path) as fh:
            old = json.load(fh)
        old["jobspy:switched-off"] = {"fails": 9, "last_ok": None, "ran": "2026-11-01", "error": "blocked"}
        with open(streaks_path, "w") as fh:
            json.dump(old, fh)
        full_stamp = planted["generated"]["last_full"]
        FAILING.add("careem")
        os.environ["FULL_RUN"] = "0"
        run.main()
        latest3 = json.load(open(os.path.join(run.DATA, "latest.json")))
        assert latest3["generated"]["last_full"] == full_stamp and not latest3["generated"]["full_run"]
        md3 = open(os.path.join(run.DATA, "latest.md"), encoding="utf-8").read()
        assert "career systems only; LinkedIn and Bayt are searched once a day" in md3
        assert os.path.exists(os.path.join(run.DATA, "direct_links.json"))  # kept as the full run left it
        titles3 = {j["title"]: j for j in latest3["jobs"]}
        assert set(titles3) == expect_kept, set(titles3) ^ expect_kept
        assert latest3["summary"]["carried_over"] == 2
        assert titles3["Junior Data Analyst"]["is_new"] and titles3["Data Scientist"]["is_new"]
        assert titles3["Junior Data Analyst"]["apply_url"].startswith("https://acme.wd3.")  # kept on a carried row
        assert "agency" in titles3["Junior Data Analyst"]["flags"]  # flags refreshed on a carried row
        # failures in a row are counted across runs; LinkedIn did not run this time and keeps its count
        stuck = latest3["summary"]["status"]["failing_in_a_row"]
        assert stuck == {"oracle:NoSites": 4, "jobspy:linkedin": 3}, stuck  # not the one switched off on 1 Nov

        # history saved under an older key: known jobs must not come back as new
        seen_path = os.path.join(run.DATA, "seen.json")
        with open(seen_path) as fh:
            seen = json.load(fh)
        legacy = {"legacy-%d" % n: dict(v, first_seen="2026-10-01") for n, v in enumerate(seen.values())}
        with open(seen_path, "w") as fh:
            json.dump(legacy, fh)
        FAILING.discard("careem")
        os.environ["FULL_RUN"] = "1"
        run.main()
        latest4 = json.load(open(os.path.join(run.DATA, "latest.json")))
        assert {j["title"] for j in latest4["jobs"]} == expect_kept
        assert not any(j["is_new"] for j in latest4["jobs"]), [j["title"] for j in latest4["jobs"] if j["is_new"]]
        assert all(j["first_seen"] == "2026-10-01" for j in latest4["jobs"])

        # LinkedIn answers again, without descriptions. The page of each role new today is read, one at
        # a time, until the first refusal; not for jobs seen on an earlier day or described elsewhere
        with open(seen_path) as fh:
            seen = json.load(fh)
        seen["oldco"] = {"first_seen": "2026-10-01", "last_seen": str(run.today_dubai()),
                         "title": "Data Engineer Trainee", "employer": "OldCo"}
        with open(seen_path, "w") as fh:
            json.dump(seen, fh)
        LINKEDIN["open"] = True
        search["linkedin_pages"] = 20
        run.main()
        latest5 = json.load(open(os.path.join(run.DATA, "latest.json")))
        titles5 = {j["title"]: j for j in latest5["jobs"]}
        pages = latest5["summary"]["status"]["linkedin_pages"]
        print("linkedin pages:", pages, LI_ASKED)
        assert LI_ASKED[-1] == "9006" and not {"9003", "9004", "9005", "9008", "9009"} & set(LI_ASKED), LI_ASKED
        dnata5 = titles5["Data Analyst, dnata Cargo"]  # LinkedIn says "dnata", the group's site "dnata Cargo"
        assert dnata5["seen_on"] == ["emirates_group", "jobspy:linkedin"] and dnata5["source"] == "emirates_group"
        li_queries = json.load(open(os.path.join(run.DATA, "health.json")))["sources"]["jobspy:linkedin"]["meta"]["by_query"]
        assert li_queries["data analyst"]["results"] == len(LI_ROWS) and li_queries["data analyst"]["kept"] >= 4, li_queries
        assert "Business Insights Analyst - Emiratization Graduate Programme" not in titles5  # dropped unread
        assert pages["wanted"] == 8 and pages["blocked"] == 1 and pages["read"] == len(LI_ASKED) - 1, pages
        assert pages["skipped"] == 8 - len(LI_ASKED) and pages["dropped"] == {"nationals-only": 1}, pages
        assert "entry_level" in titles5["Junior Data Scientist"]["flags"]
        acme = titles5["Junior Data Scientist"]
        assert acme["is_new"] and "0-1 years" in acme["snippet"] and acme["min_years"] == 0, acme
        assert "Graduate Data Analyst Programme" not in titles5 and "MIS Analyst" not in titles5
        assert not titles5["Data Engineer Trainee"]["is_new"] and titles5["Junior AI Engineer"]["snippet"] == ""
        assert "jobspy:linkedin" in titles5["Junior Python Developer"]["seen_on"]
        sample5 = json.load(open(os.path.join(run.DATA, "rejected_sample.json")))
        gulf = [x for x in sample5 if x["employer"] == "Gulf Bank"][0]
        assert gulf["reason"] == "nationals-only" and "open to UAE Nationals only" in gulf["why"], gulf
        # the LinkedIn copy of Oracle's nationals-only job has no words of its own: it takes Oracle's verdict
        mis = [x for x in sample5 if x["source"] == "jobspy:linkedin" and x["title"] == "MIS Analyst"][0]
        assert mis["reason"] == "nationals-only" and mis["from"] == "oracle:ADIB", mis
        assert latest5["summary"]["verdicts_shared"] == 1
        md = open(os.path.join(run.DATA, "latest.md"), encoding="utf-8").read()
        assert "**LinkedIn pages:**" in md and "1 dropped after reading (1 nationals-only)" in md, md[:1500]
        assert "stopped at a refusal (429 /jobs/view/9006)" in md

        # a second full run the same day: pages already read come from the cache, the daily limit holds
        LI_PAGES["9006"] = (200, "/jobs/view/9006", "Entry level. 1 year of experience.")
        del LI_ASKED[:]
        search["linkedin_pages"] = 1
        run.main()
        latest6 = json.load(open(os.path.join(run.DATA, "latest.json")))
        titles6 = {j["title"]: j for j in latest6["jobs"]}
        pages = latest6["summary"]["status"]["linkedin_pages"]
        assert len(LI_ASKED) == 1 and LI_ASKED[0] in {"9006", "9007"}, LI_ASKED
        # (the graduate role's page, 9013, was read in the run before: graduate titles are read first)
        assert pages["wanted"] == 5 and pages["read"] == 1 and pages["over_limit"] == 4, pages
        assert "Graduate Data Analyst Programme" not in titles6 and "Junior Data Scientist" in titles6
        assert titles6["Junior Data Scientist"]["is_new"]  # still new today
        sample6 = json.load(open(os.path.join(run.DATA, "rejected_sample.json")))
        gulf = [x for x in sample6 if x["employer"] == "Gulf Bank"][0]  # its words come from the cache now
        assert gulf["reason"] == "nationals-only" and "open to UAE Nationals only" in gulf["why"], gulf

        # a third full run reads the pages left over. LinkedIn's own level label decides three of them:
        # "Entry level" marks the role, "Mid-Senior level" ranks it lower, "Internship" drops it
        del LI_ASKED[:]
        search["linkedin_pages"] = 20
        run.main()
        latest7 = json.load(open(os.path.join(run.DATA, "latest.json")))
        titles7 = {j["title"]: j for j in latest7["jobs"]}
        assert {"9010", "9011", "9012"} <= set(LI_ASKED) and len(LI_ASKED) == 4, LI_ASKED
        # "Internship" on LinkedIn does not drop a role whose title says graduate: graduate programmes stay
        assert "AI Agent Engineer Graduate" in titles7, sorted(titles7)
        assert "entry_level" in titles7["Reporting Analyst"]["flags"], titles7["Reporting Analyst"]
        assert titles7["Business Analyst"]["flags"] == ["mid_senior"], titles7["Business Analyst"]
        assert titles7["Reporting Analyst"]["score"] == 3.0 + 1.0 + 0.5 + 1.0  # lane, new, this week, entry level
        assert titles7["Business Analyst"]["score"] == 2.3 + 1.0 + 0.5 - 1.0
        assert "Data Analyst (Dubai Office)" not in titles7
        sample7 = json.load(open(os.path.join(run.DATA, "rejected_sample.json")))
        epsilon = [x for x in sample7 if x["employer"] == "Epsilon Co"][0]
        assert epsilon["reason"] == "internship" and epsilon["why"].endswith("internship"), epsilon
        assert latest7["summary"]["status"]["linkedin_pages"]["dropped"] == {"internship": 1}
        md7 = open(os.path.join(run.DATA, "latest.md"), encoding="utf-8").read()
        assert "LinkedIn says mid-senior" in md7 and "1 dropped after reading (1 internship)" in md7
        assert all(j["track"] == "core" for j in latest7["jobs"])

        # the wider net: customer service, operations, HR, admin and collections roles are kept in a list
        # of their own, below the data and tech roles. Selling roles, reposting sites, roles for
        # experienced people and roles that need another language are out; a title that states its years
        # meets the years rule
        WIDE_ROWS.extend([
            ("Call Center Agent - Arabic Speaker", "Desert Telecom", "No prior experience required; training is provided."),
            ("Collection Officer", "Gulf Recovery", "Fresh graduates are welcome.", 16),  # posted 25 October
            ("Customer Service Officer", "Harbour Bank", "Minimum 4 years of experience in a bank branch."),
            ("Account Manager", "Joblet-AI", "A remote role."),
            ("Enterprise Account Executive", "BigSoft", "Sell to the largest accounts."),
            ("Sales Executive (5 Years UAE Experience)", "Old Hands Trading", ""),
            ("Customer Service Agent - Russian Speaker", "Volga Travel", "Russian is a must."),
            ("Relationship Manager", "Harbour Bank", "Manage a portfolio of clients."),
            ("Telesales Executive", "Sand Telecom", "Call new customers."),
            ("HR Assistant", "Palm Group", "Fresh graduates welcome."),  # HR asks for HR experience
            ("Logistics Coordinator", "Jebel Ali Freight", "1-2 years of experience with shipping documents."),
            ("Operations Assistant", "Jebel Ali Freight", "Training is provided."),
            ("Customer Service Agent - Own Visa Only", "Gulf Mall Services", "Join our team."),
            ("Call Centre Team Leader", "Desert Telecom", "Lead a team of agents."),
            ("Customer Service Agent (3 Years UAE Experience)", "Gulf Mall Services", ""),
            ("Collection Officer - Bank Experience Must", "Gulf Recovery", ""),
        ])
        before = dict(latest7["summary"]["rejected"])
        run.main()
        latest8 = json.load(open(os.path.join(run.DATA, "latest.json")))
        titles8 = {j["title"]: j for j in latest8["jobs"]}
        assert set(titles8) == set(titles7) | {"Call Center Agent - Arabic Speaker", "Collection Officer",
                                               "Operations Assistant"}, set(titles8) ^ set(titles7)
        agent, officer = titles8["Call Center Agent - Arabic Speaker"], titles8["Collection Officer"]
        assert agent["family"] == "customer" and agent["track"] == "wide" and "entry_level" in agent["flags"], agent
        assert officer["family"] == "collections" and officer["track"] == "wide" and officer["min_years"] is None, officer
        assert all(j["track"] == "core" for j in latest8["jobs"] if j["title"] in titles7)
        assert agent["score"] == 1.7 + 1.0 + 0.5 + 1.0, agent["score"]  # lane, new, this week, entry level
        assert titles8["Operations Assistant"]["family"] == "operations", titles8["Operations Assistant"]
        after = latest8["summary"]["rejected"]
        # "1+ years": the wider net keeps no role that asks for years: 4 in a description, 3 in a title,
        # 1-2 in a description (a data role asking for 2 would stay)
        for reason, more in (("reposting-site", 1), ("sales", 4), ("experienced-role", 1), ("other-language", 1),
                             ("1+ years", 3), ("3+ years", 0), ("senior", 1), ("hr", 1), ("no-sponsorship", 1)):
            assert after.get(reason, 0) - before.get(reason, 0) == more, (reason, before, after)
        md8 = open(os.path.join(run.DATA, "latest.md"), encoding="utf-8").read()
        core_at = md8.index("## Data, AI, software, IT and graduate programmes (%d, " % len(titles7))
        wide_at = md8.index("## Wider net: customer service, operations, admin, collections (3, 3 new today)")
        assert core_at < md8.index("Junior Data Scientist") < wide_at < md8.index("Call Center Agent - Arabic Speaker")
        assert md8.count("| 1 | ") == 2, md8  # each list is numbered from 1
        assert officer["posted"] == "2026-10-25" and officer["is_new"], officer
        assert "Customer service / call centre" in md8 and "| Collections / AR / AP |" in md8
        assert "| Operations / logistics |" in md8 and "Sales and HR roles," in md8
        assert "in the wider net, roles asking for any years at all (more than one at a named employer) or labelled mid-career" in md8

        # a role stays 7 days after it was last seen. Rows planted as if earlier runs had kept them:
        latest_path = os.path.join(run.DATA, "latest.json")
        with open(latest_path) as fh:
            planted = json.load(fh)

        def earlier(title, employer, last_seen, **kw):
            row = dict(officer, key="planted", title=title, employer=employer, first_seen="2026-11-01",
                       last_seen=last_seen, is_new=False, posted="2026-11-01",
                       url="https://www.bayt.com/en/uae/jobs/%s/" % title.lower().replace(" ", "-"))
            row.update(kw)
            return row

        planted["jobs"] += [
            # on a job site, last returned five days ago: kept, and the list says so
            earlier("Customer Service Representative", "Sand Telecom", "2026-11-05", posted="2026-11-04"),
            # kept by an earlier run, a selling role by today's rules: gone
            earlier("Account Manager", "Harbour Bank", "2026-11-09"),
            # on a job site, last returned nine days ago: gone
            earlier("Recovery Officer", "Dune Finance", "2026-11-01"),
            # kept yesterday, but today's run reads its description and finds four years asked: gone
            earlier("Customer Service Officer", "Harbour Bank", "2026-11-09"),
            # on an employer's own board, which answers today and no longer lists it: it closed
            earlier("Junior Platform Engineer", "Ziina", "2026-11-09", source="ashby:ziina", source_type="ashby",
                    family="software", cv="Backend_Engineer", track="core", seen_on=["ashby:ziina"]),
            # on an employer's board that fails today, last seen six days ago: kept
            earlier("Operations Coordinator", "Careem", "2026-11-04", source="greenhouse:careem",
                    source_type="greenhouse", family="admin", cv="General", seen_on=["greenhouse:careem"]),
            # found on a job site yesterday; the employer's own board carries a 2023 ad of the same name,
            # which today's run drops as stale. An old ad says nothing about the role: kept
            earlier("Backend Developer", "dubizzle Group", "2026-11-09", family="software", cv="Backend_Engineer",
                    track="core"),
            # a job-site role that came without a posting date, first seen two days ago
            earlier("Admin Assistant", "Palm Logistics", "2026-11-09", posted=None, first_seen="2026-11-08"),
            # kept by an earlier run, but it asks for 2 years: the wider net no longer keeps it
            earlier("Office Administrator", "Palm Logistics", "2026-11-09", min_years=2),
        ]
        with open(latest_path, "w") as fh:
            json.dump(planted, fh)
        FAILING.add("careem")
        run.main()
        FAILING.discard("careem")
        latest9 = json.load(open(os.path.join(run.DATA, "latest.json")))
        titles9 = {j["title"]: j for j in latest9["jobs"]}
        assert set(titles9) == set(titles8) | {"Customer Service Representative", "Operations Coordinator",
                                               "Backend Developer", "Admin Assistant"}, set(titles9) ^ set(titles8)
        tele, coord = titles9["Customer Service Representative"], titles9["Operations Coordinator"]
        assert coord["family"] == "operations", coord  # planted as admin: today's lanes decide
        assert tele["last_seen"] == "2026-11-05" and not tele["is_new"] and tele["track"] == "wide", tele
        assert tele["family"] == "customer" and coord["last_seen"] == "2026-11-04" and coord["track"] == "wide", coord
        assert titles9["Backend Developer"]["source"] == "jobspy:bayt" and titles9["Backend Developer"]["track"] == "core"
        assert latest9["summary"]["carried_over"] == 5, latest9["summary"]  # those four and Careem's row of today
        assert latest9["summary"]["by_track"] == {"core": len(titles7) + 1, "wide": 6}, latest9["summary"]["by_track"]
        md9 = open(os.path.join(run.DATA, "latest.md"), encoding="utf-8").read()
        row = [line for line in md9.splitlines() if "Customer Service Representative" in line][0]
        assert row.endswith("last seen 5 days ago |"), row
        assert "last seen 6 days ago" in [line for line in md9.splitlines() if "Operations Coordinator" in line][0]
        assert "A role stays for 7 days after it was last seen." in md9
        assert md9.count("last seen") == 3, md9  # the two rows and the sentence above; nothing seen today says it
        # the wider net is sorted by posting date, newest first, whether or not a role is new today: the
        # role posted on 25 October is new and still comes last. A role without a posting date takes the
        # day it was first seen, and its Posted cell says so
        assert "each sorted by date, newest first, and by fit within a day" in md9
        table = md9[md9.index("## Wider net: customer service, operations, admin, collections (6, 3 new today)"):
                    md9.index("## Sources this run")]
        wide9 = [line.split("[")[1].split("]")[0] for line in table.splitlines() if line.startswith("| ") and "[" in line]
        assert wide9 == ["Call Center Agent - Arabic Speaker", "Operations Assistant", "Admin Assistant",
                         "Customer Service Representative", "Operations Coordinator", "Collection Officer"], wide9
        assert "| seen 2026-11-08 |" in [line for line in table.splitlines() if "Admin Assistant" in line][0]
        # the data and tech list too (30 November): the newest date first, whatever the rank, and the
        # best fit first within a day
        core9 = md9[md9.index("## Data, AI, software"):md9.index("## Wider net")].splitlines()
        shown = [line.split("[")[1].split("]")[0] for line in core9 if line.startswith("| ") and "[" in line]
        rows9 = {j["title"]: j for j in latest9["jobs"] if j["track"] == "core"}
        days = [rows9[t]["posted"] or rows9[t]["first_seen"] for t in shown]
        assert days == sorted(days, reverse=True) and len(set(days)) > 1, days
        for a, b in zip(shown, shown[1:]):  # within a day, the higher score first
            if (rows9[a]["posted"] or rows9[a]["first_seen"]) == (rows9[b]["posted"] or rows9[b]["first_seen"]):
                assert rows9[a]["score"] >= rows9[b]["score"], (a, b)
        old_top = max((j for j in rows9.values() if (j["posted"] or j["first_seen"]) < days[0]), key=lambda j: j["score"])
        assert shown.index(old_top["title"]) > max(i for i, t in enumerate(shown) if days[i] == days[0])

        # Workday read from a PC (tools/workday_from_pc.py): a file of its own, never merged into the
        # list. The status panel points to it only while Workday refuses this run and the file exists
        assert run.workday_from_pc() is None
        quiet = dict(latest9["summary"]["status"], failing={"oracle:NoSites": "no sites set"})
        assert not any("latest_workday" in line for line in run.status_lines(quiet, True))
        rows = [j for j in latest9["jobs"] if j["title"] in ("HR Data Analyst", "Call Center Agent - Arabic Speaker",
                                                             "Collection Officer", "Data Scientist")]
        text = workday_from_pc.render(rows, {titles9["Data Scientist"]["key"]}, 22, 23,
                                      {"Shell": "HTTP 429, too many requests"}, "2026-11-10 12:15", TODAY)
        assert "<!-- read: 2026-11-10 12:15 -->" in text and "22 of 23 employers answered, 4 roles pass" in text, text
        assert "**Did not answer:** Shell (HTTP 429, too many requests)" in text
        there = text.index("## Also in latest.md (1)")
        assert text.index("## Not in latest.md (3)") < text.index("HR Data Analyst") < text.index(
            "Call Center Agent - Arabic Speaker") < text.index("Collection Officer") < there < text.index("Data Scientist")
        with open(os.path.join(run.DATA, "latest_workday.md"), "w", encoding="utf-8") as fh:
            fh.write(text)
        assert run.workday_from_pc() == "2026-11-10 12:15"
        refused = {"workday:Mastercard": {"ok": False, "error": "HTTP 429, too many requests"}, "amazon": {"ok": True}}
        status = run.run_status(refused, {}, latest9["jobs"], TODAY)
        assert status["workday_from_pc"] == "2026-11-10 12:15", status
        line = [x for x in run.status_lines(status, True) if "latest_workday.md" in x]
        assert line and line[0].endswith("last on 2026-11-10 12:15"), run.status_lines(status, True)
        assert "workday_from_pc" not in run.run_status({"amazon": {"ok": True}}, {}, latest9["jobs"], TODAY)
        idle = workday_from_pc.render_idle(23, 23, "2026-11-10 12:15")
        assert "reads Workday again (23 of 23" in idle and "<!-- read: 2026-11-10 12:15 -->" in idle

        def card(title, company, years, level):
            return types.SimpleNamespace(title=title, company=company, experience_range=years, job_level=level,
                                         date_posted=TODAY, job_url="https://www.bayt.com/en/uae/jobs/%s/" % title,
                                         location=types.SimpleNamespace(display_location=lambda: "Dubai, UAE"))

        cards = [card("Customer Service Executive", "Desert Telecom", "0-1 Years", "entry level"),
                 card("Customer Service Officer", "Harbour Bank", "2-5 Years", "mid career"),  # wider net: no years
                 card("Customer Care Executive", "Gulf Telecom", "", "mid career"),  # wider net: not mid-career
                 card("Data Analyst", "Gulf Data", "1-3 Years", "mid career"),  # data and tech: up to 2 years
                 card("Data Analyst", "Old Co", "1-2 Years", "management"),  # a management role
                 card("HR Assistant", "Palm Group", "", "")]
        bayt = workday_from_pc.bayt_jobs(cards, "customer service")
        assert bayt[0]["desc"] == "Experience: 0-1 Years." and bayt[1]["_level"] == "mid-senior level"
        assert bayt[0]["source"] == "jobspy:bayt" and bayt[0]["employer"] == "Desert Telecom", bayt[0]
        state = os.path.join(tmp, "pc-state")
        os.makedirs(state)
        kept = {r["title"]: r for r in workday_from_pc.check(bayt, state, TODAY)}
        assert set(kept) == {"Customer Service Executive", "Data Analyst"}, sorted(kept)
        care = dict(bayt[2], family="customer", cv="General", seniority="unspecified")
        assert run.final_checks(care, TODAY, {}) == "mid-career" and care["_why"].startswith("Bayt lists"), care
        # a wider-net row kept before this rule, flagged mid-senior, leaves the list at the next run
        carried = dict(latest9["jobs"][0], title="Customer Service Agent", employer="Gulf Telecom", flags=["mid_senior"])
        assert not run.recheck(carried, TODAY)
        carried_core = dict(latest9["jobs"][0], title="Data Analyst", employer="Gulf Data", flags=["mid_senior"])
        kept_core = run.recheck(carried_core, TODAY)
        assert kept_core and "mid_senior" in carried_core["flags"], (kept_core, carried_core)  # data and tech: flagged only
        assert kept["Data Analyst"]["employer"] == "Gulf Data" and kept["Data Analyst"]["min_years"] == 1
        assert "entry_level" in kept["Customer Service Executive"]["flags"]
        page = workday_from_pc.render_bayt(list(kept.values()), set(), ["customer service"], 4,
                                           {"data entry": "response status code 502"}, "2026-11-10 12:20", TODAY)
        assert "<!-- read: 2026-11-10 12:20 -->" in page and "1 of 4 searches answered (customer service)" in page
        assert "## Not in latest.md (2)" in page and "**Not answered:** data entry (response status code 502)" in page
        mid = workday_from_pc.check(workday_from_pc.bayt_jobs([card("IT Support Specialist", "Gulf IT", "", "mid career")],
                                                              "it support"), state, TODAY)
        assert "Bayt says mid career" in run.table_row(1, mid[0], TODAY), run.table_row(1, mid[0], TODAY)
        with open(os.path.join(run.DATA, "latest_bayt.md"), "w", encoding="utf-8") as fh:
            fh.write(page)
        status = run.run_status({"amazon": {"ok": True}}, {}, latest9["jobs"], TODAY)
        assert status["bayt_from_pc"] == "2026-11-10 12:20", status
        assert any(x.endswith("[latest_bayt.md](latest_bayt.md), last on 2026-11-10 12:20")
                   for x in run.status_lines(status, True)), run.status_lines(status, True)
        # with pc_bayt empty (Bayt switched off on 24 Dec 2026) the panel says it is not searched and still
        # links the last file; with searches listed it says they are read from a PC
        assert status.get("bayt_off") and any(x.startswith("- **Bayt:** not searched")
                                               for x in run.status_lines(status, True)), status
        search["pc_bayt"] = ["data analyst"]
        status = run.run_status({"amazon": {"ok": True}}, {}, latest9["jobs"], TODAY)
        assert not status.get("bayt_off") and any("read from a PC into [latest_bayt.md]" in x
                                                   for x in run.status_lines(status, True)), status
        del search["pc_bayt"]

        # 13 December 2026. The wider net: an ad for one gender and a service title that sells are out; a
        # named employer (config: known_employers, or any employer whose own system is collected) may ask
        # for one year, other employers for none
        cfg["known_employers"] = ["Marina Bank"]
        run._KNOWN = None
        WIDE_ROWS.extend([
            ("Customer Service Executive (Female)", "Creek Trading", "Join our team."),
            ("Office Administrator", "Creek Trading", "We are hiring a Female Office Administrator for our branch."),
            ("Office Assistant", "Creek Trading", "Office Assistant (Male or Female) to support the office. Training is provided."),
            ("Customer Service Representative", "Sand Realty", "Telesales Representative. You will call new leads."),
            ("Customer Care Officer", "Marina Bank", "1 year of experience in a call centre."),
            ("Customer Care Agent", "Creek Trading", "1 year of experience in a call centre."),
            ("Reservations Agent", "Marina Bank", "3 years of experience in reservations."),
            ("PLC Automation Engineer", "Creek Controls", "Fresh graduates welcome."),
            ("Project Coordinator", "Creek Interiors", "Project Coordinator for fit-out works. Fresh graduates welcome."),
            ("IT Support Engineer", "Creek Interiors", "We deliver interior fit-out projects. Fresh graduates welcome."),
        ])
        # the PC's roles (tools/workday_from_pc.py writes this file): merged as rows of their own sources
        pc_row = dict(officer, title="ServiceNow Technical Consultant (Fresh Graduate)", employer="DXC Technology",
                      source="workday:DXC Technology", source_type="employer", seen_on=["workday:DXC Technology"],
                      family="software", cv="Backend_Engineer", track="core", posted="2026-11-08", flags=[],
                      first_seen="2026-11-01", snippet="Fresh graduates welcome.", url="https://dxc.example/job/1")
        pc_dupe = dict(pc_row, title="Call Center Agent - Arabic Speaker", employer="Desert Telecom")  # already listed
        pc_gone = dict(pc_row, title="Customer Service Executive (Female)", employer="Cigna")  # today's rules drop it
        with open(os.path.join(run.DATA, run.PC_FILE), "w") as fh:
            json.dump({"workday": {"read": "2026-11-09 14:40", "jobs": [pc_row, pc_dupe, pc_gone]},
                       "bayt": {"read": "2026-11-01 09:00", "jobs": [dict(pc_row, title="Junior Data Analyst", employer="Old Read Co")]}}, fh)
        before = dict(latest9["summary"]["rejected"])
        before_fields = set(latest9["jobs"][0])
        run.main()
        latest10 = json.load(open(os.path.join(run.DATA, "latest.json")))
        titles10 = {j["title"]: j for j in latest10["jobs"]}
        added = set(titles10) - set(titles9)
        assert added == {"Office Assistant", "Customer Care Officer", "IT Support Engineer",
                         "ServiceNow Technical Consultant (Fresh Graduate)"}, added
        after = latest10["summary"]["rejected"]
        for reason, more in (("gender-restricted", 2), ("sales", 1), ("1+ years", 1), ("2+ years", 1), ("other-discipline", 2)):
            assert after.get(reason, 0) - before.get(reason, 0) == more, (reason, before, after)
        sample10 = json.load(open(os.path.join(run.DATA, "rejected_sample.json")))
        why = {x["title"]: x.get("why", "") for x in sample10}
        assert "Female Office Administrator" in why["Office Administrator"], why["Office Administrator"]
        assert "Telesales" in why["Customer Service Representative"] and "fit-out" in why["Project Coordinator"]
        care = titles10["Customer Care Officer"]
        assert care["named_employer"] and care["min_years"] == 1 and not titles10["Office Assistant"]["named_employer"]
        # every field the list had before is still there; the new ones sit beside them
        assert before_fields | {"max_years", "named_employer"} == set(care), set(care) ^ before_fields
        for field in ("key", "title", "employer", "sector", "city", "location", "family", "cv", "seniority", "url",
                      "source", "source_type", "posted", "age_days", "min_years", "flags", "first_seen", "last_seen",
                      "is_new", "score", "snippet", "seen_on", "apply_url", "track"):
            assert all(field in j for j in latest10["jobs"]), field
        # the PC's row: new the day it joins the list, last seen the day the PC read it; a read older than
        # three days is not merged and shows as a source that did not answer
        dxc = titles10["ServiceNow Technical Consultant (Fresh Graduate)"]
        assert dxc["is_new"] and dxc["first_seen"] == str(TODAY) and dxc["last_seen"] == "2026-11-09", dxc
        assert dxc["source"] == "workday:DXC Technology" and dxc["named_employer"] and dxc["track"] == "core"
        assert latest10["summary"]["from_pc"] == 1, latest10["summary"]
        health10 = json.load(open(os.path.join(run.DATA, "health.json")))["sources"]
        assert health10["pc:workday"]["ok"] and health10["pc:workday"]["fetched"] == 3, health10["pc:workday"]
        assert not health10["pc:bayt"]["ok"] and "2026-11-01" in health10["pc:bayt"]["error"], health10["pc:bayt"]
        assert "pc:bayt" in latest10["summary"]["status"]["failing"]
        history10 = json.load(open(os.path.join(run.DATA, "history", "%s.json" % TODAY)))
        assert dxc["key"] in {r["key"] for r in history10}
        # the next run still has it (the PC's file is fresh), no longer new once the day has passed
        run.main()
        again = {j["title"]: j for j in json.load(open(os.path.join(run.DATA, "latest.json")))["jobs"]}
        assert again["ServiceNow Technical Consultant (Fresh Graduate)"]["first_seen"] == str(TODAY)
        # a row nobody read (LinkedIn without its page) is marked and ranked a point and a half lower
        assert "unverified" in titles10["Data Engineer Trainee"]["flags"]  # LinkedIn never gave its page
        assert "unverified" not in titles10["Junior BI Developer"]["flags"]  # its page was read on an earlier run
        assert any("unverified" in j["flags"] for j in latest10["jobs"]) and "description not read" in open(
            os.path.join(run.DATA, "latest.md"), encoding="utf-8").read()
        assert "unverified" not in dxc["flags"] and "unverified" not in care["flags"]
        # order (13 December): in latest.json as in latest.md, never an older row above a newer one;
        # rank, the named employer and the unverified mark only order the rows of one date
        days10 = [run.day_of(j) for j in latest10["jobs"]]
        assert days10 == sorted(days10, reverse=True) and len(set(days10)) > 2, days10
        md10 = open(os.path.join(run.DATA, "latest.md"), encoding="utf-8").read()
        for part in (md10[md10.index("## Data, AI, software"):md10.index("## Wider net")],
                     md10[md10.index("## Wider net"):md10.index("## Sources this run")]):
            shown = [line.split("[")[1].split("]")[0] for line in part.splitlines() if line.startswith("| ") and "[" in line]
            dates = [run.day_of(titles10[t]) for t in shown]
            assert dates == sorted(dates, reverse=True), dates
        wide_today = [j["title"] for j in latest10["jobs"] if j["track"] == "wide" and run.day_of(j) == str(TODAY)]
        assert wide_today[0] == "Customer Care Officer", wide_today  # the named employer first within the day
        graded = [dict(officer, title=t, employer=e, posted=p, first_seen=p, score=sc, track=tr, named_employer=n)
                  for t, e, p, sc, tr, n in (
                      ("Old Graduate Programme", "Big Co", "2026-11-01", 9.0, "core", True),
                      ("Small Shop Admin", "Shop", "2026-11-09", 1.0, "wide", False),
                      ("Bank Admin", "Bank", "2026-11-09", 0.5, "wide", True),
                      ("Unread Analyst", "X", "2026-11-09", 2.0, "core", False),
                      ("Read Analyst", "Y", "2026-11-09", 3.5, "core", False))]
        assert [r["title"] for r in run.newest_first(graded)] == [
            "Read Analyst", "Unread Analyst", "Bank Admin", "Small Shop Admin", "Old Graduate Programme"]
        # graduate programmes: one still listed on its employer's own board is not stale, however old
        # (a "Commercial Graduate Scheme - Junior Data Scientist" first published six months before);
        # any other role that old is, and so is an old graduate ad on a job site
        def old_ad(title, family, source_type="ats", days=180, desc="Join the team in Dubai."):
            return {"title": title, "employer": "Cobble Energy", "family": family, "seniority": "junior",
                    "location": "Dubai, UAE", "source": "greenhouse:cobble", "source_type": source_type,
                    "posted": TODAY - timedelta(days=days), "desc": desc, "url": "https://x.example/" + title}
        scheme = old_ad("Commercial Graduate Scheme - Junior Data Scientist", "data_science")
        assert run.final_checks(scheme, TODAY, {}) is None and scheme["age_days"] == 180, scheme
        assert run.final_checks(old_ad("Graduate Programme 2027", "graduate"), TODAY, {}) is None
        assert run.final_checks(old_ad("Junior Data Scientist", "data_science"), TODAY, {}) == "stale"
        assert run.final_checks(old_ad("Graduate Programme 2027", "graduate", "indeed", 30), TODAY, {}) == "stale"
        # "a General Manager role within 5 to 8 years of programme completion" is not experience asked
        elevator = old_ad("2027 Elevator Graduate Programme", "graduate", days=10, desc="Our Elevator programme "
                          "prepares graduates for a General Manager role within 5 to 8 years of programme completion.")
        assert run.final_checks(elevator, TODAY, {}) is None and elevator["min_years"] is None, elevator
        # ranking: a graduate lane row above the same day's data role; "1 to 3 years" is not entry level
        ranged = old_ad("Project Analyst", "analyst", days=1, desc="1 to 3 years of UAE experience as an analyst.")
        assert run.final_checks(ranged, TODAY, {}) is None and ranged["flags"] == [] and ranged["max_years"] == 3, ranged
        senior_ba = old_ad("BA - Product Owner", "product", days=1, desc="A Business Analyst / Product Owner with up "
                           "to 10 years of experience bridging strategy and delivery.")
        assert run.final_checks(senior_ba, TODAY, {}) == "3+ years"
        # a carried row written before 13 December (no max_years) takes today's rules from the words its
        # record kept; one written since was judged on its whole description, its site's label and its
        # page's facts, and the 280-character snippet does not judge it again
        def legacy(**kw):
            return {k: v for k, v in dict(officer, **kw).items() if k != "max_years"}
        carried_f = legacy(title="Office Admin", employer="Creek Trading", snippet="WE ARE HIRING - FEMALE OFFICE ASSISTANT")
        assert not run.recheck(carried_f, TODAY)
        carried_r = legacy(title="Project Coordinator", employer="Creek Co", family="business", track="core",
                           min_years=1, flags=["entry_level"], snippet="1 to 3 years of UAE experience as a Site Coordinator.")
        assert run.recheck(carried_r, TODAY) and "entry_level" not in carried_r["flags"], carried_r
        judged = dict(officer, title="Office Admin", employer="Creek Trading", max_years=None,
                      snippet="Female customers visit our showroom daily; the role is open to all applicants.")
        assert run.recheck(judged, TODAY), judged
        labelled = dict(officer, title="Junior Data Analyst", employer="Gulf Data", family="data_analyst", track="core",
                        min_years=2, max_years=5, flags=["entry_level"], snippet="")  # Bayt said Entry Level
        assert run.recheck(labelled, TODAY) and "entry_level" in labelled["flags"], labelled
        unread_ok = dict(officer, title="SAP Solutions Analyst", employer="Accenture", family="analyst", track="core",
                         source="workday:Accenture", source_type="employer", max_years=None, flags=[], snippet="")
        assert run.recheck(unread_ok, TODAY, {}) and "unverified" not in unread_ok["flags"], unread_ok

        # the PC merge after the review: a damaged file never stops the run; the employer's own copy wins
        # over a job site's; the employers that answered a fresh read are reported; a row without a date
        # is ordered by the day the PC read it
        pc_path = os.path.join(run.DATA, run.PC_FILE)
        for damaged in ("{not json", "[]", json.dumps({"workday": ["x"]}), json.dumps({"workday": {"read": 5}})):
            with open(pc_path, "w", encoding="utf-8") as fh:
                fh.write(damaged)
            h = {}
            assert run.merge_pc([], {}, set(), {}, h, TODAY) == (0, {}), damaged
            assert any(not v.get("ok") for v in h.values()), (damaged, h)
        workday_row = dict(officer, title="Junior Data Analyst", employer="Acme Holdings", source="workday:Acme",
                           source_type="employer", seen_on=["workday:Acme"], family="data_analyst", cv="Data_Analyst",
                           track="core", posted="2026-11-08", flags=[], min_years=0, max_years=1,
                           snippet="0-1 years of SQL.", url="https://acme.example/job/7", named_employer=True)
        listed = dict(workday_row, source="jobspy:linkedin", source_type="linkedin", seen_on=["jobspy:linkedin"],
                      url="https://www.linkedin.com/jobs/view/77", flags=["unverified"], min_years=None,
                      max_years=None, snippet="", employer="Acme", posted=str(TODAY), age_days=0)
        listed["key"] = util.job_key(listed["employer"], listed["title"])
        bayt_copy = dict(workday_row, source="jobspy:bayt", source_type="bayt", url="https://www.bayt.com/x/")
        undated = dict(workday_row, title="Operations Coordinator", employer="Palm Freight", source="jobspy:bayt",
                       source_type="bayt", family="operations", track="wide", posted=None, min_years=None,
                       max_years=None, url="https://www.bayt.com/y/", named_employer=False)
        broken = {"title": "No Employer Here"}
        no_city = {k: v for k, v in dict(bayt_copy, title="Customer Service Agent", employer="Palm Freight").items()
                   if k != "city"}  # table_row would stop the run on it
        bad_date = dict(workday_row, title="SAP Solutions Analyst", posted="1 day ago")  # a later recheck would
        with open(pc_path, "w", encoding="utf-8") as fh:
            json.dump({"bayt": {"read": "2026-11-08 12:20", "jobs": [bayt_copy, undated, broken, no_city]},
                       "workday": {"read": "2026-11-09 12:20", "jobs": [workday_row, bad_date],
                                   "answered": ["Acme", "Zeta"]}}, fh)
        recs, h, pc_seen = [listed], {}, {}
        added, covered = run.merge_pc(recs, pc_seen, set(), {}, h, TODAY)
        assert covered == {"workday:Acme": "2026-11-09", "workday:Zeta": "2026-11-09"}, covered
        assert h["pc:workday"].get("skipped") == 1 and h["pc:bayt"].get("skipped") == 2, h
        # the employer's earlier date moves the row's age with it
        assert listed["posted"] == "2026-11-08" and listed["age_days"] == (TODAY - date(2026, 11, 8)).days, listed
        assert added == 1 and len(recs) == 2, recs  # the job itself once; the undated Bayt row added
        assert listed["source"] == "workday:Acme" and listed["url"] == "https://acme.example/job/7", listed
        assert listed["seen_on"] == ["jobspy:bayt", "jobspy:linkedin", "workday:Acme"], listed["seen_on"]
        assert "unverified" not in listed["flags"] and listed["min_years"] == 0, listed  # the PC read the page
        assert h["pc:bayt"]["ok"], h
        row = [r for r in recs if r["title"] == "Operations Coordinator"][0]
        assert row["first_seen"] == str(TODAY) and run.day_of(row) == "2026-11-08", (row["first_seen"], run.day_of(row))
        assert "| seen 2026-11-08 |" in run.table_row(1, row, TODAY) and row["is_new"]
        # later runs keep that day after the PC reads the row again: seen.json has it as first seen
        assert pc_seen[row["key"]]["first_seen"] == "2026-11-08", pc_seen[row["key"]]
        # a fresh PC read closes only the roles last seen by the day of the read
        gone = {"source": "workday:Acme", "last_seen": "2026-11-09"}
        assert run.source_read(gone, covered, {}) and run.source_read(dict(gone, last_seen="2026-11-01"), covered, {})
        assert not run.source_read(dict(gone, last_seen="2026-11-10"), covered, {})  # seen after the read
        assert not run.source_read(dict(gone, source="workday:Other"), covered, {})
        assert run.source_read(dict(gone, source="workday:Other"), covered, {"workday:Other": {"ok": True}})
        # a role this run read itself is not added again from the PC; the Bayt copy only joins its seen_on
        own = dict(workday_row, key=util.job_key(workday_row["employer"], workday_row["title"]), seen_on=["workday:Acme"])
        added, _ = run.merge_pc([own], {}, set(), {}, {"workday:Acme": {"ok": True}}, TODAY)
        assert added == 1 and own["seen_on"] == ["jobspy:bayt", "workday:Acme"], (added, own["seen_on"])
        os.remove(pc_path)

        # a LinkedIn page read under earlier patterns still counts as read, but is read again when there is
        # room, and its verdict is not passed on to the job's other copies
        li = {"title": "Junior Data Analyst", "employer": "Acme", "desc": "", "_detail": ("linkedin", "77"),
              "url": "https://www.linkedin.com/jobs/view/77"}
        old_facts = {run.detail_key(li): {"v": "old", "nat": None}}
        assert run.has_description(li, old_facts) and not run.described_now(li, old_facts)
        assert run.described_now(li, {run.detail_key(li): {"v": util.FACTS_VERSION, "nat": None}})
        # a verdict cached for the other list does not apply, except the gender one
        def employer_job(title, family):
            return {"title": title, "employer": "Acme", "family": family, "seniority": "junior", "location": "Dubai, UAE",
                    "source": "oracle:Acme", "source_type": "employer", "posted": TODAY, "desc": "",
                    "url": "https://acme.example/%s" % family, "_detail": ("oracle", "x")}
        da = employer_job("Junior Data Analyst", "data_analyst")
        facts = {"nat": None, "yrs": None, "top": None, "ns": False, "ov": False, "fr": False, "d": str(TODAY),
                 "v": util.FACTS_VERSION}
        assert run.final_checks(da, TODAY, {run.detail_key(da): dict(facts, tx="sales", trk="wide")}) is None
        da = employer_job("Junior Data Analyst", "data_analyst")
        assert run.final_checks(da, TODAY, {run.detail_key(da): dict(facts, tx="gender-restricted", trk="wide")}) == \
            "gender-restricted"
        # a host that refused three times: the sources not asked are "not run", not failures, and keep
        # their streak as it was
        def left_alone():
            raise http_mod.LeftAlone("x.example answered 429 3 times in a row: left alone for the rest of this run")
        h = {}
        run.run_tasks([("workday:Skipped", left_alone)], h)
        assert h["workday:Skipped"]["not_run"] and not h["workday:Skipped"]["ok"], h
        st = run.run_status(h, {}, [], TODAY)
        assert st["failing"] == {} and st["not_run"] == ["workday:Skipped"], st
        assert any("Not asked this run:** 1 sources" in x for x in run.status_lines(dict(st, job_sites=["Indeed"]), True))
        assert "workday:Skipped" not in run.update_streaks(h, TODAY)
        print("offline end-to-end run passes")
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    main()
