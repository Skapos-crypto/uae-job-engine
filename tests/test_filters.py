"""Filter checks against real titles seen in UAE job alerts and boards. Run: python -m tests.test_filters"""
from datetime import date

from engine.util import (employer_names, gender_restricted, named_employer, newcomer_years, other_discipline, score,
                         selling_role, years_top)
from engine.util import (REPOSTER_RE, TITLE_NO_VISA_RE, classify, elsewhere, evidence, fresh_ok, in_country as is_uae, is_agency, job_key, min_years,
                         nationals, norm_company, other_language, parse_date, seniority, track_of)

KEEP = [
    ("Backend Engineer", "software"),
    ("HR Data Analyst", "data_analyst"),
    ("HR Governance & MIS Specialist", "bi"),
    ("AI & BUSINESS AUTOMATION ENGINEER", "ai_ml"),
    ("Machine Learning Engineer, Applied AI - Deployed", "ai_ml"),
    ("Specialist- Data Scientist", "data_science"),
    ("Data Scientist AI - 36 Months", "data_science"),
    ("Data Reporting Engineer", "bi"),
    ("Business Analyst - CRM", "business"),
    ("Management Trainee", "graduate"),
    ("Junior Data Analyst", "data_analyst"),
    ("Associate Product Manager", "product"),
    ("Product Owner - Digital Banking", "product"),
    ("Power BI Developer", "bi"),
    ("IT Support Engineer", "it"),
    ("Application Support Analyst", "it"),
    ("Python Developer", "software"),
    ("Graduate Trainee - Data & Analytics", "data_analyst"),
    ("Operations Analyst", "business"),
    ("Analyst, Corporate Strategy", "analyst"),
    ("AI Specialist", "ai_ml"),
    # first live runs, November 2026
    ("Associate Support Engineer - Treasury & Risk", "it"),  # treasury no longer hides a tech role
    ("AML Data Analyst", "data_analyst"),
    ("Credit Risk Modelling Analyst", "analyst"),
    ("Forward Deployed Engineer - UAE", "software"),
    ("BIE Engineer", "bi"),  # Amazon's Business Intelligence Engineer
    ("Sales Analyst eCommerce - UAE & Oman", "analyst"),
    ("Biostatistician-Clinical Trials Unit Section", "data_science"),
    ("Trans Topology Data Analyst, Supply Chain Transportation Planning", "data_analyst"),
    ("QA Engineer", "software"),
    ("Junior Test Automation Engineer", "software"),
    ("Early Talent Programme 2027", "graduate"),
    # second week, November 2026
    ("Odoo Developer", "software"),
    ("Data Quality Analyst", "data_analyst"),
    ("Associate Analyst, Business Administration- Launch Program 2027", "analyst"),
    ("Finance Data Analyst", "data_analyst"),
    # internships are out, graduate programmes and trainee roles stay; the first level stays
    ("Graduate Programme - Data & Technology", "data_analyst"),
    ("Early Career Trainee, Commercial Enablement", "graduate"),
    ("Software Engineer I", "software"),
    ("Software Engineer l - Backend", "software"),  # a lower-case L typed for the numeral I
    ("Junior Full Stack Developer [L1]", "software"),
    ("IT Support Engineer L1/L2", "it"),  # covers the first level
    ("International Data Analyst", "data_analyst"),  # "intern" inside another word
    ("Claims Data Analyst", "data_analyst"),  # insurance, but a data role
    # 16 November 2026, the wider net: customer service and call centre, collections, admin; on
    # 18 November without sales, and with operations and logistics, and accounts receivable and
    # payable; on 30 November without HR. Real titles from the UAE's employer sites and from Indeed.
    ("Customer Service Agent", "customer"),
    ("Call Center Agent – Arabic Speaker", "customer"),
    ("Contact Centre Agent - Tamooha", "customer"),
    ("Customer Care Officer", "customer"),
    ("Customer Service Advisor - instashop", "customer"),
    ("Customer Service Executive.Operations.Aster Pharmacies Group LLC", "customer"),  # a pharmacy's desk
    ("Patient Access Representative - Arabic Speaker", "customer"),
    ("Officer- Patient Experience", "customer"),
    ("Customer Experience Officer", "customer"),  # "experience" names the work, it is not asked for
    ("Reservation Agent", "customer"),
    ("Patient Relationship Executive", "customer"),  # a clinic's patient desk, not a bank's salesperson
    ("Passenger Service Agent", "customer"),
    ("Teller", "customer"),
    ("Collection Officer", "collections"),
    ("Collections Officer - Credit Cards", "collections"),  # a finance word does not hide it
    ("Debt Collector", "collections"),
    ("Officer - Collections", "collections"),
    ("Billing and Revenue Recovery Officer-Billing and Recoveries", "collections"),
    ("Accounts Receivable Administrator", "collections"),
    ("Accounts Payable Clerk", "collections"),
    ("Billing Executive", "collections"),
    ("Retail Finance/Reconciliation Officer", "collections"),
    ("Logistics Coordinator", "operations"),
    ("Logistics/ Procurement Coordinator", "operations"),
    ("Procurement Assistant", "operations"),
    ("Inventory Controller", "operations"),
    ("Inbound Customs Officer – UAE & KSA", "operations"),
    ("Demand & Supply Planner | Retail | ACE Hardware", "operations"),
    ("Resource Planning Specialist, dnata Cargo", "operations"),
    ("Ecommerce Fulfillment Officer | Retail | ACE Hardware", "operations"),
    ("E-commerce Marketplace Operations Assistant", "operations"),
    ("Onboarding Specialist, Hub Delivery", "operations"),
    ("Vendor Registration Specialist", "operations"),
    ("Content Moderator - Arabic", "operations"),
    ("Trust & Safety Specialist", "operations"),  # not the "safety" of an HSE role
    ("Account Opening Officer", "operations"),
    ("Operation Administrator", "operations"),
    ("Admin Assistant", "admin"),
    ("Administrative Assistant-Support Services", "admin"),
    ("Office Administrator", "admin"),
    ("Data Entry Operator", "admin"),
    ("Document Controller", "admin"),
    ("Medical Records Assistant", "admin"),
    ("Logistics Coordinator & Executive Assistant", "operations"),
    ("Customs Clearance Coordinator | Al-Futtaim Automotive | Group Supply Chain", "operations"),
    ("Operations Officer - Transfer Unit", "operations"),
    ("Officer, Payment Operations.Cent Ops - PDCS Centralized.", "operations"),
    ("Receptionist / Office Secretary – Real Estate", "admin"),  # works for an agency, sells nothing
    ("Arada | Leasing Coordinator, Sharjah", "admin"),
    # an analyst, an engineer and a support desk stay in the data and tech lanes
    ("Client Services Analyst", "analyst"),
    ("IT Administrative Analyst", "analyst"),
    ("Customer Support Engineer", "it"),
    ("Associate IT Customer Support", "it"),
    ("Technical Support Agent", "it"),
    ("Project Coordinator", "business"),
    ("Trust & Safety Analyst", "analyst"),
    # a data or tech role about sales stays in the data and tech lanes
    ("Sales Operations Analyst", "business"),
    ("Account Solution Engineer", "software"),
    ("Salesforce Developer", "software"),
]

