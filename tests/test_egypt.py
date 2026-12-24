"""Egypt's list: its filters on real titles, and a whole run against canned answers, no network.
Run: python -m tests.test_egypt      (it sets COUNTRY itself: a process collects for one country)"""
import os

os.environ["COUNTRY"] = "egypt"  # before anything of the engine is imported

import json  # noqa: E402
import random  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import types  # noqa: E402
from datetime import date, datetime  # noqa: E402

import run  # noqa: E402
from engine import http as http_mod  # noqa: E402
from engine import job_boards, util  # noqa: E402
from engine.country import COUNTRIES  # noqa: E402
from engine.util import (city_of, classify, elsewhere, fresh_ok, gender_restricted, in_country, job_key,  # noqa: E402
                         language_match, min_years, nationals, other_language, seniority, years_top)
from tools import workday_from_pc  # noqa: E402

TODAY = date(2026, 12, 24)

# (title, lane): seen on Indeed Egypt and on employers' sites, 21-24 December 2026, unless marked otherwise
KEEP = [
    # internships and student programmes are kept here
    ("E-commerce Winter Internship", "graduate"),
    ("Intern - Programme Support", "graduate"),
    ("Data Analyst Intern", "data_analyst"),
    ("Software Engineering Internship", "software"),
    ("IT Intern", "it"),
    ("Summer Internship Program 2027", "graduate"),
    ("AMECA Future Track - Full Stack Software Engineering Graduate", "software"),
    # data, software and IT
    ("Business Intelligence & Performance Analyst", "bi"),
    ("Specialist, Omnichannel Insights & Analytics", "bi"),
    ("IT Technical Support Engineer", "it"),
    ("IT Specialist (BPO)", "it"),
    ("IT Automation & AI Solutions Engineer", "ai_ml"),
    ("Odoo Specialist", "software"),
    # the wider net: call centres first
    ("English Customer Service Representatives", "customer"),
    ("Customer Support Specialist | Grads only|", "customer"),
    ("Customer Service Chat Account 14k grads", "customer"),
    ("Arabic Customer Service Representative (B1 English Required)", "customer"),
    ("Customer service agents| B1+ EN Speakers | Chat & Calls", "customer"),
    ("Customer Service Representative (Remote)", "customer"),  # no visa hangs on an office here
    ("Partner Support Advisor", "customer"),  # a service desk, not a firm's partner
    ("Back office English account", "admin"),
    ("Accounts Payables Advisor", "collections"),
    ("Order Management Specialist", "operations"),
    # a desk in Cairo that serves another country (Tamara's titles)
    ("UAE Customer Care Advisor (Non-voice)", "customer"),
    ("UAE Partner Care Advisor (Voice)", "customer"),
    # from 5,835 real postings of 24 December 2026, judged by two rule sets written apart from each other
    ("Customer Experience Specialist (Chat)", "customer"),
    ("Digital Ambassador Agent (Outsource)", "customer"),
    ("e&UAE - Mail & Chat Account Agent (B2 English Speakers)", "customer"),
    ("Software Quality Assurance & Testing Engineers", "software"),
    ("Oracle APEX Engineer", "software"),
    ("IT Junior Specialist", "it"),
    ("Oracle Consulting – HCM Fusion FreshGrad - Contractor for Pharos", "graduate"),
    ("Work Experience Programme – Product Management", "graduate"),
    ("Workforce Scheduler", "operations"),
    ("3D Data Annotation Specialist", "data_analyst"),
    # ads in Arabic
    ("ممثل خدمه عملاء", "customer"),
    ("أخصائي تحصيل بنكي", "collections"),
    ("موظف كول سنتر", "customer"),
    ("مدخل بيانات", "admin"),
    ("محلل بيانات", "data_analyst"),
    ("مبرمج ويب", "software"),
    ("أخصائي دعم فني", "it"),
    ("فرص عمل لحديثي التخرج", "graduate"),
]

