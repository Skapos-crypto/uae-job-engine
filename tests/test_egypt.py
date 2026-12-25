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
from engine import job_boards, portals, sources, util  # noqa: E402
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
    # found missing by a review of the first day's list, 25 December 2026
    ("Web Developer", "software"), ("PHP Laravel Developer", "software"), ("Junior WordPress Developer", "software"),
    ("ETIC, Software Testing - Associate", "software"), ("ETIC, SAP CPI - Associate", "software"),
    ("Care Advisor - Fluent English Speaker", "customer"), ("CRM & Complaints Specialist", "customer"),
    ("Customer Service Expert - Grads - English", "customer"), ("Call Center Agent - Intermediate English Level", "customer"),
    ("Executive (Accounts Payable)", "collections"), ("Specialist (Administration)", "admin"),
    ("IT Network Specialist", "it"), ("Linux Admin", "it"), ("Product Engineer, New Grad", "graduate"),
    ("Graduate Trainee - Mid Level", "graduate"), ("IT Staff (Network Engineer)", "it"), ("Next.js Developer", "software"), ("LiDAR Annotation Specialists (2D/3D)", "data_analyst"),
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
    ("Microsoft D365 F&O Support Analyst FR/EN", "other-language"),
    # a developer of something else, and front-end work
    ("Business Developer", "no-family"), ("Real Estate Developer", "no-family"), ("Course Developer", "no-family"),
    ("React Developer", "no-family"), ("Junior ReactJS Developer", "no-family"), ("Angular JS Developer", "no-family"), ("Unity Game Developer", "no-family"), ("Skin Care Advisor", "no-family"),
    # grades past two years, and other trades that carry a lane's word
    ("Staff Backend Engineer - Financial Services", "senior"), ("Intermediate Backend Java Engineer", "senior"),
    ("Software Quality Engineer - Mid Level", "senior"), ("IR Analyst", "excluded-title"),
    ("Analytical Technical Services Analyst", "excluded-title"), ("Field Data Collector", "excluded-title"),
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
                 "Excellent command of the Turkish language", "Graduates of the German University in Cairo, fluent in German"):
        assert language_match(text), text
    for text in ("Fluent in English; French is a plus.", "Very good command of English. German is an advantage.",
                 "Excellent English and Arabic.", "Our German parent company was founded in 1905.",
                 "Fluency in English or French", "We support French customers with their English requests.",
                 "An influencer and creator marketing platform connecting Korean brands", "Excellent opportunity at the Greek Campus",
                 "Graduates of the German University required"):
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
                             ("السن لا يزيد عن 30 سنة", None, None), ("Age: 18 to 35. Graduates and undergraduates.", None, None),
                             # without the word "experience"; a company's or a course's years are not asked for
                             ("Requirements - 2+ years in marketing operations", 2, None), ("4-6 years in project coordination", 4, 6),
                             ("Trusted for 9 years in healthcare", None, None), ("Bachelor degree (4 years in university)", None, None),
                             ("Minimum 3 years in data analysis", 3, None), ("Acme, a leader with 9 years in logistics, hires fresh graduates.", None, None),
                             ("1 year in customer service is a plus.", None, None), ("We have 10+ years in payments. Freshers welcome.", None, None),
                             ("السن حتى 30 سنة، بدون خبرة", None, None), ("العمر حتى 28 عام. لا يشترط خبرة", None, None),
                             # a newcomer fits: from some months, up to a year, from zero
                             ("Experience: 6 months to 2 years", 0, 2), ("12 months to 3 years experience", 3, None),
                             ("Drop outs for at least one year. Work Experience: none", None, None),
                             ("خبرة حتى سنة", None, None), ("خبرة من 0 إلى سنتين", 0, 2)):
        assert (min_years(text), years_top(text)) == (years, top), (text, min_years(text), years_top(text))
    # newcomers, in this market's words
    for text in ("Grads only", "Undergrads can apply", "Gap year students are welcome", "حديثي التخرج", "لا يشترط خبرة"):
        assert fresh_ok(text), text

    # another trade by what the description says: a medical degree that is asked for, selling under an engineer's title
    for family, text, verdict in (("customer", "Medical background is a must. 6 months - 3 years", "other-discipline"),
                                  ("customer", "Medical background is preferred.", None),
                                  ("customer", "Healthcare account. No medical background required, full training provided.", None),
                                  ("customer", "A medical background is not required.", None),
                                  ("admin", "Bachelor's degree in Pharmacy or any other field.", None),
                                  ("operations", "Bachelor's Degree in Pharmacy. 0-2 years", "other-discipline"),
                                  ("data_analyst", "Bachelor degree in Pharmacy, Computer Science or a related field", None),
                                  ("software", "You work closely with a sales representative on pre-sales.", "sales"),
                                  ("data_analyst", "You work closely with a sales team on its reports.", None)):
        assert run.text_verdict(family, "x", text) == verdict, (family, text, run.text_verdict(family, "x", text))
    # last summer's training goes as last summer's internship does; a graduate programme still listed is still open
    for title, old in (("Summer Training 2026", True), ("Student Program", True), ("Software Internship", True), ("Graduate Programme", False)):
        assert run.too_old({"title": title, "family": "graduate", "source_type": "employer"}, 200) == old, title
    # a location cut to 160 characters still says which country it is in
    far = "; ".join("Remote - Country %d" % n for n in range(20)) + "; Remote - Egypt"
    assert in_country(run.short_place(far)) and len(run.short_place(far)) == 160 and run.short_place("Cairo, Egypt") == "Cairo, Egypt"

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
    print("%d Egypt filter cases pass" % (len(KEEP) + len(DROP) + len(PLACES) + 96))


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