DROP = [
    "Sr. Manager Data Science (Dark Stores Intelligence)",
    "Graduate - Mechanical Engineering إماراتيين (خلاصة القيد)",
    "Quantity Surveyor",
    "Junior UI/UX Designer Intern",
    "Assistant, Associate, or Full Professor in Artificial Intelligence/Machine Learning",
    "Head of Data & AI",
    "Release Manager",
    "AI Architect",
    "MENA Fixed Income Sales - Vice President",
    "Senior Data Analyst",
    "Lead Data Engineer",
    "Cyber Security Analyst",
    "Credit Risk Analyst",
    "Frontend Developer",
    "Inspector - Mechanical",
    "Associate Director, Data Strategy",
    "Graduate Trainee - Finance",
    # first live runs, November 2026
    "Graduate Trainee – Internal Shariah Control (UAEN)",
    "GPU/AI  Global Sales - Customer Acquisition",
    "Merchant Acquisition Intern",
    "Animator Intern",
    "Product Specialist, Oncology",
    "Principle Fiat Product Specialist",
    "Deputy CTO (AI Agents, TypeScript, Kafka, Kubernetes)",
    "Engineer - NOC & Permits (AUH)",
    "Applied Behavioural Analyst",
    "Applied Behavioral Analyst (Sakina)",
    "Cost Analyst - Business Finance",
    "Financial Reporting specialist",
    "Freelance F&B Financial & Performance ANALYST",
    "Workplace Operations Analyst",
    "2027 Facilities Coordinator Intern",
    "2027 Operations Intern, FC Operations",
    "Graduate Area Manager",
    "Embedded Software Engineer II",
    "IAM Business Analyst (SailPoint)",
    "Intern-People and Organization",
    "Watani Business Enablement Solutions Graduate Programme",  # PwC's UAE-nationals programme
    "Marketing Associate - Maseeraty Graduate Program, UAE",
    # second week, November 2026: rows that got through
    "Trainee Optometrist. Operations. Grand Optics Ajman City Centre",
    "Data Recovery Hardware Engineer",
    "Odoo & Email Marketing Specialist",
    "Officer, Lab Technical Support",
    "Middle Distillates Analyst (Gasoil, Jet and ULSD) (8E87445)",
    "Dubai Holding Entertainment: Technology & Data Talent Pool",
    "Engineering & Technical Services Open Day| Tuesday, 10 November | 10AM",
    "Executive Risk Management - National Talent - Fresh Graduate role",  # Emirati programme
    "Senior Operations Associate - Shops",
    "Commercial Finance Analyst",
    "Analyst – Portfolio Management",
    "Quality Control Analyst",
    "Automation Engineer, Reliability Maintenance Engineering",  # warehouse machinery, not software
    "Software Development Engineer 3",  # a level, like "III"
    "Claims Associate Analyst",  # insurance claims handling
    "HR Analytics Trainer – UAE",  # teaches it
    "Graduate I&C Engineer",  # instrumentation and control
    # 14 November 2026: internships do not sponsor a visa; a second level is not a junior role
    "Software Engineering Intern",
    "Data Analyst - Intern",
    "Data Center Technician - 2027 Internship",
    "Global Markets Summer Internship 2027 - Product Management",
    "Summer Analyst, Dubai",
    "Data Analyst II",
    "Software Engineer ll - Backend",  # two lower-case L's typed for II
    "Software Development Engineer 2",
    "Full Stack Developer [L2]",
    "L2 Support Engineer",
    "Associate Data Scientist II",
    # 16 November 2026, the wider net. Roles sold to large clients, ranks, and titles that ask for
    # experience are not a newcomer's:
    "Key Account Manager - Restaurants",
    "Enterprise Account Executive, Middle-East and Africa",
    "Strategic Account Manager 3",
    "Corporate Account Manager - Deliveroo for Work",
    "Account Manager II - Shops",
    "Senior Account Manager",
    "Relationship Manager - Priority Banking",
    "Customer Success Manager",
    "TELESALES SUPERVISOR",
    "Team Leader - Call Center",
    "Senior Customer Service Agent",
    "Experienced Telesales Executive",
    "Patient Relationship Executive - ( Healthcare Experience )",
    "Collection Officer - Bank Experience Must",
    # 18 November 2026: no selling roles in the wider net, whatever they are called
    "Account Manager",
    "Account Manager I",
    "SMB Account Manager - Dubai",
    "Account Manager - Arabic Speaker / Malayalam Speaker",
    "Sales Executive",
    "Sales Executive (No Experience Required)",
    "Banking Sales Executive - Walk In Interview",
    "Sales Coordinator (Instrumentation)",
    "Business Development Representative",
    "Junior Business Development Representative (Graduate/Early Careers)",
    "Relationship Officer - Branches",
    "Customer Relationship Officer",  # a bank branch's, with sales targets
    "Assistant Relationship Manager",
    "Associate Relationship Manager - Wealth Coverage",
    "Islamic Finance Executive-Auto Finance (Outsource Role)",
    "Retail Banking Executive - Personal Loans",
    "Personal Banking Advisor",
    "Mortgage Advisor",
    "Merchant Acquisition Specialist",
    "Tele sales agent- Arabic",
    "Telecaller / Tele Sales Executive",
    "Healthcare Telesales Executive – Lead Qualification",
    "Lead Generation Executive",
    "Customer Service/Sales Representative",
    "Call Centre & Sales Executive",
    "Receptionist cum Sales Executive",
    "Sales & Operations Executive",
    "Junior Business Development Operations Executive- Arabic Speaker",
    "Partnerships Executive",
    "Commercial Executive",
    "Presales Consultant",
    "After-Sales Service Advisor",
    "Customer Retention Executive",
    "Travel Consultant",
    "Real Estate Agent",
    "Insurance Advisor",
    "Tableau Account Executive - Middle East",
    "AI Sales Executive",
    "Data Center Sales Executive",
    "Junior Sales Analyst - Inside Sales",
    "Recruitment Consultant",  # an agency's: it sells candidates
    "Payroll Assistant",
    # 30 November 2026: HR work asks for HR experience, whatever the level
    "HR Assistant",
    "Admin cum HR Assistant",
    "HR Coordinator",
    "Human Resources Officer",
    "Recruitment Coordinator",
    "Talent Acquisition Coordinator",
    "People Operations Associate",
    "Training Coordinator",
    "EHS Coordinator - Emirati Talent",  # environment, health and safety, like HSE
    "Admin Assistant (6 months)",  # a contract of a few months: no visa comes with it
    "Data Entry Clerk - 12-month contract",
    "Consultant Content Collector",
    "Security Operations Coordinator",
    # another language than English or Arabic
    "Customer Service Agent - Russian Speaker",
    "Business Development Representative (German-Speaking)",
    "Sales Executive - Inside Sales - Property (Hindi/Urdu Speakers)",
    "Sales Executive - Russian and Arabic Speaker",
    "Business Analyst (Russian Language)",
    # the shop floor, field work, short contracts, remote roles, errand jobs
    "Sales Associate",
    "Showroom Sales Executive",
    "Sales Executive (Male/Female) – Perfume Shop",
    "Customer Experience Executive - Dubai Mall",
    "Sales Executive (OUTDOOR)",
    "Field Collection Officer",
    "Customer Service Representative (Part Time)",
    "Trade Finance Operations Officer (Maternity Cover)",
    "Remote Guest Services Assistant",
    "Office Assistant / Office Boy",
    "CALL CENTER CUM OFFICE BOY",
    "Sales Executive - Real Estate",
    # a coordinator or assistant of a specialist field
    "Radiology Coordinator -General Radiology",
    "Building Information Modelling Coordinator (STMC)",
    "Security Coordinator (Technology & Projects)",
    "Female Arabic social media coordinator",
    "Marketing Coordinator - Construction",
    "Patient Care Assistant",
    "Service Advisor",  # a car workshop's
    "Specialist, Customer Experience (Design)",
    "Aftersales Executive - Linde | Al-Futtaim Automotive | FAMCO | Dubai",
    "Sales Engineer",
    "Company Secretary",
    "Receptionist",
    "Front Office Executive",
    "Customer Service Intern",
    # not vacancies
    "Personal Banking Advisor (For Future Openings)",
    "Walk-in Interview - Data Analyst",
]