DROP = [  # (title, reason)
    ("Marketing Winter Internship", "graduate-other-discipline"),
    ("Internship | Marketing", "graduate-other-discipline"),
    ("Medical Communications Winter Internship", "graduate-other-discipline"),
    ("Internship | Production", "graduate-other-discipline"),
    ("Sales Intern", "sales"),
    ("Explore Winter Internship - Sustainability & CSR", "graduate-other-discipline"),  # CSR: not a call centre's
    ("2027 WHS Intern", "graduate-other-discipline"),
    ("Lab Analyst (1 Year Contract )", "excluded-title"),
    ("Food and Beverage Coordinator", "excluded-title"),
    ("Interlocking Systems Engineer", "excluded-title"),
    ("Customer Service Wolof Language Speaker", "other-language"),
    ("Fresh Accountant", "excluded-title"),
    ("3D Visualization Coordinator", "excluded-title"),  # interiors, not business intelligence
    ("US Telesales Representative – English Speaker", "sales"),
    ("English Customer Service (Sales/Technical Support) B2/C1", "sales"),
    # call centres hire by language here, often without the word "speaker"
    ("German Customer Service Representative – GDS Experience Required", "other-language"),
    ("Customer Service Representative (English / French Bilingual)", "other-language"),
    ("Customer service English/Spanish", "other-language"),
    ("Italian Technical Support Agent", "other-language"),
    # Arabic: sales, accounting, other trades, HR, managers
    ("مندوب مبيعات", "sales"),
    ("محاسب حديث التخرج", "excluded-title"),
    ("سائق", "excluded-title"),
    ("أخصائي موارد بشرية", "hr"),
    ("مدير خدمة عملاء", "senior"),
]

PLACES = {  # location as a source writes it -> the city shown, or None when it is not Egypt
    "القاهرة, C, Egypt": "Cairo", "الجيزة, GZ, Egypt": "Giza", "المعادي, C, Egypt": "Maadi",
    "القاهرة الجديدة, C, Egypt": "New Cairo", "مدينة نصر, C, Egypt": "Nasr City", "الإسكندرية, ALX, Egypt": "Alexandria",
    "السادس من أكتوبر, GZ, Egypt": "6th of October", "القرية الذكية, GZ, Egypt": "Smart Village",
    "مدينة العاشر من رمضان, SHR, Egypt": "10th of Ramadan", "GH, Egypt": "Egypt", "Egypt": "Egypt",
    "Cairo, EG": "Cairo", "Cairo, Egypt; Egypt": "Cairo", "New Cairo, Egypt": "New Cairo", "EGY--Cairo--El-Rehab-City": "New Cairo",
    "Giza, EG, 12577": "Giza", "EG - Cairo - Smart Village": "Smart Village", "2 Locations; Egypt": "Egypt",
    "Alexandria, VA, United States": None, "Alexandria, Virginia": None, "Cairo, GA, USA": None, "Cairo, Illinois": None,
    "Dubai, United Arab Emirates": None, "Sheikh Zayed Road, Dubai": None, "Eger, Hungary": None, "Riyadh, Saudi Arabia": None,
    "Alexandria, VA; Cairo, Egypt": "Cairo", "USA, Virginia, Alexandria": None,
    "Cairo, Georgia, United States of America": None, "Alexandria, New South Wales": None, "US - VA, Alexandria": None, "Cairo On-site": "Cairo", "Cairo, Cairo Governorate": "Cairo",
}