class Canned:
    """The answers one reader gets, in turn (the last one again and again)."""
    def __init__(self, *answers):
        self.answers, self.asked = [a if isinstance(a, FakeResp) else FakeResp(None if isinstance(a, str) else a, text=a if isinstance(a, str) else None)
                                    for a in answers], 0

    def get(self, url, **kw):
        self.asked += 1
        return self.answers[min(self.asked, len(self.answers)) - 1]

    post = get

    def set_gap(self, host, seconds):
        pass


def refuses(reader, emp, *answers):
    """True when a reader fails on these answers. An empty list instead would close every role of the employer."""
    try:
        found = reader(Canned(*answers), emp)
    except sources.SourceError:
        return True
    raise AssertionError("%s took this for an answer: %s" % (reader.__name__, found))


def readers():
    """Career sites on a bad day: an unexpected answer is a failure, never an employer without openings."""
    emp = {"name": "X", "host": "x.example", "section": "s", "portal": "1", "country": "Egypt", "site": "x", "base": "https://x.example/eg/en", "site_id": "1"}
    opening = lambda n: {"contestNo": str(n), "column": ["Data Analyst %d" % n, '["Cairo"]'], "linkedColumn": 0, "locationsColumns": [1]}  # noqa: E731
    page = lambda rows, total: {"requisitionList": rows, "pagingData": {"totalCount": total}}  # noqa: E731
    first = page([opening(n) for n in range(24)], 49)  # one short of a whole page, with more to come
    assert all(refuses(portals.taleo, emp, *a) for a in (({},), (page(None, None),), (page([], 49),), (first, page(None, 49)), (first, page([], 49))))
    jobs, _ = portals.taleo(Canned(first, page([opening(n) for n in range(24, 48)], 49)), emp)
    assert len(jobs) == 48 and jobs[0]["location"] == "Cairo, Egypt", len(jobs)  # 49 announced, 48 there: seen live
    assert portals.taleo(Canned(page([], 0)), emp)[0] == []
    dept = dict(opening(1), column=["CRM System Analyst.Customer and Partner Management", '["Cairo"]'])
    assert portals.taleo(Canned(page([dept], 1)), emp)[0][0]["title"] == "CRM System Analyst"
    listing = lambda n, found, **meta: {"data": [{"slug": "s%d" % i, "title": "Data Analyst"} for i in range(n)], "meta": dict(meta, found=found)}  # noqa: E731
    assert all(refuses(portals.recruitera, emp, *a) for a in (({},), ({"message": "Too Many Attempts."},), (listing(0, 9),),
                                                              (listing(50, 108, next_cursor="c"), {"message": "Too Many Attempts."})))
    assert len(portals.recruitera(Canned(listing(50, 58, next_cursor="c"), listing(8, 58)), emp)[0]) == 58
    assert portals.recruitera(Canned(listing(0, 0)), emp)[0] == []
    hits = lambda jobs, total: {"refineSearch": {"status": 200, "totalHits": total, "data": {"jobs": jobs}}}  # noqa: E731
    assert refuses(portals.phenom_country, emp, hits([], 40)) and portals.phenom_country(Canned(hits([], 0)), emp)[0] == []
    assert refuses(portals.shazamme, emp, []) and refuses(portals.shazamme, emp, [{"page_item_url": "a", "data": {"jobName": "Agent", "country": "India"}}])
    box = '<article class="latest_jobs_box"><a %shref="/en/egypt/jobs/it-support-1/">IT Support Engineer</a> 20-Dec-2026</article>'
    jobs, meta = portals.talentera(Canned(box % ""), emp)
    assert jobs[0]["title"] == "IT Support Engineer" and meta["partial"] and refuses(portals.talentera, emp, box % 'rel="x" ')
    card = '<ul class="jobs__list"><a %shref="/jobs/a-1" class="jobs__list__job"><h2>Data Analyst</h2></a></ul>'
    assert len(portals.luxoft(Canned(card % ""), emp)[0]) == 1 and refuses(portals.luxoft, emp, card % 'rel="x" ')
    # the date a list leaves out is on the job page
    ld = '<script type="application/ld+json">%s</script>' % json.dumps({"@type": "JobPosting", "description": "Join us.", "datePosted": "2026-04-04",
                                                                          "jobLocation": {"address": {"addressLocality": "Cairo", "addressCountry": "Egypt"}}})
    found = portals.talentbrew_detail(Canned(ld), "u")
    assert (found, found.posted, found.location) == ("Join us.", date(2026, 4, 4), "Cairo, Egypt")
    assert portals.luxoft_detail(Canned(ld), "u").posted == date(2026, 4, 4)
    # a remote job without a place, paid in Egyptian pounds
    rows = [{"id": str(n), "Posting_Title": "Backend Developer", "Remote_Job": True, "Currency": c} for n, c in ((1, "EGP"), (2, "USD"))]
    zoho = '<input type="hidden" value="%s" id="jobs">' % json.dumps(rows).replace('"', "&quot;")
    assert [j["location"] for j in portals.zohorecruit(Canned(zoho), {"token": "x", "name": "X"})[0]] == ["Remote, Egypt", "Remote"]
    employers_own_sites(emp)
    # Wuzzuf reaches back over the days that no read covered; two employers that hide their names are not one
    run.today_dubai = lambda: TODAY
    assert [run.days_missed(s) for s in (None, {"last_ok": None}, {"last_ok": "2026-12-24"}, {"last_ok": "2026-12-23"}, {"last_ok": "2026-12-20"})] == [0, 0, 0, 0, 3]
    job_boards._cairo_now = lambda: datetime(2026, 12, 24, 16, 0)
    assert job_boards.wuzzuf(Canned(wuzzuf_page("/a/jobs-in-egypt"), wuzzuf_page("/a/jobs-in-egypt?start=1")), {})[1]["since"] == "2026-12-23 04:00"
    assert job_boards.wuzzuf(Canned(wuzzuf_page("/a/jobs-in-egypt"), wuzzuf_page("/a/jobs-in-egypt?start=1")), {"days_missed": 2})[1]["since"] == "2026-12-21 04:00"
    hidden = [job_boards._wuzzuf_job({"attributes": {"title": "Data Entry Specialist", "uri": "jobs/p/%s-data-entry-cairo" % ad}}, {})["employer"] for ad in ("a1", "b2")]
    assert hidden == ["Confidential ad a1", "Confidential ad b2"] and all(util.is_agency(e) for e in hidden)
    assert job_key(hidden[0], "Data Entry Specialist") != job_key(hidden[1], "Data Entry Specialist")
    # a recruiter's number in the ways it is written here, and an address cut in half; a list of years is not a number
    for text in ("WhatsApp 201012345678", "wa.me/201012345678", "01012345678/01112345678", "Call (02) 2345 6789", "Call 010.1234.5678"):
        assert "[phone]" in util.public_text(text) and "2345" not in util.public_text(text), util.public_text(text)
    assert util.public_text("batches 2010 2011 2012 only, 2011-2012-2013") == "batches 2010 2011 2012 only, 2011-2012-2013"
    print("Egypt: the career-site readers fail loudly")