def kept(title):
    family, _ = classify(title)
    return family is not None and seniority(title) != "senior" and nationals(title, "") != "only"


def main():
    bad = []
    for title, family in KEEP:
        got, _ = classify(title)
        if got != family or not kept(title):
            bad.append("KEEP %-60s family=%s seniority=%s nat=%s" % (
                title, got, seniority(title), nationals(title, "")))
    for title in DROP:
        if kept(title):
            bad.append("DROP %-60s family=%s seniority=%s" % (title, classify(title)[0], seniority(title)))

    assert nationals("Associate Product Specialist (UAE National Preferred)", "") == "preferred"
    assert nationals("Data Analyst", "This role is open to UAE Nationals only.") == "only"
    assert nationals("Data Analyst", "We support Emiratisation across the bank.") is None
    assert min_years("Requirements: 5+ years of experience in analytics") == 5
    assert min_years("0-2 years of experience with SQL") == 0
    assert min_years("3-5 years experience in a similar role") == 3
    assert min_years("For over 20 years we have served clients; experience a great culture") is None
    assert is_uae("Dubai, Dubai, AE") and is_uae("Abu Dhabi, United Arab Emirates")
    assert not is_uae("Riyadh, Saudi Arabia")

    # nationals-only roles that the first live runs let through
    assert nationals("Graduate Trainee (UAEN)", "") == "only"
    assert nationals("Officer, Treasury Operations (Emiritization)", "") == "only"
    assert nationals("Associate Technical Support Engineer",
                     "Role : Associate Technical Support Engineer ( UAE National ) Location : Abu Dhabi") == "only"
    assert nationals("Management Trainee Program 2025-2026",
                     "Are you an ambitious UAE National with a minimum GPA of 3.7?") == "only"
    assert nationals("AI Graduate Programme", "This programme is central to our mission: developing UAE "
                     "National talent into the next generation of tech leaders.") == "only"
    assert nationals("Senior Specialist - New Business Enablement",
                     "Senior Specialist - New Business Enablement (For UAEN applicants) Embark on a journey") == "only"
    assert nationals("Management Trainee Program 2025-2026", "a structured development initiative aimed at "
                     "preparing UAE Nationals for critical middle management roles") == "only"
    assert nationals("Management Trainee Program", "Requirements: UAE National with a Family Book") == "only"
    assert nationals("Product Management Intern, Summer 2027 – Dubai, UAE (UAE Nationals Preferred)",
                     "") == "preferred"
    assert nationals("Data Analyst", "We welcome UAE nationals and expatriates alike.") is None
    # titles naming another country although the listing says Dubai
    assert elsewhere("IAM Business Analyst (SailPoint) - Riyadh, KSA") and elsewhere("Data Analyst - Doha")
    assert not elsewhere("Sales Analyst eCommerce - UAE & Oman") and not elsewhere("Data Analyst")
    assert not elsewhere("Junior Research Scientist (Computer Science) – Lab of Dr. Riyadh A.")  # a first name
    # date shapes from the newer job systems (Avature list, RSS feeds)
    assert parse_date("09-Oct-2026") == date(2026, 10, 9)
    assert parse_date("Mon, 02 Nov 2026 12:05:49 +0400") == date(2026, 11, 2)
    # one job, one key: real pairs that showed up twice in early November 2026
    same_job = [
        (("Etihad", "Data Analyst – Databricks AI/BI & FinOps"),
         ("Etihad Airways", "Databricks Data Analyst – AI/BI & FinOps")),
        (("Amazon", "Trans Topology Data Analyst"), ("Amazon.com", "Trans Topology Data Analyst")),
        (("ADIB", "HR Data Analyst"), ("ADIB - Abu Dhabi Islamic Bank", "HR Data Analyst")),
        (("Buro Happold", "Graduate Analyst - Advisory"),
         ("Buro Happold Engineer India Private Limited", "Graduate Analyst - Advisory")),
        (("Aventus", "Metadata & Data Catalog Consultant (Informatica)"),
         ("Aventus Global Talent", "Metadata & Data Catalog Consultant (Informatica)")),
        (("Cognita Schools", "Business Analyst, CRM (12-Month Fixed-Term Contract)"),
         ("COGNITA SCHOOLS", "CRM Business Analyst (12-Month Fixed-Term Contract)")),
        (("Referment", "Middle Distillates Analyst (Gasoil, Jet and ULSD) (5AD7)"),
         ("Referment", "Middle Distillates Analyst (Gasoil, Jet and ULSD) (8E87)")),
        (("Halian | Managed Services", "Data Scientist (m/f/d)"), ("Halian", "Data Scientist")),
        # one employer under several names: its own site names the brand, the job sites the group
        (("dnata Cargo", "Data Analyst, dnata Cargo"), ("The Emirates Group", "Data Analyst, dnata Cargo")),
        (("dnata", "Data Analyst, dnata Cargo"), ("Emirates", "Data Analyst, dnata Cargo")),
        (("ADNOC", "Specialist, Logistics (Performance & Reporting)"),
         ("ADNOC Logistics & Services", "Specialist, Logistics (Performance & Reporting)")),
        (("talabat", "Software Engineer l - Backend"), ("Delivery Hero", "Software Engineer l - Backend")),
        # 14 November 2026: shown twice in the list
        (("Turner & Townsend Pty Limited", "Consultant – AI Analyst"), ("Turner & Townsend", "Consultant – AI Analyst")),
        (("Abu Dhabi ports", "Analyst - Report"), ("AD Ports Group", "Analyst - Report")),
    ]
    for a, b in same_job:
        assert job_key(*a) == job_key(*b), (a, b)
    different_jobs = [
        (("Emirates", "Data Analyst"), ("Emirates NBD", "Data Analyst")),
        (("Amazon", "Data Analyst"), ("Amazon Web Services", "Data Analyst")),
        (("Acme", "Software Engineer I"), ("Acme", "Software Engineer II")),
        (("New York University Abu Dhabi", "Junior Research Scientist in the Center for Interdisciplinary Data Science"),
         ("New York University Abu Dhabi", "Research Engineer in the Center for Interdisciplinary Data Science")),
    ]
    for a, b in different_jobs:
        assert job_key(*a) != job_key(*b), (a, b)
    # one employer, two spellings: dedupe on the same key
    assert norm_company("Masdar (Abu Dhabi Future Energy Company)") == norm_company("Masdar") == "masdar"
    assert norm_company("Halian | Managed Services, Recruitment") == "halian"
    assert norm_company("Bayut | dubizzle") == "dubizzle"
    # the words behind a description-level rejection, kept so that it can be checked by eye
    assert "open to UAE Nationals only" in evidence(
        "Data Analyst", "A great team. This role is open to UAE Nationals only. Apply today.", "nationals-only")
    assert evidence("Graduate Trainee (UAEN)", "", "nationals-only") == "Graduate Trainee (UAEN)"
    assert "6 years of experience" in evidence("Data Analyst", "Minimum 6 years of experience in banking", "3+ years")
    assert "cannot offer visa sponsorship" in evidence(
        "Data Analyst", "Please note we cannot offer visa sponsorship for this role.", "no-sponsorship")
    assert evidence("Data Analyst", "", "3+ years") == ""  # facts from the cache: no words at hand
    # "associate" alone no longer rescues a senior title; other junior words still do
    assert seniority("Senior Operations Associate - Shops") == "senior"
    assert seniority("Associate Analyst") == "junior" and seniority("Senior Graduate Programme Associate") == "junior"
    assert nationals("Engineering Positions (National Talent)", "") == "only"
    # Workday location codes count as the UAE
    assert is_uae("AE-DUBAI-TECHNO PARK") and is_uae("AE-ABU DHABI-AL GHAITH HOLDING TOWER, AIRPORT ROAD")
    assert not is_uae("MACAE-BRAZIL")
    # agencies and unnamed posters are flagged
    assert is_agency("Halian | Managed Services, Recruitment Agency") and is_agency("Confidential Careers")
    assert is_agency("Alliance Recruitment Agency") and is_agency("Madison Pearl") and is_agency("Aventus Global Talent")
    assert not is_agency("Emirates NBD") and not is_agency("Dubai Holding") and not is_agency("Deloitte Consulting")

    if bad:
        print("\n".join(bad))
        raise SystemExit("%d filter cases failed" % len(bad))
    assert seniority("Software Development Engineer 3") == "senior" and seniority("Data Analyst II") == "senior"
    assert seniority("Graduate Engineer II") == "junior" and seniority("L1 Technical Support Engineer") == "unspecified"
    assert classify("Data Analyst - Intern") == (None, "internship")
    assert classify("Data Analyst 2027 Graduate Programme")[0] == "data_analyst"  # a year, not a level
    # the years a posting asks for: its first stated requirement, not its smallest number
    assert min_years("6-8 years of experience in a data supported organisation including at least 2 years "
                     "in positions of increasing responsibility") == 6
    assert min_years("5+ years of total experience in IT including 2+ years as a Product Owner") == 5
    assert min_years("2+ years of experience with data at scale. 1+ years of experience with Python.") == 2
    assert min_years("A minimum of 2 to 4 years of experience in data analysis") == 2
    assert min_years("5 to 10 or more years of experience in DevOps") == 5
    assert min_years("an innovator with over 100 years of healthcare industry experience") is None
    assert min_years("1.5 years of experience would help") is None
    assert min_years("Up to 2 years of professional experience. Graduated within the last 2 years.") is None
    assert "6-8 years" in evidence("Data Analyst", "Degree. 6-8 years of experience including at least 2 years "
                                   "in management.", "3+ years")
    # wording that welcomes a newcomer, and the same words in a sentence that says the opposite
    for text in ("Fresh graduates are welcome to apply.", "0-2 years (Fresh Graduate). Project exposure in IT.",
                 "This is an entry-level position in our analytics team.", "Freshers can apply.",
                 "No prior experience required; training is provided.",
                 "Recent graduates with a passion for data are encouraged."):
        assert fresh_ok(text), text
    for text in ("Experienced candidates only. Freshers please excuse.",
                 "This is not an entry-level role and needs 5 years of experience.",
                 "Fresh graduates will not be considered for this position.",
                 "We need a data analyst with strong SQL.", "We serve fresh food daily and need an analyst."):
        assert not fresh_ok(text), text
    # a programme "for UAE National students" is a nationals programme; "for UAE nationals and expats" is not
    assert nationals("Discover Emirates Group Internship Programme", "Discover is our internship programme "
                     "for UAE National students and fresh graduates.") == "only"
    assert nationals("Graduate Programme", "A graduate programme for UAE nationals and expatriates alike.") is None
    # a ceiling is not a requirement
    assert min_years("Experience: Up to 7 Years. Mandatory skills: strong Java") is None
    assert min_years("Less than 2 years of experience is fine. Minimum 1 year of experience with SQL.") == 1
    assert min_years("Requirements: 5+ years of experience in analytics") == 5
    # recruiters and job platforms seen in the second week
    assert is_agency("Jobgether") and is_agency("Kingston Stanley") and is_agency("Salt")
    assert not is_agency("Kraken") and not is_agency("Salt Bae Restaurants") and not is_agency("Emirates Group")
    # the wider net: why a title is out
    for title, why in (("Enterprise Account Executive", "sales"),
                       ("Account Manager", "sales"),
                       ("Customer Service & Sales Executive", "sales"),
                       ("AI Sales Executive", "sales"),
                       ("Lead Generation Executive", "sales"),
                       ("Collection Officer - Bank Experience Must", "experienced-role"),
                       ("Customer Service Agent - Russian Speaker", "other-language"),
                       ("Sales Executive - Real Estate", "sales"),
                       ("Radiology Coordinator -General Radiology", "excluded-title"),
                       ("Customer Service Intern", "internship")):
        assert classify(title) == (None, why), (title, classify(title))
    # a title that states its years is left to the years rule, which reads titles too (run.prefilter)
    assert classify("Customer Service Agent (5 Years UAE Experience)")[0] == "customer"
    assert min_years("Customer Service Agent (5 Years UAE Experience)") == 5
    assert classify("Administration Assistant (1 Year Experience)")[0] == "admin"
    assert not other_language("Sales Executive - Russian or Arabic Speaker")
    assert other_language("Agent - Arabic and Russian speaker") and other_language("Fluent in Mandarin - Sales Executive")
    assert not other_language("Call Center Agent - Arabic Speaker") and not other_language("Polish Team Lead")
    assert seniority("Lead Data Engineer") == "senior" and seniority("Customer Success Manager") == "senior"
    for lane in ("customer", "collections", "operations", "admin"):
        assert track_of(lane) == "wide", lane
    assert track_of("sales") == track_of("hr") == "core"  # no such lanes any more
    assert classify("HR Assistant") == (None, "hr") and classify("HR Coordinator") == (None, "hr")
    assert classify("HR Data Analyst")[0] == "data_analyst"  # a data role about HR stays
    assert track_of("data_analyst") == track_of("graduate") == track_of("it") == "core"
    for name in ("Joblet-AI", "Jobgether", "Stylo", "TALENTMATE", "PulseMediaNL"):
        assert REPOSTER_RE.search(name), name
    for name in ("HireAlpha", "KILONEWTONS", "Tech Spectrum AI Solutions"):
        assert is_agency(name), name
    # a title that asks for the candidate's own visa sponsors none (run.prefilter drops it)
    for title in ("Jr Associate Data Entry - Mandatory: Own Visa - Dubai Production City (6months contract)",
                  "Admin Assistant (Family Visa Holders)", "Data Analyst (Own Visa)"):
        assert TITLE_NO_VISA_RE.search(title), title
    for title in ("Customer Service Agent - Visit Visa Holders Can Apply", "Visa Processing Assistant"):
        assert not TITLE_NO_VISA_RE.search(title), title
    assert classify("Data Scientist AI - 36 Months")[0] == "data_science"  # a data role's contract stays
    for name in ("Careem", "Stylo Fashion LLC"):
        assert not REPOSTER_RE.search(name), name
    # 13 December 2026: ads for one gender, selling under a service title, other engineering trades
    for title, desc in (("Customer Service Executive (Female)", ""), ("FEMALE OFFICE ADMINISTRATOR/COORDINATOR", ""),
                        ("Administration/ Document Controller-Female", ""), ("Receptionist - Ladies Only", ""),
                        ("Office Admin", "**WE ARE HIRING – FEMALE OFFICE ASSISTANT** **Location:** Jebel Ali"),
                        ("Treatment Coordinator", "We are hiring a Female Treatment Coordinator to join our clinic."),
                        ("Admin Assistant", "x" * 900 + " **Gender:** Female **Visa:** provided"),
                        ("Admin Assistant", "x" * 900 + " Female candidates preferred.")):
        assert gender_restricted(title, desc), (title, desc[-60:])
    for title, desc in (("Office Assistant", "Office Assistant **(Male or Female)** to support daily office work"),
                        ("Admin Assistant (Male)", "Responsibilities as an Admin Assistant"),
                        ("Customer Service Agent", "Join our team. Training is provided."),
                        ("Data Analyst", "x" * 900 + " We encourage female engineers to apply."),
                        ("Admin Assistant", "Gender: Male or Female. Join us.")):
        assert not gender_restricted(title, desc), (title, desc[-60:])
    for desc in ("Telesales Representative – Job Description", "handle both inbound and outbound sales calls",
                 "a confident Customer Service & Telesales Executive", "support the sales and business development of our ERP",
                 "You will make cold calls to new leads", "meet monthly sales targets"):
        assert selling_role(desc), desc
    for desc in ("Answer customers' calls and emails. Training is provided.", "x" * 700 + " telesales",
                 "Support our Business Development Manager with diaries and travel",
                 "Handle after-sales service requests from customers"):
        assert not selling_role(desc), desc[-60:]
    for title, desc in (("PLC/SCADA Automation Engineer", ""), ("Junior ELV / Home Automation Engineer", ""),
                        ("MEP Project Coordinator", ""), ("Project Coordinator (Civil)", ""),
                        ("Interior Fit-Out Project Coordinator & EA", ""), ("QS cum project coordinator for Interior Fitout", ""),
                        ("Inspection Reporting Engineer", "turn findings from our inspection teams into finished facade reports"),
                        ("Automation Engineer", "Assist in PLC programming, SCADA configuration and smart metering"),
                        ("System Engineer", "a leading global provider of industrial automation and test solutions"),
                        ("Project Coordinator", "Project Coordinator – Fit-Out / Acoustic Works")):
        assert other_discipline(title, desc), (title, desc)
    for title, desc in (("IT Support Engineer", "We deliver interior fit-out projects and annual maintenance"),
                        ("IT Technician", "on-site IT infrastructure, ELV installations, structured cabling"),
                        ("Automation Engineer", "Build RPA workflows in UiPath and Python"),
                        ("Data Analyst", "dashboards for our MEP division"), ("Project Coordinator", "Coordinate software releases"),
                        ("Business Analyst", "x" * 700 + " civil works")):
        assert not other_discipline(title, desc), (title, desc[-60:])
    # years: counted from a programme, an "up to" that is no ceiling, and the top of a range
    assert min_years("progress to a General Manager role within 5 to 8 years of programme completion.") is None
    assert min_years("Complete the rotation; 2 years after graduation you lead a team. No experience needed.") is None
    assert min_years("Business Analyst / Product Owner with up to 10 years of experience bridging strategy") == 10
    assert min_years("up to 2 years of experience") is None and min_years("within 3 years of experience in sales") is None
    assert years_top("1 to 3 years of UAE experience as a Site Engineer") == 3 and years_top("1 year of experience") is None
    assert years_top("0-2 years of experience") == 2 and years_top("no number here") is None
    assert newcomer_years(1, None) and newcomer_years(0, 2) and newcomer_years(1, 2)
    assert not newcomer_years(1, 3) and not newcomer_years(2, None) and not newcomer_years(None, None)
    # named employers: the config's own, and never an agency
    cfg = {"oracle": [{"name": "ADIB"}], "boards": [{"ats": "greenhouse", "token": "careem", "name": "Careem"}],
           "known_employers": ["Emirates NBD", "Majid Al Futtaim"], "amazon": True}
    known = employer_names(cfg)
    for name, source_type in (("ADIB - Abu Dhabi Islamic Bank", "indeed"), ("Emirates NBD Bank PJSC", "indeed"),
                              ("Amazon.com", "linkedin"), ("Majid Al Futtaim", "indeed"), ("Tiny Co", "employer"),
                              ("Tiny Startup", "ats")):
        assert named_employer({"employer": name, "source_type": source_type}, known), name
    for name, source_type in (("Creek Trading LLC", "indeed"), ("Emirates Trading Est", "indeed"),
                              ("Careem Recruitment Services", "indeed"), ("", "linkedin")):
        assert not named_employer({"employer": name, "source_type": source_type}, known), name
    # ranking: a graduate programme above an ordinary data role, a graduate title above the same lane
    # without one, a named employer above another in the wider net, an unread row below a read one
    def rank(title, family, seniority_="unspecified", **kw):
        return score(dict({"title": title, "family": family, "seniority": seniority_, "flags": []}, **kw))
    assert rank("Graduate Programme 2027", "graduate", "junior") > rank("Junior Data Analyst", "data_analyst", "junior")
    assert rank("Graduate Data Analyst", "data_analyst", "junior") > rank("Junior Data Analyst", "data_analyst", "junior")
    assert rank("Junior Data Analyst", "data_analyst", "junior") > rank("Data Analyst", "data_analyst")
    assert rank("Customer Service Agent", "customer", named_employer=True) == rank("Customer Service Agent", "customer") + 1.0
    assert rank("Data Analyst", "data_analyst", named_employer=True) == rank("Data Analyst", "data_analyst")
    assert rank("Data Analyst", "data_analyst", flags=["unverified"]) == rank("Data Analyst", "data_analyst") - 1.5
    # 13 December 2026, after the review of the day's changes
    # years: an experience requirement after a programme word still counts; a programme timeline does not
    for text in ("Become a manager in 5–8 years of programme completion Gain hands-on experience in operations.",
                 "Gain experience over 3 years of the programme.", "Move to a full role 1 year after completing the programme.",
                 "Rotations end 2 years after graduating.", "No experience needed. 2 years after graduation you rotate."):
        assert min_years(text) is None, (text, min_years(text))
    assert min_years("Minimum 2 years of graduate experience in finance") == 2
    for text, years in (("3+ years of programming experience in Python or Java", 3),
                        ("Minimum 3 years of programming experience with C#", 3),
                        ("5+ years of program management experience", 5),
                        ("2-4 years of training experience", 2),
                        ("Experience: Minimum 3 years after graduation", 3),
                        ("Required experience: 3 years from graduation", 3),
                        ("Minimum 1 year of training experience in customer service", 1),
                        ("Prepares graduates for a General Manager role within 5 to 8 years of programme "
                         "completion. Experience in hospitality helps.", None)):
        assert min_years(text) == years, (text, min_years(text), years)
    # gender: encouragement and company make-up ask for nobody
    for text in ("We strongly encourage female candidates and UAE nationals to apply.",
                 "Fresh graduates are welcome. Egyptian female candidates are particularly encouraged.",
                 "45% of our workforce is female and we are growing fast.",
                 "Gender: Any. Female returners are welcome too.",
                 "A female-led fintech is hiring a junior data analyst."):
        assert not gender_restricted("Customer Service Agent", text), text
    assert gender_restricted("Customer Service Agent", "We are hiring a Female Office Coordinator for our clinic.")
    assert gender_restricted("Female Receptionist", "")
    # only the female word's own clause can say it asks for nobody
    for title, text in (("Female Admin Assistant (Freshers are welcome)", ""),
                        ("Receptionist", "We need a female receptionist to welcome guests at our clinic."),
                        ("Receptionist", "Female receptionist for a newly founded dental clinic."),
                        ("Customer Service Executive (Female) - Ladies Club", ""),
                        ("Female Receptionist - Ladies Club", ""),
                        ("Front Desk", "Female front desk officer, 0% commission, fixed salary."),
                        ("Admin Assistant", "Female Returners Programme: admin assistants.")):
        assert gender_restricted(title, text), (title, text)
    assert evidence("Sales Coordinator", "Fresh graduates welcome. We encourage female applicants. " + "x" * 150 +
                    " Gender: Female only.", "gender-restricted").endswith("Gender: Female only.")
    # selling: reassurance and sales support are not selling
    for text in ("No sales targets: you answer our customers' calls and emails.",
                 "This is not a telesales role.", "No cold calling, only inbound service calls.",
                 "Supporting sales administration: quotations, filing, data entry.",
                 "Support sales and operations teams with order processing."):
        assert not selling_role(text), text
    for text in ("Outbound sales calls to new customers every day.", "Meet monthly sales targets.",
                 "No experience, telesales agents needed for our call centre.",
                 "No experience? No problem! Telesales agents needed.",
                 "Non-commission telesales role with a fixed salary."):
        assert selling_role(text), text
    for text in ("You will not be cold calling anyone.", "A non-telesales role: inbound service only.",
                 "There are no outbound sales in this role."):
        assert not selling_role(text), text
    assert "sales targets" in evidence("Customer Service Agent", "No cold calling required. " + "x" * 120 +
                                       " Meet monthly sales targets.", "sales")
    # trades: a sector a data or IT role serves is not a trade; a trade title still is
    for title, text in (("Data Analyst - Civil Aviation", ""), ("IT Support Officer - Civil Defence", ""),
                        ("IT Help Desk Technician - MEP Company", ""),
                        ("Graduate Development Programme", "We take graduates in Civil, Mechanical and Electrical "
                                                           "Engineering and Computer Science."),
                        ("Business Analyst", "Help us improve profit outcomes across the group."),
                        ("Business Analyst", "Join our website engineers to ship features."),
                        ("Business Analyst", "ADNOC Gas plc is hiring a business analyst."),
                        ("Product Owner", "A product owner for our fit-out marketplace app.")):
        assert not other_discipline(title, text), (title, text)
    for title, text in (("SCADA Developer", ""), ("PLC Programmer", ""), ("Project Coordinator - MEP", ""),
                        ("Automation Engineer", "PLC programming and SCADA screens for water plants."),
                        ("Project Coordinator", "Coordinate fit-out works on site."),
                        # bare "programmer" and QA are not plainly tech; ELV is a trade
                        ("CAD/CAM Draftsman/Programmer", "Shop drawings for joinery and CNC machines."),
                        ("QA Engineer - MEP", ""), ("Quality Assurance Engineer (MEP)", ""), ("QA Engineer (Civil)", ""),
                        ("BMS Programmer", ""), ("HVAC Controls Programmer", ""), ("ELV Network Engineer", ""),
                        ("ELV IT Engineer", ""),
                        # a graduate title is exempt only when the programme also names a tech discipline
                        ("Graduate Engineer", "Join our MEP contracting team. It is a great place to start."),
                        ("Graduate Piping Engineer", "AutoCAD and shop drawings for piping layouts."),
                        # PLC wording as automation ads use it
                        ("Automation Engineer", "PLC controlled automation of packing lines."),
                        ("Automation Engineer", "PLC-based control systems for factories."),
                        ("Systems Engineer", "PLC systems integration for utilities."),
                        ("Automation Engineer", "Programming of PLC and VFD panels.")):
        assert other_discipline(title, text), (title, text)
    for title, text in (("QA Automation Engineer", "Selenium tests for our fit-out marketplace."),
                        ("Graduate Trainee", "We hire graduates in IT, Civil and Mechanical Engineering.")):
        assert not other_discipline(title, text), (title, text)
    # named employers: a firm that only shares a place word with a configured name is not one
    cfg = {"avature": [{"name": "Dubai Holding"}], "emirates_group": True, "known_employers": ["Etihad Airways"]}
    known = employer_names(cfg)
    for employer, named in (("Dubai Holding", True), ("Emirates", True), ("The Emirates Group", True),
                            ("Dubai Global Services LLC", False), ("Emirates Tech Services FZ LLC", False),
                            ("Etihad", True), ("Emirates Airline", True), ("Emirates Engineering", True),
                            ("Emirates - Dubai", True), ("Dubai Holding - Careers", True)):
        assert named_employer({"employer": employer, "source_type": "indeed"}, known) is named, employer
    print("all %d filter cases pass" % (len(KEEP) + len(DROP) + 121 + 65 + 33 + 41))


if __name__ == "__main__":
    main()