def filters():
    bad = []
    for title, lane in KEEP:
        got = classify(title)
        if got[0] != lane or seniority(title) == "senior":
            bad.append("KEEP %-70s wanted %s, got %s %s" % (title, lane, got, seniority(title)))
    for title, reason in DROP:
        got = classify(title)
        if got != (None, reason):
            bad.append("DROP %-70s wanted %s, got %s" % (title, reason, got))
    for where, city in PLACES.items():
        if in_country(where) != (city is not None) or (city and city_of(where) != city):
            bad.append("PLACE %-60s wanted %s, got %s %s" % (where, city, in_country(where), city_of(where)))
    if bad:
        print("\n".join(bad))
        raise SystemExit("%d Egypt filter cases failed" % len(bad))

    # another country in a title: a place of work when it stands where a place does, a market otherwise
    for title in ("Accountant - Riyadh, KSA", "Data Analyst (Saudi Arabia)", "Customer Service Agent | Dubai",
                  "خدمة عملاء - السعودية"):
        assert elsewhere(title), title
    for title in ("UAE Customer Care Advisor (Voice)", "Call Center Agent - KSA Account", "Data Analyst (KSA Market)",
                  "Data Analyst - Cairo"):
        assert not elsewhere(title), title
    # ... and an employer's own site is believed about its location, a job site is not
    row = {"title": "Data Analyst - Dubai", "employer": "Acme", "location": "Cairo, Egypt"}
    assert run.prefilter(dict(row, source_type="indeed"))[1] == "title-elsewhere"
    assert run.prefilter(dict(row, source_type="employer"))[0] == "data_analyst"
    assert run.prefilter(dict(row, location="Dubai, UAE", source_type="employer"))[1] == "not-egypt"

    assert run.prefilter({"title": "Chat Customer Care Agent/ e& UAE/ B2/ Grads", "employer": "X", "location": "Cairo, Egypt",
                          "source_type": "indeed"})[0] == "customer"  # the account served, not the place
    # an ad for people with disabilities says so in its title; a company that welcomes them is not one
    reserved = [m for m in util.HERE.marks if m.flag == "reserved"][0]
    assert reserved.on("Technical Support Engineer Intern for People with Disabilities", "") and reserved.on("ممثل خدمة عملاء (ذوي الهمم)", "")
    assert not reserved.on("Data Analyst", "We welcome people with disabilities.")
    # the UAE's nationals and visa rules have nothing to say here
    assert nationals("Graduate Trainee (UAEN)", "open to UAE nationals only") is None
    assert run.prefilter({"title": "Data Entry - Own Visa", "employer": "X", "location": "Cairo, Egypt"})[0] == "admin"

    # a language a description requires, and one that only helps
    for text in ("Very good German language skills, written and spoken (C1) as well as English (C1).",
                 "Fluent in French and English.", "Requirements: Italian C1 level.", "Native Spanish speakers",
                 "Excellent command of the Turkish language"):
        assert language_match(text), text
    for text in ("Fluent in English; French is a plus.", "Very good command of English. German is an advantage.",
                 "Excellent English and Arabic.", "Our German parent company was founded in 1905.",
                 "Fluency in English or French", "We support French customers with their English requests."):
        assert not language_match(text), text
    assert not other_language("Customer Service Agent - Arabic Speaker") and not other_language("English Customer Service")
    assert not other_language("Customer Service - French or Arabic speakers")
    assert not other_language("Call Center Agent (English or French speakers)")
    assert classify("مسؤول تدريب") == (None, "no-family")  # a training officer, not a trainee

    # years of experience in words and in Arabic (also in Arabic digits); ages are not experience
    for text, years, top in (("Minimum five years of work experience", 5, None), ("two to four years of experience", 2, 4),
                             ("One year of customer care experience", 1, None), ("خبرة لا تقل عن ٣ سنوات في تحليل البيانات", 3, None),
                             ("خبرة لا تقل عن سنة في مجال خدمة العملاء", 1, None), ("خبرة من 1 الى 3 سنوات", 1, 3),
                             ("خبرة سنتين على الأقل", 2, None), ("0-2 years of experience", 0, 2),
                             ("السن لا يزيد عن 30 سنة", None, None), ("Age: 18 to 35. Graduates and undergraduates.", None, None)):
        assert (min_years(text), years_top(text)) == (years, top), (text, min_years(text), years_top(text))
    # newcomers, in this market's words
    for text in ("Grads only", "Undergrads can apply", "Gap year students are welcome", "حديثي التخرج", "لا يشترط خبرة"):
        assert fresh_ok(text), text

    # ads for women only, in both languages; a benefit for women is not a condition
    for title, text in (("Female Logistics Specialist", ""), ("خدمة عملاء", "مطلوب آنسات للعمل بشركة"), ("سكرتيرة", ""),
                        ("Customer Service", "Females only.")):
        assert gender_restricted(title, text), (title, text)
    for title, text in (("Customer Service Specialist", "Paid training, insurance and transportation for ladies."),
                        ("Call Center Agent", "Females' shifts end at 9 PM."), ("خدمة عملاء", "مطلوب شباب وبنات"),
                        ("Call Center Agent", "Male & Female")):
        assert not gender_restricted(title, text), (title, text)

    # one job, one key, whatever the city is called
    assert job_key("Teleperformance Egypt", "Customer Service Agent - Cairo") == job_key("TP", "Customer Service Agent")
    assert job_key("PwC graduates", "ETIC, Cloud Engineering Intern") == job_key("PwC", "ETIC, Cloud Engineering Intern - Cairo")
    assert job_key("Amazon (Souq.com for E-Commerce LLC)", "Data Analyst") == job_key("Amazon.com", "Data Analyst")
    assert job_key("VOIS", "Data Analyst") == job_key("Vodafone Egypt", "Data Analyst (New Cairo)")
    print("%d Egypt filter cases pass" % (len(KEEP) + len(DROP) + len(PLACES) + 67))