def employers_own_sites(emp):
    """The readers added on 25 December 2026, each on a page drawn as its site draws one, and on one that changed."""
    def row(reader, *answers, **more):
        jobs, meta = reader(Canned(*answers), dict(emp, **more))
        assert len(jobs) == 1, jobs
        return jobs[0]["title"], jobs[0]["location"], str(jobs[0]["posted"])

    item = '<p class="attrax-vacancy-tile__item-label">%s</p> <p class="x attrax-vacancy-tile__item-value">%s</p>'
    tile = ('<div class="attrax-vacancy-tile x" data-jobid="7"><a class="attrax-vacancy-tile__title" href="/job/a-jid-7">Stock Analyst</a>'
            + item % ("Location", "Maadi, Egypt") + item % ("Brand", "instashop") + "</div>")
    assert row(portals.attrax_country, tile, query="options=845") == ("Stock Analyst", "Maadi, Egypt", "None")
    assert portals.attrax_country(Canned(tile), dict(emp, query="options=845"))[0][0]["employer"] == "instashop"
    for changed in ("<html>a new layout</html>", '<article class="attrax-vacancy-tile-new" data-jobid="1">Data Analyst</article>'):
        assert refuses(portals.attrax_country, dict(emp, query="options=845"), changed)
    loc = "<loc>https://a.example/job/%s</loc>"
    links = loc % "it-coordinator-in-grand-hotel-cairo-egypt-jid-5" + loc % "guest-agent-in-hotel-dubai-united-arab-emirates-jid-6"
    assert row(portals.attrax_sitemap, links, sitemap="s") == ("IT Coordinator", "Grand Hotel Cairo Egypt", "None")
    assert refuses(portals.attrax_sitemap, dict(emp, sitemap="s"), "<urlset></urlset>")
    # a SuccessFactors sitemap: the town and the title are in the address; one without a town, or in Virginia, is left out
    links = "<urlset>" + "".join(loc % x for x in ("Nasr-City-Document-Controller/11/", "Alexandria-Account-Manager-VA-22312/12/", "Accountant/13/"))
    assert row(portals.sf_sitemap, links) == ("Document Controller", "Nasr City, Egypt", "None")
    feed = ("<rss><item><title>Data Analyst (Cairo, EG)</title><link>https://s.example/1</link><g:location>Cairo, EG</g:location>"
            "<description>&lt;p&gt;Join us.&lt;/p&gt;</description></item></rss>")
    assert row(portals.sf_sitemap, feed) == ("Data Analyst", "Cairo, EG", "None") and refuses(portals.sf_sitemap, emp, "<html></html>")
    assert refuses(portals.sf_sitemap, emp, "<urlset><loc>https://s.example/careers/JobDetail/99</loc></urlset>")
    page = ('<div class="jobDisplayShell"><span class="joblayouttoken-label">Posting Start Date:</span> <span>%s</span> <p>Join us.</p></div>'
            '<div id="footer">All jobs</div>')
    found = portals.sf_sitemap_detail(Canned(page % "12/19/26"), "u")
    assert found.posted == date(2026, 12, 19) and "Join us." in found and "All jobs" not in found, (found, found.posted)
    assert portals.sf_sitemap_detail(Canned(page % "05/12/2026"), "u").posted is None  # May or December: not guessed
    search = '<form name="search"></form><%s class="article article--result a"><a href="https://d.example/PipelineDetail/x/9">Data Analyst</a>' \
             '<span class="list-item-location"> Cairo </span> 18-Dec-2026</article>'
    assert row(portals.avature_pipelines, search % "article") == ("Data Analyst", "Cairo", "2026-12-18")
    assert refuses(portals.avature_pipelines, emp, search % "section") and refuses(portals.avature_pipelines, emp, "<html></html>")
    listed = lambda jobs, n: json.dumps(json.dumps({"jobs": jobs, "brands": [], "totalPages": 1, "totalJobs": n}, separators=(",", ":")))  # noqa: E731
    opening = {"title": "iXp Intern", "locations": "Cairo, Egypt", "displayDate": "2026-12-01T00:00:00Z", "url": "/en/jobs/1"}
    assert row(portals.sap, listed([opening], 1)) == ("iXp Intern", "Cairo, Egypt", "2026-12-01")
    assert refuses(portals.sap, emp, listed([], 4)) and refuses(portals.sap, emp, "<html></html>")
    card = (portals.DANONE_FILTER + ' <article class="cmp-contentfragment x danone-job-model" title="Data Analyst" city="Cairo" country="%s" '
            'posted="1797465600000" description="&lt;p&gt;Join us.&lt;/p&gt;"><a href="/en-global/jobs/x.html">x</a></article>')
    assert row(portals.danone, card % "Egypt") == ("Data Analyst", "Cairo, Egypt", "2026-12-17")
    assert refuses(portals.danone, emp, card % "France") and refuses(portals.danone, emp, "<html></html>")
    assert refuses(portals.danone, emp, (card % "Egypt").replace("cmp-contentfragment", "new-card"))
    card = '<div class="cats-card" data-title="%s" data-location="Cairo" data-description="Join us."> <a class="cats-card-inner" href="https://r.example/%d">x</a></div>'
    assert row(portals.rabbit, card % ("Demand Planner", 1) + card % ("Interested in Rabbit?", 2)) == ("Demand Planner", "Cairo, Egypt", "None")
    assert refuses(portals.rabbit, emp, "<html></html>") and refuses(portals.rabbit, emp, '<div class="cats-card new"></div>')
    posting = '<script type="application/ld+json">%s</script>' % json.dumps({"@graph": [{"@type": "Organization"}, {
        "@type": "JobPosting", "description": "&lt;p&gt;Join us.&lt;/p&gt;", "datePosted": "2026-12-13T08:00:00Z"}]})
    found = portals.posting_detail(Canned(posting), "u")
    assert (found, found.posted) == ("Join us.", date(2026, 12, 13)) and portals.posting_detail(Canned("<html></html>"), "u") == ""