# ---------------------------------------------------------------- a whole run, offline

SEARCHES = []


class FakeFrame:
    def __init__(self, rows):
        self.rows = rows

    def to_dict(self, orient):
        return self.rows


def ad(title, company, desc, where="القاهرة, C, Egypt", **kw):
    return dict({"job_url": "https://eg.indeed.com/viewjob?jk=%s" % abs(hash((title, company))), "company": company, "title": title,
                 "location": where, "date_posted": TODAY, "description": desc, "job_url_direct": ""}, **kw)


INDEED = [
    ad("English Customer Service Representative", "Sutherland", "Undergrads and grads. Rotational shifts."),
    ad("Customer Service Representative (English / French Bilingual)", "IntouchCX", "French C1."),
    ad("Customer Service (m/f/d), Claims Health", "Allianz", "Very good German language skills, written and spoken (C1)."),
    ad("ممثل خدمه عملاء", "Driver", "خبرة لا تقل عن سنة في مجال خدمة العملاء"),
    ad("Call Center Agent", "Connectivaa", "B2 English. Transportation for ladies."),
    ad("Data Analyst Intern", "Acme Egypt", "Must be currently enrolled in a university."),
    ad("Data Analyst - Riyadh, KSA", "Rawaj", "0-1 years of experience"),
    ad("Data Scientist", "Siemens", "Minimum five years of work experience."),
    ad("Data Entry - Own Visa", "Gulf Co", "Candidates on their own visa."),
    ad("Junior Data Analyst", "Vodafone Egypt", "Join our analytics team.", where="القرية الذكية, GZ, Egypt")]


def fake_scrape_jobs(site_name, search_term, **kw):
    SEARCHES.append((site_name[0], search_term))
    assert kw.get("location") == "Egypt", kw
    if site_name[0] == "indeed":
        assert kw["country_indeed"] == "egypt" and kw["hours_old"] == 72, kw
        return FakeFrame(INDEED if len([x for x in SEARCHES if x[0] == "indeed"]) == 1 else [])
    return FakeFrame([])


class FakeResp:
    def __init__(self, payload, status=200, text=None):
        self.status_code, self._payload, self.headers = status, payload, {}
        self.text = text if text is not None else json.dumps(payload)

    def json(self):
        return self._payload


def wuzzuf_page(path):
    """One listing page as Wuzzuf draws it, with made-up postings (a real page carries its visitor's address)."""
    def job(n, title, years, level, posted, **kw):
        return {"attributes": dict({"title": title, "uri": "jobs/p/x%d-Cairo-Egypt" % n, "postedAt": posted, "description": "<p>Join us.</p>",
                                    "requirements": "<ul><li>Call 01012345678</li></ul>", "careerLevel": {"name": level}, "keywords": [{"name": "Excel"}],
                                    "workExperienceYears": {"min": years[0], "max": years[1]}, "workTypes": [{"displayedName": "Full Time"}],
                                    "location": {"country": {"name": "Egypt"}, "city": {"name": "Cairo"}, "area": {"name": "Maadi"}}}, **kw),
                "relationships": {"company": {"data": {"id": "7"}}}}
    first = path == "/a/jobs-in-egypt"
    jobs = {"1": job(1, "Junior Data Analyst", (0, 2), "Entry Level", "12/24/2026 15:00:00"),
            "2": job(2, "Customer Service Officer", (3, 5), "Experienced", "12/24/2026 14:00:00"),
            "3": job(3, "Data Analyst Intern", (0, 0), "Student", "12/24/2026 13:00:00")} if first else {
            "4": job(4, "Junior Software Engineer", (0, 1), "Entry Level", "12/20/2026 13:00:00")}  # before the read's window
    state = {"entities": {"job": {"collection": jobs}, "company": {"collection": {"7": {"attributes": {"name": "Nile Tech"}}}}},
             "browsingPage": {"sets": {path: {"resultsOrder": list(jobs), "totalResultsCount": 4000}}}}
    return "<script>Wuzzuf.initialStoreState = %s;</script>" % json.dumps(state)


def fake_request(self, method, url, retries=2, **kw):
    self.calls += 1
    if "wuzzuf.net" in url:
        path = url.split("wuzzuf.net", 1)[1]
        assert path == "/a/jobs-in-egypt" or path.startswith("/a/jobs-in-egypt?start="), url  # all that robots.txt allows
        return FakeResp(None, text=wuzzuf_page(path))
    if "/wday/cxs/" in url and method == "POST":
        body = kw.get("json") or {}
        if not body.get("appliedFacets"):
            return FakeResp({"total": 900, "jobPostings": [], "facets": [{"facetParameter": "locationCountry", "values": [
                {"descriptor": "United Arab Emirates", "id": "ae"}, {"descriptor": "Egypt", "id": "eg"}]}]})
        assert body["appliedFacets"] == {"locationCountry": ["eg"]}, body  # Egypt's facet, not the UAE's
        return FakeResp({"total": 2, "jobPostings": [
            {"title": "ETIC, Data Analytics Trainee", "externalPath": "/job/Cairo/DA_R-1", "locationsText": "Cairo - ETIC",
             "postedOn": "Posted Today"},
            {"title": "ETIC, Senior Data Engineer", "externalPath": "/job/Cairo/TM_R-2", "locationsText": "2 Locations", "postedOn": "Posted Today"}]})
    if "/wday/cxs/" in url:
        return FakeResp({"jobPostingInfo": {"jobDescription": "<p>Fresh graduates welcome.</p>"}})
    if "/search/?" in url:
        assert "locationsearch=Egypt&" in url, url
        row = ('<tr class="data-row"><td><a href="/job/Cairo-Graduate/%d/" class="jobTitle-link">%s</a></td><td>'
               '<span class="jobLocation"> %s </span></td><td><span class="jobDate">Dec 20, 2026 </span></td></tr>')
        return FakeResp(None, text='<b>x</b><table>' + row % (1, "Graduate Software Engineer", "Cairo, EG") +
                        row % (2, "Data Analyst", "Alexandria, VA, US") + "</table>")
    if "example-sf.com/job/" in url:
        return FakeResp(None, text='<span class="jobdescription"><p>0-1 years of experience</p></span><div class="clear"></div>')
    if "amazon.jobs" in url:
        assert "normalized_country_code%5B%5D=EGY" in url, url
        return FakeResp({"jobs": [{"title": "Software Dev Engineer Internship", "normalized_location": "Cairo, EGY",
                                   "job_path": "/en/jobs/9/sde", "posted_date": "December 20, 2026", "basic_qualifications": ""}]})
    if "boards-api" in url:
        if "/boards/tamara/" not in url:
            return FakeResp({}, 404)
        return FakeResp({"jobs": [
            {"title": "UAE Customer Care Advisor (Voice)", "location": {"name": "Cairo, Egypt"}, "offices": [],
             "absolute_url": "https://boards.example/1", "first_published": "2026-12-01T09:00:00Z", "content": "Join our team."},
            {"title": "Summer Internship 2026", "location": {"name": "Cairo, Egypt"}, "offices": [],
             "absolute_url": "https://boards.example/2", "first_published": "2026-05-01T09:00:00Z", "content": "Join us."},
            {"title": "Data Analyst", "location": {"name": "Dubai, UAE"}, "offices": [], "absolute_url": "https://boards.example/3",
             "first_published": "2026-12-01T09:00:00Z", "content": ""}]})
    return FakeResp({}, 404)