def days_in_a_row():
    """What one day's run leaves for the next, through the whole of run.main(), on postings handed to it."""
    tmp, pages, opened = tempfile.mkdtemp(), {}, []
    kept = run.collect, run.DATA, run.load_yaml, run.today_dubai, util.today_dubai

    def read_page(http, url):
        opened.append(url)
        return pages[url]

    def job(title, source="oracle:Acme", employer="Acme", url="https://acme.example/1", kind="employer", **kw):
        if url in pages:
            kw["_detail"] = ("a page", url)
        return dict({"source": source, "source_type": kind, "employer": employer, "sector": "", "title": title, "location": "Cairo, Egypt",
                     "posted": None, "url": url, "desc": ""}, **kw)

    def day(n, postings, **health):
        today = date(2026, 12, 10 + n)
        run.today_dubai = util.today_dubai = lambda: today

        def collect(http, cfg, search, full, into):
            into.update({p["source"]: {"ok": True, "fetched": 1} for p in postings})
            into.update({k.replace("__", ":"): v for k, v in health.items()})
            return [dict(p) for p in postings]
        run.collect = collect
        run.main()
        return json.load(open(os.path.join(run.DATA, "latest.json"), encoding="utf-8"))["jobs"]

    def fresh():
        run.DATA = tempfile.mkdtemp(dir=tmp)
        pages.clear()
        opened.clear()

    try:
        run.load_yaml = lambda name: {}
        portals.DETAILS["a page"] = read_page
        os.environ["FULL_RUN"] = "0"
        # a job page without a word: the row says that nobody read it, and the page is asked for again
        fresh()
        pages["https://acme.example/1"] = ""
        for n in (0, 1):
            assert day(n, [job("Python Developer")])[0]["flags"] == ["unverified"] and len(opened) == n + 1, opened
        pages["https://acme.example/1"] = "Requires 5 years of experience."
        assert day(2, [job("Python Developer")]) == [] and len(opened) == 3
        # one firm's ads for one job: the newest gives the link and the date, wherever it stands in the feed
        fresh()
        ads = [job("Call Center Agent", source="shazamme:S", employer="S", url="https://s.example/%d" % n, posted=date(2026, *d), desc="Join us.")
               for n, d in ((1, (9, 1)), (2, (12, 9)), (3, (11, 2)))]
        row, = day(0, ads)
        assert (row["url"], row["posted"]) == ("https://s.example/2", "2026-12-09"), row
        # ... and of two sites' copies the older date still counts
        row, = day(1, ads + [job("Call Center Agent", source="jobspy:indeed", kind="indeed", employer="S", url="https://i.example/1", posted=date(2026, 12, 8), desc="x")])
        assert (row["url"], row["posted"]) == ("https://s.example/2", "2026-12-08"), row
        # ... whichever comes first: the row keeps the employer's own link, date and years when a job site has a fresher copy
        fresh()
        pages["https://acme.example/1"] = "0-1 years of experience."
        both = [job("Data Analyst", source="jobspy:linkedin", kind="linkedin", url="https://l.example/1", posted=date(2026, 12, 9)), job("Data Analyst", posted=date(2026, 12, 1))]
        for n in (0, 1):
            row, = day(n, both)
            assert (row["url"], row["posted"], row["min_years"], row["max_years"]) == ("https://acme.example/1", "2026-12-01", 0, 1), row
        # a site that shows only its newest jobs does not say that the others have closed; one that lists all of them does
        fresh()
        day(0, [job("IT Support Engineer", source="talentera:P")])
        assert len(day(1, [], talentera__P={"ok": True, "fetched": 0, "meta": {"partial": True}})) == 1
        assert day(2, [], talentera__P={"ok": True, "fetched": 0, "meta": {}}) == []
        # the years read from the employer's page stay when a job site's copy without any joins the row
        fresh()
        pages["https://acme.example/1"] = "Requires 2 years of experience."
        own, copy = job("Data Analyst"), job("Data Analyst", source="jobspy:indeed", kind="indeed", url="https://i.example/2", desc="Join our team.")
        assert day(0, [own, copy])[0]["min_years"] == 2
        row, = day(1, [own, copy])
        assert row["min_years"] == 2 and row["snippet"] == "Join our team." and len(opened) == 1, row
        # a kept row: an address written down before there was a mask is masked; the same ad under an edited name is one row;
        # a role open in many countries is still in this one when its source fails
        fresh()
        everywhere = "; ".join("Remote - Country %d" % n for n in range(20)) + "; Remote - Egypt"
        day(0, [job("Data Entry Clerk", source="wuzzuf", kind="wuzzuf", employer="Confidential", url="https://w.example/1"),
                job("Call Center Agent", source="jobspy:indeed", kind="indeed", url="https://i.example/3", desc="Write to hr"),
                job("AI Engineer", source="ashby:s", kind="ats", url="https://a.example/4", location=everywhere)])
        latest = json.load(open(os.path.join(run.DATA, "latest.json"), encoding="utf-8"))
        next(j for j in latest["jobs"] if j["title"] == "Call Center Agent")["snippet"] = "Write to hr@x-co.com"
        run.save_json("latest.json", latest)
        rows = day(1, [job("Data Entry Clerk", source="wuzzuf", kind="wuzzuf", employer="Confidential ad 1", url="https://w.example/1")], ashby__s={"ok": False, "error": "x"})
        assert sorted((j["title"], j["employer"], j["snippet"]) for j in rows) == [
            ("AI Engineer", "Acme", ""), ("Call Center Agent", "Acme", "Write to [email]"), ("Data Entry Clerk", "Confidential ad 1", "")], rows
    finally:
        run.collect, run.DATA, run.load_yaml, run.today_dubai, util.today_dubai = kept
        portals.DETAILS.pop("a page", None)
        shutil.rmtree(tmp)
    print("Egypt: what one day leaves for the next is right")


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
    for b in cfg["boards"]:
        assert b["ats"] in sources.BOARD_FETCHERS or b["ats"] in portals.BOARDS, b
    known = {"oracle", "workday", "phenom", "successfactors", "jibe", "avature", "attrax", "boards", "known_employers", "amazon", "ibm"}
    assert set(cfg) <= known | set(portals.READERS), set(cfg) - known
    # health.json and the closing of roles go by name: no two alike, also where two readers read one system
    ids = ["%s:%s" % (run.PORTAL_NAMES.get(kind, kind), e["name"]) for kind, entries in cfg.items() if isinstance(entries, list)
           for e in entries if isinstance(e, dict) and "ats" not in e] + ["%s:%s" % (b["ats"], b["token"]) for b in cfg["boards"]]
    assert len(ids) == len(set(ids)), sorted(x for x in set(ids) if ids.count(x) > 1)
    # the two workflows wait for each other, and each starts for its own country
    with open(os.path.join(run.ROOT, ".github", "workflows", "run-country.yml"), encoding="utf-8") as fh:
        job = yaml.safe_load(fh)["jobs"]["collect"]
    assert job["concurrency"] == {"group": "one-collector-at-a-time", "queue": "max", "cancel-in-progress": False}, job["concurrency"]
    assert job["env"]["COUNTRY"] == "${{ inputs.country }}" and job["steps"][0]["with"]["ref"] == "${{ github.ref }}"
    # a full run that fails after its search leaves word of it (engine/when.py --searched)
    assert "when.py --searched" in job["steps"][-1]["run"] and "failure()" in job["steps"][-1]["if"], job["steps"][-1]
    with open(os.path.join(run.ROOT, ".gitignore"), encoding="utf-8") as fh:
        assert os.path.basename(run.SEARCHED) in fh.read().split()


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
    readers()
    whole_run()
    print("Egypt: offline end-to-end run passes")
    days_in_a_row()


if __name__ == "__main__":
    main()