def whole_run():
    tmp = tempfile.mkdtemp()
    try:
        run.DATA = os.path.join(tmp, "data", "egypt")  # not there yet: a country's first run ever
        cfg = {"workday": [{"name": "PwC", "tenant": "pwc", "wd": "wd3", "site": "x"}],
               "successfactors": [{"name": "Alstom", "base": "https://careers.example-sf.com"}],
               "boards": [{"ats": "greenhouse", "token": "tamara", "name": "Tamara"}], "amazon": True,
               "known_employers": ["Vodafone", "Sutherland"], "probe": ["nosuchco"]}
        search = {"jobspy": {"indeed": ["(data OR software)", "(customer service)"]}, "pc_bayt": [], "job_boards": {"wuzzuf": True}}
        job_boards._cairo_now = lambda: datetime(2026, 12, 24, 16, 0)
        run.load_yaml = lambda name: cfg if name == "employers.yaml" else search
        run.today_dubai = util.today_dubai = lambda: TODAY
        http_mod.Http.request = fake_request
        sys.modules["jobspy"] = types.ModuleType("jobspy")
        sys.modules["jobspy"].scrape_jobs = fake_scrape_jobs
        random.uniform = lambda a, b: 0
        os.environ["FULL_RUN"] = "1"
        run.main()
        latest = json.load(open(os.path.join(run.DATA, "latest.json"), encoding="utf-8"))
        rows = {j["title"]: j for j in latest["jobs"] if j["source"] != "wuzzuf"}
        assert set(rows) == {"English Customer Service Representative", "Call Center Agent", "Data Analyst Intern", "Data Entry - Own Visa",
                             "Junior Data Analyst", "ETIC, Data Analytics Trainee", "Graduate Software Engineer",
                             "Software Dev Engineer Internship", "UAE Customer Care Advisor (Voice)"}, sorted(rows)
        assert rows["Software Dev Engineer Internship"]["employer"] == "Amazon"
        crowd = [dict(rows["Call Center Agent"], title="Call Center Agent %d" % n) for n in range(8)] + [rows["Data Analyst Intern"]]
        shown, more = run.fold(crowd)  # one employer's many ads for one job take five rows
        assert len(shown) == 6 and more == [(("Connectivaa", "customer"), 3)], more
        # recruiters' numbers and addresses never reach the public files; dates and salaries stay
        assert util.public_text("Call 01100421627 or +20 100 123 4567, cv@x-co.com. EGP 14,200, 2026-12-24.") == \
            "Call [phone] or [phone], [email] EGP 14,200, 2026-12-24.", util.public_text("cv@x-co.com. EGP")
        dropped = latest["summary"]["rejected"]
        for reason, n in (("other-language", 2), ("1+ years", 1), ("mid-career", 1), ("3+ years", 1), ("title-elsewhere", 1), ("senior", 1), ("stale", 1)):
            assert dropped.get(reason) == n, (reason, dropped)
        assert "not-egypt" not in dropped and "not-uae" not in dropped and "no-sponsorship" not in dropped, dropped
        # an internship says so in its flags and Notes; one for current students ranks lower
        intern = rows["Data Analyst Intern"]
        assert intern["flags"] == ["internship", "students_only"], intern
        assert "internship" in rows["Software Dev Engineer Internship"]["flags"]
        assert intern["score"] < rows["Junior Data Analyst"]["score"], (intern["score"], rows["Junior Data Analyst"]["score"])
        assert "own_visa_preferred" not in rows["Data Entry - Own Visa"]["flags"]
        assert rows["Junior Data Analyst"]["city"] == "Smart Village" and rows["Junior Data Analyst"]["named_employer"]
        assert rows["Graduate Software Engineer"]["location"] == "Cairo, EG" and rows["Graduate Software Engineer"]["min_years"] == 0
        md = open(os.path.join(run.DATA, "latest.md"), encoding="utf-8").read()
        assert md.startswith("# Egypt junior roles: 11 open, 11 new today\n\n**Another list:** [UAE](../latest.md)"), md[:200]
        assert "internships included (" in md and "| internship; for current students |" in md, md[:3000]
        assert "nationals" not in md.split("## Status")[0] and "a language other than English or Arabic" in md
        health = json.load(open(os.path.join(run.DATA, "health.json"), encoding="utf-8"))["sources"]
        assert health["workday:PwC"]["meta"]["egypt_total"] == 2 and health["jobspy:indeed"]["ok"], health
        assert json.load(open(os.path.join(run.DATA, "discovered.json")))["boards"] == []
        assert [site for site, _ in SEARCHES] == ["indeed", "indeed"], SEARCHES
        # Wuzzuf: the listing newest first, stopped at the read's window; its form's fields meet the years and level
        # rules, and nothing of its text reaches a file. "Data Analyst Intern" is on Indeed too: one row each employer
        wuz = {j["title"]: j for j in latest["jobs"] if j["source"] == "wuzzuf"}
        assert set(wuz) == {"Junior Data Analyst", "Data Analyst Intern"}, sorted(wuz)
        assert wuz["Junior Data Analyst"]["employer"] == "Nile Tech" and wuz["Junior Data Analyst"]["city"] == "Maadi"
        assert wuz["Junior Data Analyst"]["posted"] == "2026-12-24" and wuz["Junior Data Analyst"]["min_years"] == 0
        assert wuz["Junior Data Analyst"]["url"] == "https://wuzzuf.net/jobs/p/x1-Cairo-Egypt" and "internship" in wuz["Data Analyst Intern"]["flags"]
        for name in os.listdir(run.DATA):
            path = os.path.join(run.DATA, name)
            if os.path.isfile(path):
                text = open(path, encoding="utf-8").read()
                assert "01012345678" not in text and "Join us." not in text.replace("Join us.\"", ""), name
        assert all(not j["snippet"] for j in wuz.values()) and health["wuzzuf"]["meta"]["pages"] == 2, health["wuzzuf"]
        assert "Wuzzuf" in md.split("## Data")[0], md[:1500]
        # the PC's roles join the list as they do in the UAE
        pc = dict(rows["ETIC, Data Analytics Trainee"], title="Graduate Data Engineer", employer="Valeo", source="workday:Valeo",
                  seen_on=["workday:Valeo"], url="https://x.example/1")
        run.save_json(run.PC_FILE, {"workday": {"read": "2026-12-24 12:20", "jobs": [pc], "answered": ["Valeo"]}})
        os.environ["FULL_RUN"] = "0"
        run.main()
        latest = json.load(open(os.path.join(run.DATA, "latest.json"), encoding="utf-8"))
        assert "Graduate Data Engineer" in {j["title"] for j in latest["jobs"]} and latest["summary"]["from_pc"] == 1
        assert latest["summary"]["total"] == 12 and [site for site, _ in SEARCHES] == ["indeed", "indeed"]
        page = workday_from_pc.render([pc], set(), 1, 1, {}, "2026-12-24 12:20", TODAY)
        assert page.startswith("# Workday roles in Egypt, read from a PC"), page[:80]
    finally:
        shutil.rmtree(tmp)


def searches_a_day():
    """The limit is 30 job-site searches a day for both countries together, whatever each file says of itself."""
    import yaml
    total = 0
    for folder in ("config", os.path.join("config", "egypt")):
        with open(os.path.join(run.ROOT, folder, "search.yaml"), encoding="utf-8") as fh:
            cfg = yaml.safe_load(fh)
        total += sum(len(v) for v in (cfg.get("jobspy") or {}).values()) + len(cfg.get("pc_bayt") or [])
    assert total <= 30, total
    with open(os.path.join(run.ROOT, "config", "egypt", "employers.yaml"), encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    from engine import portals, sources
    for b in cfg["boards"]:
        assert b["ats"] in sources.BOARD_FETCHERS or b["ats"] in portals.BOARDS, b
    known = {"oracle", "workday", "phenom", "successfactors", "jibe", "avature", "attrax", "boards", "known_employers", "amazon", "ibm"}
    assert set(cfg) <= known | set(portals.READERS), set(cfg) - known
    for kind, entries in cfg.items():  # health.json and the closing of roles go by name: no two alike
        names = [e["name"] for e in entries if isinstance(e, dict) and "ats" not in e] if isinstance(entries, list) else []
        assert len(names) == len(set(names)), kind
    # the two workflows wait for each other, and each starts for its own country
    with open(os.path.join(run.ROOT, ".github", "workflows", "run-country.yml"), encoding="utf-8") as fh:
        job = yaml.safe_load(fh)["jobs"]["collect"]
    assert job["concurrency"] == {"group": "one-collector-at-a-time", "queue": "max", "cancel-in-progress": False}, job["concurrency"]
    assert job["env"]["COUNTRY"] == "${{ inputs.country }}" and job["steps"][0]["with"]["ref"] == "${{ github.ref }}"


def both_countries():
    """The default is the UAE, untouched by Egypt's words; and what each reads and writes is its own."""
    code = ("import run; from engine import util; from engine.country import ACTIVE; "
            "assert ACTIVE.key == 'uae' and run.DATA.replace(chr(92), '/').endswith('/data') and run.OUTSIDE == 'not-uae'; "
            "assert util.classify('Data Analyst Intern') == (None, 'internship') and util.seniority('Partner Support Advisor') == 'senior'; "
            "assert not util.in_country('Cairo, Egypt') and util.min_years('Minimum five years of experience') is None; "
            "print(util.FACTS_VERSION, len(run.load_yaml('employers.yaml')['workday']), run.load_yaml('search.yaml')['linkedin_pages'])")
    env = {k: v for k, v in os.environ.items() if k != "COUNTRY"}
    out = subprocess.run([sys.executable, "-c", code], cwd=run.ROOT, env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-800:]
    # a change of this value throws away every job page the UAE's runs have read: change it only on purpose
    assert out.stdout.split()[0] == "ca02991e" != util.FACTS_VERSION, out.stdout
    assert "country_egypt" not in subprocess.run([sys.executable, "-c", "import run, sys; print(list(sys.modules))"], cwd=run.ROOT,
                                                 env=env, capture_output=True, text=True).stdout, "the UAE loads Egypt's words"
    wrong = subprocess.run([sys.executable, "-c", "import run"], cwd=run.ROOT, env=dict(env, COUNTRY="egpyt"), capture_output=True, text=True)
    assert wrong.returncode and "one of uae, egypt" in wrong.stderr, wrong.stderr[-300:]
    folders = [c.data_label for c in COUNTRIES.values()]
    assert len(set(folders)) == len(folders), folders


def main():
    assert util.HERE.key == "egypt" and run.DATA.replace("\\", "/").endswith("data/egypt")
    filters()
    assert workday_from_pc.paths_of(COUNTRIES["egypt"])[0] == "data/egypt/latest_workday.md"
    assert workday_from_pc.paths_of(COUNTRIES["uae"])[0] == "data/latest_workday.md"
    both_countries()
    searches_a_day()
    whole_run()
    print("Egypt: offline end-to-end run passes")


if __name__ == "__main__":
    main()
