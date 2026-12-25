"""Shared helpers: dates, text cleaning, classification, filters, scoring, dedupe keys.

What depends on the country (its places, its words, the rules that do not apply there) comes from
engine/country.py as HERE; the rules themselves are here and are the same for every country."""
import hashlib
import html
import math
import re
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from .country import ACTIVE as HERE

DUBAI = timezone(timedelta(hours=4))  # the reader's clock, whichever country is collected


def today_dubai():
    return datetime.now(DUBAI).date()


def clean(value):
    """Return a plain string for anything, treating None/NaN as empty."""
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return str(value).strip()


TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")


def strip_html(text):
    text = html.unescape(clean(text))
    text = html.unescape(text)  # Greenhouse double-escapes its HTML
    text = TAG_RE.sub(" ", text)
    return WS_RE.sub(" ", text).strip()


# ---------------------------------------------------------------- dates

MONTH_FORMATS = ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y", "%d-%b-%Y")


def parse_date(value):
    """Best-effort parse of the many date shapes job systems return."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)):
        if isinstance(value, float) and math.isnan(value):
            return None
        stamp = value / 1000 if value > 1e11 else value  # Lever uses milliseconds
        return datetime.fromtimestamp(stamp, tz=timezone.utc).date()
    s = clean(value)
    if not s:
        return None
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    for fmt in MONTH_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    try:
        return parsedate_to_datetime(s).date()  # RSS: "Mon, 02 Nov 2026 12:05:49 +0400"
    except (TypeError, ValueError, IndexError):
        pass
    return relative_posted(s)


def relative_posted(text):
    """Workday style 'Posted Today', 'Posted 3 Days Ago', 'Posted 30+ Days Ago'."""
    t = clean(text).lower()
    if not t:
        return None
    today = today_dubai()
    if "today" in t or "just posted" in t:
        return today
    if "yesterday" in t:
        return today - timedelta(days=1)
    m = re.search(r"(\d+)\+?\s*(day|week|month|hour)", t)
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    if unit == "hour":
        return today
    days = n * {"day": 1, "week": 7, "month": 30}[unit]
    return today - timedelta(days=days)


# ---------------------------------------------------------------- location

PLACE_RE, CITY_RE = HERE.place_re, HERE.city_re


def in_country(location):
    return bool(PLACE_RE.search(clean(location)))


def city_of(location):
    return HERE.city_of(clean(location))


# ---------------------------------------------------------------- classification

# HR work of any kind, which asks for HR experience: out of the wider net (decided 30 November 2026,
# after a week with an HR lane). A data role about HR stays in its data lane ("HR Data Analyst").
HR_RE = re.compile(
    r"\bhr\b|human resources?|\bpeople (operations|partner|coordinator|assistant|administrator|support|team)\b|"
    r"talent acquisition|recruit|payroll|personnel|onboarding (coordinator|administrator)|"
    r"learning (and|&) development|training coordinator",
    re.I,
)

# Order matters: the first family whose pattern matches the title wins.
FAMILIES = [
    ("data_science", "Data_Scientist",
     r"data scien|applied scien|research scien|decision scien|quantitative analy|statistic|predictive model"),
    ("ai_ml", "AI_Engineer",
     r"machine learning|\bml\b|mlops|\bai\b|a\.i\.|artificial intelligence|gen ?ai|generative|\bllms?\b|"
     r"\bnlp\b|natural language|computer vision|deep learning|prompt engineer|agentic|conversational|chatbot"),
    ("data_eng", "Data_Engineer",
     r"data engineer|analytics engineer|\betl\b|big data|data platform|data pipeline|data warehouse|"
     r"databricks|\bspark\b|data integration|dataops|data ops"),
    ("bi", "Data_Analyst",
     r"business intelligence|\bbi\b|\bbie\b|power ?bi|tableau|qlik|reporting|\bmis\b|dashboard|insights?\b|"
     r"visuali[sz]ation"),
    ("data_analyst", "Data_Analyst",
     r"data analy|analytics|data quality|data governance|data management|data specialist|data officer|"
     r"data steward|data associate|data operations|data coordinator|crm analy|marketing analy|"
     r"pricing analy|revenue analy|risk analy|fraud analy|performance analy|people analy|hr data|"
     r"workforce analy|supply chain analy|demand plan|planning analy|research analy|market research|"
     r"\bdata\b(?!\s*(cent(er|re)|entry))"),
    ("product", "Data_Analyst",
     r"product analy|product owner|associate product manager|\bapm\b|product associate|product specialist|"
     r"junior product manager|product management (intern|trainee|graduate)"),
    ("business", "Data_Analyst",
     r"business analy|operations analy|process analy|commercial analy|strategy analy|strategy associate|"
     r"transformation analy|business systems analy|functional analy|business operations|"
     r"operations associate|pmo analy|project coordinator|management associate|consulting analy"),
    ("software", "Backend_Engineer",
     r"software (engineer|developer|development)|backend|back[- ]end|python|django|fastapi|flask|"
     r"node\.?js|java developer|\.net developer|golang|api (developer|engineer)|integration (engineer|developer)|"
     r"platform engineer|cloud engineer|devops|site reliability|\bsre\b|full[- ]?stack|\bsde\b|programmer|"
     r"application developer|automation engineer|\brpa\b|solutions? engineer|"
     r"implementation (engineer|consultant|specialist)|technical consultant|erp (developer|consultant)|"
     r"odoo (developer|consultant|engineer|programmer|technical|functional)|"
     r"salesforce (developer|admin)|crm (developer|consultant)|systems? engineer|database (developer|admin)|"
     r"\bdba\b|sql developer|developer advocate|forward[- ]deployed|\bqa (engineer|analyst|automation)|"
     r"test (engineer|automation)|software tester|quality assurance (engineer|analyst)"),
    ("it", "IT",
     r"\bit (support|analyst|specialist|engineer|officer|technician|administrator|coordinator|executive|"
     r"associate|trainee|intern|operations|customer support|user support)|information technology|service desk|"
     r"help ?desk|desktop support|"
     r"support engineer|"
     r"technical support|application support|systems? analyst|systems? administrator|"
     r"network (engineer|administrator|support)|\bnoc\b|data cent(er|re)|infrastructure (engineer|analyst|support)|"
     r"end user (support|computing)"),
    # The wider net: office and phone roles outside data and tech that take newcomers. No selling roles
    # (SALES_RE). No CV variant is written for them yet, hence "General".
    ("collections", "General",
     r"collections? (officer|agent|executive|specialist|associate|analyst|representative|coordinator|advisor|"
     r"caller|controller|assistant|clerk|staff)|(debt|tele|phone|loan|card)[- ]?collect|"
     r"(?<!content )(?<!data )\bcollectors?\b|"
     r"recover(y|ies) (officer|agent|executive|specialist|associate)|"
     r"(officer|agent|executive|specialist|associate)[\s,.–-]+(collections?|recover(y|ies))\b|"
     r"credit control(ler)?|skip trac|"
     # accounts receivable and payable, billing: the back office of the same money
     r"accounts? (receivable|payable) (clerk|assistant|administrator|executive|officer|specialist|associate|"
     r"coordinator)|\b(ar|ap) (clerk|assistant|executive|officer|specialist)\b|"
     r"billing (executive|officer|assistant|coordinator|specialist|clerk|associate|administrator)|"
     r"accounts (assistant|clerk)|reconciliation (officer|executive|assistant|specialist)"),
    ("customer", "General",
     r"(customer|client|guest|patient|member|vip) (services?|support|care|relations?|success|servicing|happiness|"
     r"engagement|onboarding|access|retention|advisor|adviser|representative|agent|associate|officer|executive|"
     r"operations|coordinator)|"
     # "Customer Experience Officer" answers customers; "Specialist, Customer Experience (Design)" designs
     r"(customer|client|guest|patient) experience (agent|officer|executive|associate|representative|advisor|"
     r"adviser|coordinator|assistant|ambassador)|"
     r"(officer|executive|agent|associate|representative)[\s,.–-]+(customer|client|guest|patient) experience|"
     r"contact cent(er|re)|call cent(er|re)|\bcsr\b|"
     r"(service|support|chat|call|voice|phone|telephone|reservations?|booking|ticketing) "
     r"(agent|advisor|adviser|representative|operator|officer|executive)|"
     r"tele ?(banking|operator)|live chat|\bteller\b|service (officer|associate|executive|ambassador)|"
     r"passenger (service|services) (agent|officer|assistant)|check[- ]?in (agent|officer)|"
     r"airport services? (agent|officer)"),
    ("operations", "General",
     r"operations? (executive|officer|assistant|coordinator|support|specialist|associate|administrator|clerk)|"
     r"\b(officer|executive|associate|assistant|specialist)[\s,.–-]+(\w+ )?operations\b|"
     r"account opening|settlement (services )?(specialist|officer|executive)|"
     r"logistics (coordinator|executive|officer|assistant|associate|specialist|administrator|clerk)|"
     r"supply chain (coordinator|executive|officer|assistant|associate|specialist|administrator)|"
     r"(shipping|import|export|freight|customs|clearance|documentation) "
     r"(coordinator|executive|officer|assistant|clerk|associate)|"
     r"(procurement|purchasing|purchase) (assistant|executive|officer|coordinator|associate|specialist|"
     r"administrator|clerk)|"
     r"(inventory|stock) (controller|coordinator|executive|officer|assistant|associate|specialist|clerk|"
     r"administrator)|warehouse (coordinator|administrator|clerk|executive|officer)|"
     r"(demand|supply|production|inventory|logistics|transport|material|resource) "
     r"plann(er|ing (specialist|executive|coordinator|officer|assistant))|"
     r"fleet (coordinator|executive|officer|administrator)|dispatch (coordinator|executive|officer)|"
     r"order (management|processing|fulfil+ment) (agent|executive|officer|coordinator|specialist|associate)|"
     r"fulfil+ment (officer|coordinator|executive|associate|specialist)|"
     r"vendor (registration|management|onboarding) (specialist|officer|executive|coordinator|associate)|"
     r"onboarding (specialist|associate|executive|officer)|"
     r"e-?commerce (executive|coordinator|specialist|assistant|associate|officer|administrator|operations)|"
     r"marketplace (executive|coordinator|specialist|associate|operations)|"
     r"catalog(ue)? (executive|coordinator|specialist|associate|assistant|officer)|"
     r"listing (executive|specialist|associate|coordinator)|content moderat|trust (and|&) safety|content review"),
    ("admin", "General",
     r"admin(istrative|istration)?[ -]+(assistant|officer|executive|coordinator|associate|support|specialist|clerk)|"
     r"(?<!front )office (assistant|administrator|coordinator|executive|admin)|administrative|"
     r"(project|contracts?|business) administrator|general administration|"
     r"data entry|back[- ]?office|document control(ler)?|\bcoordinator\b|\bsecretary\b|"
     r"(personal|executive|team|documentation|travel) (assistant|clerk)|business support|"
     r"medical records (assistant|clerk|officer)|patient registration"),
    ("analyst", "Data_Analyst", r"\banalyst\b"),
    ("graduate", "Data_Analyst",
     r"graduate|trainee|fresh(er)? grad|entry[- ]level|early (careers?|talent)|rotational|campus|apprentice"),
]
FAMILIES = [(f, cv, re.compile(rx + HERE.lane_words.get(f, ""), re.I)) for f, cv, rx in FAMILIES]
WIDE_FAMILIES = {"collections", "customer", "operations", "admin"}


def track_of(family):
    """'core' for the data and tech lanes and graduate programmes, 'wide' for the wider net."""
    return "wide" if family in WIDE_FAMILIES else "core"


# Titles never relevant, whatever family they would otherwise match.
EXCLUDE_RE = re.compile(
    r"front[- ]?end|\bui\b|\bux\b|ui/ux|\bios\b|android|flutter|react native|mobile (app|developer|engineer)|"
    r"graphic|designer|animat|illustrat|video (editor|maker|producer)|videograph|photograph|copywrit|"
    r"content (writer|creator)|teacher|lecturer|professor|faculty|tutor|\btrainers?\b|instructor|"
    r"\bnurse|physician|doctor|surgeon|pharmacist|therapist|psycholog|behaviou?ral analyst|dietitian|dentist|"
    r"oncology|immunology|cardiology|vaccine|respiratory|ophthalm|optometr|optician|dermatolog|neuroscience|"
    r"rare disease|laborator|\blab (technical|support|technician|assistant)|"
    r"driver|cashier|security guard|cyber|soc analyst|security analyst|threat|"
    r"penetration|information security|infosec|\bgrc\b|\biam\b|identity (and|&) access|legal|paralegal|"
    r"people operations|talent acquisition|recruit(er|ment|ing)|payroll|workplace (operations|experience)|"
    r"facilit(y|ies)|\bpermits?\b|embedded|firmware|fpga|"
    r"surveyor|inspector|\bhse\b|\behs\b|\bqhse\b|\bhseq\b|(?<!trust and )(?<!trust & )safety|mechanical|maintenance|civil engineer|electrical engineer|chemical engineer|"
    r"petroleum|drilling|reservoir|geolog|quantity|estimator|merchandis|buyer\b|store manager|"
    r"cabin crew|pilot\b|aircraft|chef|culinary|housekeep|waiter|barista|"
    r"data recovery|quality control|distillates|gasoil|"
    # talent pools, career fairs and open applications are not vacancies
    r"talent pool|talent community|career fair|open day|open application|hiring event|"
    r"future (openings?|opportunit|vacanc)",
    re.I,
)
# A walk-in day is how call centres hire, so the wider net keeps one; for a data or tech role it is a
# general hiring event, not a vacancy.
WALK_IN_RE = re.compile(r"walk[- ]?in", re.I)

# A job whose own name is a wider-net role. It goes to that lane even when the title also names a
# data or tech word ("Customer Service Agent - IT Products", "Contact Centre Agent - Digital Banking").
STRONG_WIDE_RE = re.compile(
    r"customer (service|support|care|success) (representative|agent|officer|executive|advisor|adviser|associate|"
    r"specialist|manager|consultant)|(call|contact) cent(er|re)|"
    r"collections? (officer|agent|executive|specialist)|debt collect|\bteller\b",
    re.I,
)

# Selling roles, as the data and tech lanes have always dropped them ("AI Sales Executive", "Tableau
# Account Executive"). A data role about sales stays ("Sales Analyst", "Sales Operations Analyst").
CORE_SALES_RE = re.compile(
    r"\bsales\b(?!.*\b(analy|operations|ops|insights?|data|intelligence|reporting|planning))|inside sales|"
    r"telesales|account (executive|manager|director|representative)|key account|business development|"
    r"\b[bs]dr\b|(customer|merchant|client) acquisition",
    re.I,
)
# No selling roles in the wider net either (decided 18 November 2026): any title that says sales, and
# the jobs that sell under other names: account management, business development, telesales and lead
# generation, a bank's relationship and finance-product roles, property, insurance, financial and
# travel advice, retention desks.
SALES_RE = re.compile(
    r"\bsales(man|men|woman|women|person|people)?\b|\bselling\b|tele ?(sales|marketing|caller)|telemarket|"
    r"account (manager|executive|representative|director|specialist|associate|officer|coordinator)s?\b|"
    r"account management|key accounts?\b|business development|\b[bs]dr\b|lead (generation|gen|qualification)|"
    r"(customer|merchant|client|partner|dealer|seller) acquisition|"
    r"(?<!patient )(?<!guest )relationship (manager|officer|banker|executive|associate)|"
    r"partnerships? (executive|associate|coordinator|specialist|manager|officer)|"
    r"commercial (executive|officer|coordinator|associate)|pre[- ]?sales|personal bank(ing|er)\b|"
    r"(retail|personal|business|priority) banking (executive|officer|advisor|adviser|associate|representative)|"
    r"(islamic|personal|home|auto|car|consumer) finance (executive|advisor|adviser|officer|consultant)|"
    r"(mortgage|financial|investment|wealth) (advisor|adviser|consultant|planner)|bancassurance|bancatakaful|"
    r"insurance (agent|advisor|adviser|consultant)|(real estate|property) (agent|consultant|broker|advisor|"
    r"adviser|specialist|executive)|off[- ]plan|(?<!customs )\bbrokers?\b|leasing (consultant|executive|agent)|"
    r"medical (rep|representative)\b|pharma\w* (rep|representative)\b|travel (consultant|agent)|"
    r"retention (agent|officer|executive|specialist)|cold call",
    re.I,
)

# Wider net only. Out: the shop floor, field and commission-only work, short contracts and remote
# roles (no work visa comes with those; where none is needed, remote roles stay), errand jobs, and
# roles that need training in their field.
WIDE_EXCLUDE_RE = re.compile(
    r"boutique|showroom|\bstore\b|\bmall\b|\bshop\b|fashion|beauty|fragrance|perfume|cosmetic|make ?up|jewel|"
    r"watch(es)?\b|luxury|retail (associate|assistant)|"
    r"\bfield\b|outdoor|door[- ]to[- ]door|commission|freelanc|part[- ]?time|temporary|\btemp\b|"
    r"maternity cover|" + ("" if HERE.remote else r"\bremote\b|work from home|\bwfh\b|") +
    r"promoter|hostess|\bspa\b|salon|\bgym\b|fitness|office boy|tea boy|\bhelper\b|cleaner|messenger|"
    r"care assistant|caregiver|site coordinator|construction|clinical|nursing|academic|school|admissions?|"
    r"\b([1-9]|1[0-2]) ?-?months?\b|"  # a contract of a few months ("Data Entry (6months contract)")
    r"(?<!customer )service advis[eo]r|\bdesign\b|project specialist|company secretary|corporate secretary",
    re.I,
)
# A coordinator of a specialist field has that field's training ("Radiology Coordinator", "BIM
# Coordinator"); an office, logistics or operations coordinator is the wider net's.
FIELD_COORDINATOR_RE = re.compile(
    r"radiolog|trauma|medical|matern|childcare|clinic|nurs|surg|transplant|oncolog|therap|"
    r"engineering|\bbim\b|building information|security|technical|education|outreach|research|quality|"
    r"\bsite\b|\bmep\b|events?\b|wedding|social media|marketing|content|public relations|\bpr\b",
    re.I,
)
# Wider net only: a role sold to large clients, or a title that itself asks for experience
# ("Enterprise Account Executive", "Collection Officer - Bank Experience Must"), is not a newcomer's.
WIDE_EXPERIENCED_RE = re.compile(
    r"enterprise|strategic|key account|mid[- ]?market|institutional|"
    r"(corporate|major|global|named|national) accounts?\b",
    re.I,
)
EXPERIENCE_ASKED_RE = re.compile(
    r"\bexperienced\b|\bexp\b|(?<!customer )(?<!client )(?<!guest )(?<!patient )(?<!member )(?<!user )"
    r"(?<!employee )\bexperience\b",
    re.I,
)
NO_EXPERIENCE_RE = re.compile(r"\b(no|without|zero)\b[^|()]{0,25}\bexperience|\bfresh", re.I)

# A title that asks for a language other than English or Arabic ("Customer Service Agent - Russian
# Speaker"). "Russian or Arabic Speaker" stays, "Russian and Arabic" does not. Edit the list for the
# languages you speak.
OTHER_LANGUAGE_RE = re.compile(
    r"\b(russian|french|german|chinese|mandarin|cantonese|hindi|urdu|tagalog|spanish|italian|turkish|persian|"
    r"farsi|malayalam|tamil|korean|japanese|portuguese|ukrainian|kazakh|uzbek|romanian|polish|hebrew|greek|"
    r"dutch|swedish|bengali|sinhala|nepali|vietnamese|thai|indonesian|pashto|kurdish|armenian|serbian|czech)"
    r"\b(\s*(and|or|&|/|,|\+)\s*\w+){0,3}[ -]*(speak|language|native|fluent)|"
    r"\b(speak\w*|fluent in|native) (russian|french|german|chinese|mandarin|"
    r"hindi|urdu|tagalog|spanish|italian|turkish|persian|farsi|korean|japanese|portuguese|ukrainian)\b",
    re.I,
)
ARABIC_RE = re.compile(r"\barabic\b", re.I)
ARABIC_AS_WELL_RE = re.compile(r"(\band\b|&|\+)\s*arabic\b|\barabic( speak\w*| language)?\s*(\band\b|&|\+)", re.I)


LANGUAGE_REACH = 6000  # how much of a description is read for a required language


def other_language(title):
    """True when a title asks for a language the search does not cover. Arabic as the alternative
    ("Arabic Speaker / Malayalam Speaker") is enough; Arabic on top of another language is not."""
    if HERE.language_choice_re and HERE.language_choice_re.search(title):
        return False
    asks = OTHER_LANGUAGE_RE.search(title) or (HERE.language_title_re and HERE.language_title_re.search(title))
    return bool(asks) and (not ARABIC_RE.search(title) or bool(ARABIC_AS_WELL_RE.search(title)))


def language_match(desc):
    """The words with which a description requires a language the search does not cover ("fluent in
    German", "C1 French"), as a match, or None. Only where the country's ads call for it (HERE)."""
    if not HERE.language_desc_re:
        return None
    for m in HERE.language_desc_re.finditer(desc):
        around = desc[max(0, m.start() - 60): m.end() + 60]
        if not (HERE.language_plus_re and HERE.language_plus_re.search(around)):
            return m
    return None


# Not employers: sites that repost other companies' vacancies under their own name, most of them
# remote roles nobody in the UAE stands behind, and a poster whose generic ads (five in one sample
# of 181 Indeed results) lead to a third-party site instead of an employer's.
REPOSTER_RE = re.compile(
    r"\bjoblet\b|\bjobgether\b|^stylo$|"
    # 30 November 2026: a job portal that reposts employers' vacancies (talentmate.com), and a poster
    # whose generic remote roles appear across many countries' boards
    r"\btalentmate\b|\bpulse ?media ?nl\b" + HERE.reposters,
    re.I,
)

# Finance, risk and control titles: dropped unless the title also names a technical role
# ("Associate Support Engineer - Treasury & Risk", "AML Data Analyst" stay).
DOMAIN_EXCLUDE_RE = re.compile(
    r"\baml\b|\bkyc\b|compliance|credit|financial (analyst|reporting|planning|controller|control|crime)|"
    r"financial (&|and) |fp&a|accountant|accounting|audit|\btax\b|treasury|equity|investment analyst|actuar|"
    r"\bcost (analyst|accountant|control)|business finance|shari'?a|shari’a|"
    r"finance (analyst|associate|intern|graduate)|commercial finance|portfolio (management|analyst)|"
    r"\bclaims?\b|underwrit",
    re.I,
)
TECH_CORE_RE = re.compile(
    r"data (analy|scien|engineer)|analytics|business intelligence|\bbi\b|power ?bi|machine learning|\bai\b|"
    r"software|developer|support engineer|systems? (analyst|engineer)|automation|\brpa\b|application support|"
    r"technical support|\bit (support|analyst|engineer)|\bmodel",
    re.I,
)

# Internships and other student placements: out in the UAE, because employers there do not sponsor a
# work visa for them (HERE.internships keeps them elsewhere). Graduate programmes and trainee roles
# stay everywhere.
INTERN_RE = re.compile(
    r"\bintern(s|ship|ships)?\b|\bsummer (analyst|associate|placement)\b|"
    r"\b(industrial|work|student) placement\b|\bplacement student\b|\bworking student\b",
    re.I,
)

# A title that names a graduate programme or a trainee role. It stays even when a job site files it
# under "Internship", as LinkedIn does with many campus roles ("AI Agent Engineer Graduate").
GRAD_TITLE_RE = re.compile(r"graduate|trainee|early (careers?|talent)|rotational|campus", re.I)

# Graduate and trainee roles in disciplines outside the target lanes.
GRAD_EXCLUDE_RE = re.compile(
    r"mechanical|civil|electrical|chemical|petroleum|structural|architect|nurs|medical|pharm|clinical|"
    r"legal|\blaw\b|finance|accounting|audit|\btax\b|sales|hospitality|chef|culinary|cabin|pilot|aircraft|"
    r"technician|\bhse\b|safety|marketing(?!.*analy)|\bhr\b(?!.*(data|analy))|human resources|procurement|"
    r"retail|store|fashion|design|interior|quantity|survey|geolog|reservoir|drilling|welding|construction|"
    r"site engineer|planning engineer|medic|shari|fulfil+ment|warehouse|\bfc\b|area manager|"
    r"instrument|\bi&c\b|control systems?|"
    r"people (and|&) (organi[sz]ation|culture)" + HERE.grad_exclude,
    re.I,
)

def elsewhere(title):
    """True when the title names a place outside the country and no place inside it: a job site often
    attaches the poster's office as the location instead. Another country named as the market a role
    serves ("KSA account") is not a place, where the country's ads do that (HERE.market_re)."""
    t = clean(title)
    if HERE.market_re and HERE.market_re.search(t):
        return False
    return bool(HERE.elsewhere_re.search(t)) and not PLACE_RE.search(t)


CV_HINTS = [
    (re.compile(r"software|developer|backend|python|devops|cloud|platform", re.I), "Backend_Engineer"),
    (re.compile(r"\bai\b|machine learning|\bml\b|llm|nlp", re.I), "AI_Engineer"),
    (re.compile(r"\bit\b|support|infrastructure|network|systems", re.I), "IT"),
    (re.compile(r"data scien", re.I), "Data_Scientist"),
    (re.compile(r"data engineer", re.I), "Data_Engineer"),
]


def classify(title):
    """Return (family, cv_variant) or (None, reason)."""
    t = clean(title)
    if not t:
        return None, "no-title"
    if EXCLUDE_RE.search(t):
        return None, "excluded-title"
    for reason, rx in HERE.title_drops:
        if rx.search(t):
            return None, reason
    if INTERN_RE.search(t) and not HERE.internships:
        return None, "internship"
    if other_language(t):
        return None, "other-language"
    named_wide = STRONG_WIDE_RE.search(t)
    for family, cv, rx in FAMILIES:
        if named_wide and family not in WIDE_FAMILIES:
            continue
        if rx.search(t):
            if family in WIDE_FAMILIES:
                if not named_wide and ANALYST_RE.search(t):
                    continue  # "Client Services Analyst": an analyst stays in the data and tech lanes
                # "Collections Officer - Credit Cards" is a wider-net role, whatever finance word it carries
                return wider_net(family, cv, t)
            if CORE_SALES_RE.search(t):
                return None, "sales"
            if (DOMAIN_EXCLUDE_RE.search(t) and not TECH_CORE_RE.search(t)) or WALK_IN_RE.search(t):
                return None, "excluded-title"
            if family == "graduate":
                if GRAD_EXCLUDE_RE.search(t):
                    return None, "graduate-other-discipline"
                for hint, variant in CV_HINTS:
                    if hint.search(t):
                        cv = variant
                        break
            return family, cv
    if SALES_RE.search(t) or CORE_SALES_RE.search(t):
        return None, "sales"
    if HR_RE.search(t):
        return None, "hr"
    if (DOMAIN_EXCLUDE_RE.search(t) and not TECH_CORE_RE.search(t)) or WALK_IN_RE.search(t):
        return None, "excluded-title"
    return None, "no-family"


ANALYST_RE = re.compile(r"\banalyst\b", re.I)


def wider_net(family, cv, t):
    """The wider net's own checks on a title one of its lanes matched: (family, cv) or (None, reason)."""
    if SALES_RE.search(t):
        return None, "sales"
    if HR_RE.search(t):
        return None, "hr"
    if WIDE_EXCLUDE_RE.search(t):
        return None, "excluded-title"
    if family in ("admin", "operations") and re.search(r"\bcoordinator\b", t, re.I) and FIELD_COORDINATOR_RE.search(t):
        return None, "excluded-title"
    asks = EXPERIENCE_ASKED_RE.search(t) and not NO_EXPERIENCE_RE.search(t) and min_years(t) is None
    if WIDE_EXPERIENCED_RE.search(t) or asks:
        return None, "experienced-role"  # a stated number of years is left to the years rule
    return family, cv


SENIOR_HARD_RE = re.compile(
    r"\b(director|head|vp|vice president|chief|principal|principle|partner"
    + (r"(?! (care|support|success|service|experience|operations|onboarding))" if HERE.partner_desk else "") + r"|avp|svp|evp|architect|distinguished|"
    r"executive director|general manager|deputy|ceo|cto|cio|cfo|coo|cdo|ciso|"
    r"staff (engineer|scientist|software|data|analyst|developer)|"
    r"associate (manager|director|principal|partner|vice president))\b",
    re.I,
)
SENIOR_SOFT_RE = re.compile(r"\b(senior|sr|snr|lead|manager|mgr|expert|supervisor|team leader|shift leader)\b", re.I)
# A second level or higher: "Data Analyst II", "Software Engineer ll" (typed with two L's), "SDE 2",
# "Full Stack Developer [L2]", "Level 3", "Tier 2 Support". The first level stays ("Engineer I", "L1").
LEVEL_RE = re.compile(
    r"\b(ii|ll|iii|iv)\b|\bl[2-9]\b|\b(level|tier|grade) ?([2-9]|ii|iii|iv)\b|"
    r"\b(engineer|developer|sde|analyst|scientist|consultant|specialist|associate|administrator|programmer|tester)"
    r"[ -]?[2-9]\b",
    re.I,
)
FIRST_LEVEL_RE = re.compile(r"\bl1\b|\b(level|tier) ?(1|i)\b", re.I)  # "L1/L2 Support Engineer" covers the first level
SENIOR_WORD_RE = re.compile(r"\b(senior|sr|snr)\b", re.I)
JUNIOR_RE = re.compile(
    r"\b(junior|jr|associate|graduate|grad|trainee|intern|internship|entry|fresh|apprentice|campus)\b" + HERE.junior_words,
    re.I,
)


def seniority(title):
    t = clean(title)
    if SENIOR_HARD_RE.search(t):
        return "senior"
    junior_words = {w.lower() for w in JUNIOR_RE.findall(t)}
    level = LEVEL_RE.search(t) and not FIRST_LEVEL_RE.search(t)
    if SENIOR_SOFT_RE.search(t) or level:
        # "Senior Associate" is a grade of its own (three to six years at the Big Four and the like), and
        # so is "Associate Engineer II": "associate" alone does not make such a title junior, the other
        # words do ("Graduate Engineer II")
        rescued = bool(junior_words - {"associate"}) or (
            "associate" in junior_words and not SENIOR_WORD_RE.search(t) and not level)
        if not rescued:
            return "senior"
    if junior_words:
        return "junior"
    return "unspecified"


NAT_PREF_RE = re.compile(
    r"nationals? (are |will be )?(strongly )?preferred|preference (will be |is )?given to (uae )?nationals|"
    r"emiratis? (are |will be )?preferred|national preferred|nationals preferred",
    re.I,
)
NAT_TITLE_RE = re.compile(
    r"uae nationals?|\buaen\b|\bemirati|emiratisation|emiratization|emiriti[sz]ation|nationals? only|tawteen|"
    r"national talent|"
    r"\bnafis\b|kawader|\bwatani\b|maseeraty|إمارات|مواطن",
    re.I,
)
NAT_DESC_RE = re.compile(
    r"nationals? only|only (for )?(uae )?nationals|uae nationals? only|open (only )?to uae nationals|"
    r"exclusively for (uae )?nationals|emirati (candidates|nationals) only|emiratis only|"
    r"(role|position|opportunity|program+e?) is (only )?(open )?(to|for) uae nationals|"
    r"\(\s*(uae nationals?|uaen|emiratis?)( only)?\s*\)|are you an? (\w+ ){0,3}(uae national|emirati)\b|"
    r"must be an? (uae national|emirati)\b|(uae|emirati) nationality (is )?(required|mandatory|a must)|"
    r"for (uae nationals?|uaen|emiratis?|emirati nationals) (applicants|candidates)|"
    r"(aimed at|designed for|dedicated to) (preparing |developing |empowering )?(young |talented )?"
    r"(uae nationals|emiratis)|family book|khulasat al[- ]qaid|"
    r"(develop|empower|nurtur)\w* (young |talented |ambitious )?(uae nationals?|emirati) "
    r"(talent|graduates|youth|students)|خلاصة القيد|"
    # "our internship programme for UAE National students" (not "... for UAE nationals and expatriates")
    r"(program+e?|internship|scheme|initiative) for (uae nationals?|emiratis?)\b"
    r"(?!\s*(and|&|or|as well as)\s*(expat|resident|international|non|other))",
    re.I,
)


def nationals(title, desc):
    """'preferred', 'only' or None. The patterns are the UAE's; a country without such rules has None."""
    if not HERE.nationals:
        return None
    title, desc = clean(title), clean(desc)
    if NAT_PREF_RE.search(title) or NAT_PREF_RE.search(desc[:3000]):
        return "preferred"
    if NAT_TITLE_RE.search(title):
        return "only"
    if NAT_DESC_RE.search(desc[:5000]):
        return "only"
    return None


# "3+ years", "2-4 years", "5 to 10 or more years": the first number is the requirement. Not the tail of
# a bigger number ("100 years" of company history) or of a decimal ("1.5 years").
YEARS_RE = re.compile(
    r"(?<![\d.,])(\d{1,2})\s*(?:\+|plus|or more)?\s*(?:(?:-|–|to)\s*(\d{1,2}))?\s*(?:\+|plus|or more)?\s*"
    r"(?:years?|yrs?)\b",
    re.I,
)


# "Up to 7 years", "less than 2 years": a ceiling. "Graduated within the last 2 years": not experience.
YEARS_CEILING_RE = re.compile(
    r"(up ?to|maximum( of)?|max\.?|no more than|less than|fewer than|under|at most|"
    r"(with)?in the (last|past)|over the (last|past)|(last|past)|within)\s*$",
    re.I,
)
# "Up to 10 years of experience" describes the person wanted, not a cap a newcomer fits under: from
# this many years on, an "up to" counts as the requirement ("up to 7 years" is still read as a ceiling).
UP_TO_MEANS_FROM = 8
UP_TO_RE = re.compile(r"up ?to\s*$", re.I)
# Years counted from the programme, not asked of the applicant: "a General Manager role within 5 to 8
# years of programme completion", "2 years after graduation". Whole words only, and not when experience
# follows ("3+ years of programming experience", "5 years of program management experience") or when
# the sentence asks for them ("Minimum 3 years after graduation": REQUIRED_BEFORE_RE).
YEARS_AFTER_RE = re.compile(
    r"^\s*(of|after|from|following|into)\s+(the\s+|your\s+)?"
    r"(programmes?|programs?|schemes?|course|graduat(ion|ing)|complet(ion|ing)|joining)\b"
    r"(?!\s*(management|manager|delivery|coordination|planning))(?!\s+(\w+\s+)?experience)", re.I)
REQUIRED_BEFORE_RE = re.compile(r"minimum|\bmin\b|at least|experience\s*[:\-–]|require", re.I)


def _experience_years(desc):
    """(years, match) for each 'N years ... experience' statement in a cleaned description, in the order
    they stand in it. The match's group 2 is the top of a range."""
    if HERE.local_years_re:  # years in words and in the country's language too ("خبرة لا تقل عن 3 سنوات")
        yield from sorted(list(_digit_years(desc)) + list(_local_years(desc)), key=lambda nm: nm[1].start())
    else:
        yield from _digit_years(desc)


def _local_years(desc):
    """The same for HERE.local_years_re: its first group that matched is the number, the next one the top
    of a range. Each match is handed on with those two as its groups 1 and 2."""
    def number(word):
        return int(word) if word.isdigit() else HERE.local_numbers[word.lower()]

    for m in HERE.local_years_re.finditer(desc):
        said = [number(g) for g in m.groups() if g]
        if said[0] >= 15 or not HERE.local_experience_re.search(desc[max(0, m.start() - 60): m.end() + 60]) \
                or YEARS_CEILING_RE.search(desc[max(0, m.start() - 16): m.start()]):
            continue
        yield said[0], _Years(m.start(), m.end(), said[0], said[1] if len(said) > 1 else None)


class _Years:
    """Stands in for a match of YEARS_RE: where the words are, and the numbers they say."""

    def __init__(self, start, end, low, top):
        self._at, self._said = (start, end), {1: low, 2: top}

    def start(self):
        return self._at[0]

    def end(self):
        return self._at[1]

    def group(self, n):
        return self._said[n]


def _digit_years(desc):
    for m in YEARS_RE.finditer(desc):
        n = int(m.group(1))
        if n >= 15:  # company boilerplate such as 'for over 20 years'
            continue
        before = desc[max(0, m.start() - 16): m.start()]
        if YEARS_AFTER_RE.search(desc[m.end(): m.end() + 60]) and \
                not REQUIRED_BEFORE_RE.search(desc[max(0, m.start() - 30): m.start()]):
            continue
        if YEARS_CEILING_RE.search(before):
            top = max(n, int(m.group(2) or 0))
            if not (UP_TO_RE.search(before) and UP_TO_MEANS_FROM <= top < 15):
                continue
            n = top
        ctx = desc[max(0, m.start() - 90): m.end() + 90].lower()
        if "experience" in ctx or "exp." in ctx:
            yield n, m


def min_years(desc):
    """The years of experience a posting asks for, or None if it names none: the first requirement it
    states. A later, smaller number is nearly always a part of it ("6-8 years of experience, including
    at least 2 years in ..."); in 118 descriptions read in November 2026 the first number was the
    requirement every time, and the smallest one was not in 5 of the 8 that had two."""
    for n, _ in _experience_years(clean(desc)):
        return n
    return None


def years_top(desc):
    """The upper end of the first experience requirement when it is a range ("1 to 3 years" gives 3),
    else None. A range that reaches past two years is not a newcomer's role, whatever it starts at."""
    for _, m in _experience_years(clean(desc)):
        return int(m.group(2)) if m.group(2) else None
    return None


def newcomer_years(years, top):
    """True when the years a posting asks for mark it as entry level: a year at most, and a range
    that ends at two ("0-2 years"; not "1 to 3 years")."""
    return years is not None and years <= 1 and (top is None or top <= 2)


# An ad open to one gender only, as many small employers' are in the UAE. These are the ads for women;
# edit the words for the ads you cannot answer. "Male or Female" stays.
FEMALE_RE = re.compile(r"\b(females?|lad(y|ies))\b" + HERE.female_words, re.I)
FEMALE_STATED_RE = re.compile(
    r"gender\s*[:\-–]\s*\**\s*female|females? only|only (for )?females?|"
    r"female (candidates?|applicants?) (only|preferred|are preferred)|must be (a )?female" + HERE.female_stated, re.I)
ANY_GENDER_RE = re.compile(
    r"\bmales?\b|\bmen\b|any gender|all genders|regardless of gender|gentlem[ae]n|gender\s*[:\-–]\s*\**\s*(any|both|all)\b"
    + HERE.any_gender_words, re.I)
# A mention that asks for nobody: encouragement or a company's make-up ("female candidates are
# particularly encouraged", "45% of our workforce is female", "a female-led fintech"). Read in the
# female word's own clause only: "Female Admin Assistant (Freshers are welcome)" asks for women.
FEMALE_NOT_ASKED_RE = re.compile(
    r"encourag|-led\b|\bled by\b|female[- ]founded|founded by|entrepreneur|empower|\d\s*%\s*(of\b|female)|"
    r"workforce|diversity|inclusi|equal opportunit" + HERE.female_not_asked, re.I)
CLAUSE_END_RE = re.compile(r"[.;:!?()\[\]|\n]|\s[-–—]\s")
GENDER_LEAD = 600  # the ad's own opening words: "We are hiring a Female Office Coordinator"


def _clause(text, m, reach=40):
    """The words around match m in its own clause ("(Female)", "Female Receptionist - Ladies Club"
    splits at the dash), at most `reach` characters on each side."""
    start = max(0, m.start() - reach)
    for b in CLAUSE_END_RE.finditer(text, start, m.start()):
        start = b.end()
    end = CLAUSE_END_RE.search(text, m.end(), m.end() + reach)
    return text[start: end.start() if end else m.end() + reach]


def _asks_for_women(text):
    """A mention of women in text that asks for them, not one that only encourages or describes."""
    return any(not FEMALE_NOT_ASKED_RE.search(_clause(text, m)) for m in FEMALE_RE.finditer(text))


def gender_restricted(title, desc):
    """True when the title or the opening of the description asks for women only."""
    title, desc = clean(title), clean(desc)
    for text in (title, desc[:GENDER_LEAD]):
        if _asks_for_women(text) and not ANY_GENDER_RE.search(text):
            return True
    m = FEMALE_STATED_RE.search(desc[:3000])
    return bool(m) and not ANY_GENDER_RE.search(desc[max(0, m.start() - 40): m.end() + 40])


# The wider net keeps no selling roles, and some sell under a service title ("Customer Service" whose
# first line is "Telesales Representative"). Read in the opening of the description only: a service
# desk that mentions the sales team further down stays.
SELLING_DESC_RE = re.compile(
    r"tele[- ]?sales|telemarket|cold[- ]call|sales targets?|(outbound|inbound and outbound) sales|"
    r"clos(e|ing) (sales|deals)|lead generation|sales and business development|"
    r"(drive|grow)\w* (the |our )?(sales|business development)(?! (manager|director|head|team|department))",
    re.I)
# "No sales targets", "this is not a telesales role", "no cold calling": said to reassure, not to sell
NOT_SELLING_RE = re.compile(
    r"(\b(no|not|without|never|zero)\b(\s+(a|an|any|the|our|this|your|is|be|involved in|need to|have to))*\s*"
    r"|\bnon[- ]?)$", re.I)
SELLING_LEAD = 600


def _selling_matches(text):
    """The selling phrases in text that are not negated."""
    return [m for m in SELLING_DESC_RE.finditer(text) if not NOT_SELLING_RE.search(text[max(0, m.start() - 30): m.start()])]


def selling_role(desc):
    return bool(_selling_matches(clean(desc)[:SELLING_LEAD]))


# Data and tech lanes: a title word shared with another trade ("Automation Engineer" for PLCs,
# "Project Coordinator" for fit-out, "Reporting Engineer" for facade inspections). In the title these
# words decide; in the opening of the description they decide unless the title is plainly a data,
# software or IT one ("IT Support Engineer" at a fit-out firm stays).
# Two kinds of title word: the trade itself ("PLC Programmer", "SCADA Engineer"), which decides
# whatever else the title says, and a sector a data or IT role can serve ("Data Analyst - Civil
# Aviation", "IT Help Desk - MEP Company"), which decides only when the title is not plainly tech.
TRADE_TITLE = (r"\bplc\b|\bscada\b|\bhmi\b|\bdcs\b|\belv\b|home automation|instrumentation|electro[- ]?mechanical|"
               r"\bqs\b")
SECTOR_TITLE = r"\bmep\b|\bbms\b|\bhvac\b|\bfit[- ]?outs?\b|\bfa[cç]ades?\b|\bcivil\b"
DISCIPLINE_TITLE_RE = re.compile(TRADE_TITLE + "|" + SECTOR_TITLE, re.I)
# In a description: whole words only ("profit outcomes" is not "fit out", "website engineers" not "site
# engineer"), and not a company suffix ("ADNOC Gas plc") or civil aviation and defence.
DISCIPLINE_DESC_RE = re.compile(
    r"\bplcs\b|\bplc[- ]?(programming|programmers?|panels?|logic|control\w*|based|systems?|integration|automation)\b|"
    r"\bplc\s*(/|,|&|and)\s*(scada|hmi|dcs|vfds?)\b|\b(programming|configur\w*|troubleshoot\w*) (of )?plcs?\b|"
    r"\bscada\b|\bhmi\b|\bdcs\b|home automation|"
    r"instrumentation|electro[- ]?mechanical|\bqs\b|\belv\b|\bmep\b|\bbms\b|\bhvac\b|\bfit[- ]?outs?\b|"
    r"\bfa[cç]ades?\b|\bcivil (engineer|engineering|works|construction)|industrial automation|"
    r"\bsite engineers?\b|\bautocad\b|\bshop drawings?\b", re.I)
PLAIN_TECH_RE = re.compile(
    r"\bdata\b|analytics|business intelligence|\bbi\b|power ?bi|machine learning|\bai\b|\bml\b|software|"
    r"developer|python|backend|devops|cloud|\bit\b|information technology|network|help ?desk|service desk|"
    r"technical support|application support|desktop support|\banalyst\b|\bproduct (owner|manager|analyst)\b|"
    r"\bqa automation\b|test automation|\berp\b|\bsap\b|\bcrm\b|database|\bsql\b|"
    r"full[- ]?stack|\bsre\b|platform engineer", re.I)
DISCIPLINE_LEAD = 600
TECH_DISCIPLINE_RE = re.compile(r"computer|software|information technology|\bdata\b", re.I)


def other_discipline(title, desc=""):
    """True when a data or tech lane's title belongs to another engineering trade."""
    title = clean(title)
    if re.search(TRADE_TITLE, title, re.I):
        return True
    plain = PLAIN_TECH_RE.search(title)
    if re.search(SECTOR_TITLE, title, re.I) and not plain:
        return True
    lead = clean(desc)[:DISCIPLINE_LEAD]
    if GRAD_TITLE_RE.search(title) and (TECH_DISCIPLINE_RE.search(lead) or re.search(r"\bIT\b", lead)):
        return False  # a graduate programme that lists Civil beside Computer Science takes both
    return bool(DISCIPLINE_DESC_RE.search(lead)) and not plain


NO_SPONSOR_RE = re.compile(
    r"(no|not|unable to|cannot|can't|will not|won't) (offer |provide )?(visa )?sponsor|"
    r"without (visa )?sponsorship|must (already )?(have|hold) (a )?(valid )?(uae )?(residence|residency|work) visa",
    re.I,
)
# Softer: the employer would rather not sponsor. Kept, but ranked lower.
OWN_VISA_RE = re.compile(r"own (residence |work )?visa|on (your )?own visa|valid uae (residence|residency) visa", re.I)
# A title that asks for the candidate's own visa ("Data Entry - Mandatory: Own Visa", "Admin Assistant
# (Family Visa Holders)") sponsors none: dropped. A Bayt card has no description, so its title is
# all there is to read.
TITLE_NO_VISA_RE = re.compile(
    r"\bown\s*visa\b|\b(family|spouse'?s?|husband'?s?|dependent|residence)\s*visa\b|"
    r"\b(valid|existing)\s*(uae\s*)?(residence|employment|work)?\s*visa\b",
    re.I,
)


# Words that welcome a newcomer: "fresh graduates are welcome", "freshers can apply", "no prior
# experience required", "an entry-level role". Not when the same sentence says the opposite
# ("freshers please excuse", "this is not an entry-level position").
FRESH_RE = re.compile(
    r"\bfresh(er)?[- ]?grad(uate)?s?\b|\bfreshers?\b|\b(recent|new) graduates?\b|\bentry[- ]level\b|"
    r"\bno (prior |previous |work |professional )?experience (is )?(required|needed|necessary)\b" + HERE.fresh_words,
    re.I,
)
FRESH_NOT_RE = re.compile(r"\b(not|no|non|never|without|except|excluding|excuse|don'?t|won'?t|cannot|can'?t)\b", re.I)


def fresh_ok(desc):
    """True when a description welcomes fresh graduates or people without experience."""
    desc = clean(desc)[:6000]
    for m in FRESH_RE.finditer(desc):
        if m.group(0).lower().startswith("no "):  # "no experience required" is itself the welcome
            return True
        start = max(desc.rfind(".", 0, m.start()), desc.rfind("\n", 0, m.start())) + 1
        ends = [i for i in (desc.find(".", m.end()), desc.find("\n", m.end())) if i >= 0]
        if not FRESH_NOT_RE.search(desc[start: min(ends) if ends else len(desc)]):
            return True
    return False


# Recruiters write their mobile number and address into the text of an ad; the public files leave them out.
PHONE_RE = re.compile(r"(?<!\w)(?:\+|00)\d[\d\s().-]{7,15}\d(?!\w)|(?<![\w.,/-])[0٠]\d(?:[\s-]?\d){7,10}(?![\w/])")
# ... and the ways they write one without its plus sign: "201012345678", "wa.me/2010...", "010.1234.5678", "(02) 2345 6789".
# Not a list of years ("batches 2010 2011 2012").
BARE_PHONE_RE = re.compile(
    r"(?<!\d)(?!(?:19|20)\d\d[\s.-]+(?:19|20)\d\d)(?:20|971)[\s.-]?(?:1[0125]|5\d)(?:[\s.-]?\d){7,8}(?!\d)|"
    r"(?<!\d)0(?:1[0125]|5\d)(?:[\s.-]?\d){7,8}(?!\d)|\(0\d{1,2}\)(?:[\s.-]?\d){6,8}(?!\d)")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def public_text(text):
    """A posting's words as they may stand in the public files: without phone numbers and email addresses. Mask first,
    cut after: half an address is still an address."""
    return BARE_PHONE_RE.sub("[phone]", PHONE_RE.sub("[phone]", EMAIL_RE.sub("[email]", text or "")))


def evidence(title, desc, reason):
    """The words behind a nationals-only, years or no-sponsorship rejection, so that it can
    be checked by eye. Empty when the description is not at hand (facts from the cache)."""
    title, desc = clean(title), clean(desc)
    m = None
    if reason == "nationals-only":
        if NAT_TITLE_RE.search(title):
            return title[:200]
        m = NAT_DESC_RE.search(desc[:5000])
    elif reason.endswith("+ years"):
        m = next((match for _, match in _experience_years(desc)), None)
    elif reason == "no-sponsorship":
        m = NO_SPONSOR_RE.search(desc)
    elif reason == "gender-restricted":
        if _asks_for_women(title):
            return title[:200]
        lead = desc[:GENDER_LEAD]
        m = next((x for x in FEMALE_RE.finditer(lead) if not FEMALE_NOT_ASKED_RE.search(_clause(lead, x))), None) \
            or FEMALE_STATED_RE.search(desc[:3000])
    elif reason == "sales":
        m = next(iter(_selling_matches(desc[:SELLING_LEAD])), None)
    elif reason == "other-discipline":
        m = DISCIPLINE_DESC_RE.search(desc[:DISCIPLINE_LEAD])
    elif reason == "other-language":
        m = language_match(desc[:LANGUAGE_REACH])
    if m is None:  # the country's own words for the same reason
        m = next((x for _, why, rx, reach in HERE.desc_drops if why == reason for x in [rx.search(desc[:reach])] if x), None)
    return desc[max(0, m.start() - 80): m.end() + 80].strip() if m else ""


# Facts cached from full descriptions are tagged with this; when any of these patterns or limits
# changes, cached facts are stale and those descriptions are fetched again. Every country but the
# first adds its own words to it, so the UAE's version is what it was before there were others.
FACTS_VERSION = hashlib.sha1(("\n".join(rx.pattern for rx in (
    NAT_PREF_RE, NAT_TITLE_RE, NAT_DESC_RE, YEARS_RE, YEARS_CEILING_RE, UP_TO_RE, YEARS_AFTER_RE, REQUIRED_BEFORE_RE,
    NO_SPONSOR_RE, OWN_VISA_RE, FRESH_RE, FRESH_NOT_RE, FEMALE_RE, FEMALE_STATED_RE, ANY_GENDER_RE,
    FEMALE_NOT_ASKED_RE, CLAUSE_END_RE, SELLING_DESC_RE, NOT_SELLING_RE, DISCIPLINE_DESC_RE, PLAIN_TECH_RE,
    GRAD_TITLE_RE, TECH_DISCIPLINE_RE)) +
    "\n%s %s %d %d %d %d" % (TRADE_TITLE, SECTOR_TITLE, UP_TO_MEANS_FROM, GENDER_LEAD, SELLING_LEAD, DISCIPLINE_LEAD)
    + ("" if HERE.key == "uae" else "\n" + HERE.facts_text())
).encode("utf-8")).hexdigest()[:8]


# ---------------------------------------------------------------- dedupe keys

COMPANY_SUFFIX_RE = re.compile(
    r"\b(llc|l l c|pjsc|psc|p j s c|fze|fzco|fzc|fz llc|fz|dmcc|ltd|limited|inc|incorporated|corp|corporation|"
    r"co|company|group|holding|holdings|the|plc|gmbh|sa|ag|bv|pty|pte|pvt|llp|wll|sarl|srl|bhd|sdn)\b"
)
COMPANY_ALIASES = {
    "abu dhabi islamic bank": "adib",
    "first abu dhabi bank": "fab",
    "emirates nbd bank": "emirates nbd",
    "etisalat": "e&",
    "etisalat by e&": "e&",
    "e& uae": "e&",
    "emirates telecommunications": "e&",
    "emirates integrated telecommunications": "du",
    "bayut dubizzle": "dubizzle",
    "bayut": "dubizzle",
    "majid al futtaim": "maf",
    "dp world": "dp world",
    # one employer, several names: the group's own site and the job sites name its brands differently
    "dnata": "emirates", "dnata cargo": "emirates", "dnata travel": "emirates", "emirates skycargo": "emirates",
    "emirates holidays": "emirates", "emirates security": "emirates", "emirates airline": "emirates",
    "emirates engineering": "emirates",
    "emirates flight training academy": "emirates",
    "adnoc logistics & services": "adnoc", "adnoc distribution": "adnoc", "adnoc gas": "adnoc",
    "adnoc drilling": "adnoc", "adnoc offshore": "adnoc", "adnoc onshore": "adnoc", "adnoc refining": "adnoc",
    "adnoc global trading": "adnoc", "adnoc trading": "adnoc", "adnoc sour gas": "adnoc",
    "delivery hero": "talabat",
    "inception42": "g42", "inception": "g42", "core42": "g42", "cpx": "g42",
    "cigna healthcare": "cigna",
    "abu dhabi ports": "ad ports",
}
COMPANY_ALIASES.update(HERE.aliases)


def norm_company(name):
    c = html.unescape(clean(name)).lower()
    # "Masdar (Abu Dhabi Future Energy Company)", "Halian | Managed Services, Recruitment"
    c = re.sub(r"\([^)]*\)", " ", c.split(" | ")[0]).replace("&amp;", "&")
    c = re.sub(r"[^\w\s&]", " ", c)
    c = COMPANY_SUFFIX_RE.sub(" ", c)
    c = WS_RE.sub(" ", c).strip()
    return COMPANY_ALIASES.get(c, c)


def norm_title(title):
    t = html.unescape(clean(title)).lower()
    t = CITY_RE.sub(" ", t)
    t = HERE.title_noise_re.sub(" ", t)
    t = re.sub(r"[^\w\s]", " ", t)
    return WS_RE.sub(" ", t).strip()


# Words that job sites add to or drop from an employer's name. They are ignored unless they are
# the first word, so "Etihad Airways" matches "Etihad" but "Emirates NBD" does not match "Emirates".
EMPLOYER_QUALIFIERS = {
    "engineer", "engineers", "engineering", "airways", "airline", "airlines", "global", "talent", "private",
    "india", "pakistan", "egypt", "middle", "east", "north", "africa", "and", "com", "international", "intl",
    "worldwide", "solutions", "services", "technologies", "technology", "tech", "consulting", "consultancy",
    "consultants", "recruitment", "recruiting", "careers", "uae", "dubai", "abu", "dhabi", "emirates", "mena",
    "gcc", "pvt",
} | HERE.qualifiers
TITLE_FILLER = {"and", "of", "the", "for", "in", "with", "to", "a", "an", "at", "m", "f", "d", "w"}
TITLE_NOISE_RE = re.compile(r"\b(immediate joiners?|urgent(ly)? hiring|urgent|now hiring|we are hiring|hiring)\b")


def employer_sig(name):
    """An employer's name without the qualifiers that differ between job sites
    ("ADIB - Abu Dhabi Islamic Bank", "Amazon.com", "Buro Happold Engineer India Private Limited")."""
    words = norm_company(re.split(r"\s[-–—]\s", clean(name))[0]).split()
    return " ".join(words[:1] + [w for w in words[1:] if w not in EMPLOYER_QUALIFIERS])


def title_sig(title):
    """A title's words in any order, without reference codes ("(5AD7)"), years and filler, so
    "Databricks Data Analyst" and "Data Analyst – Databricks" match."""
    words = TITLE_NOISE_RE.sub(" ", norm_title(title)).split()
    kept = sorted({w for w in words if w not in TITLE_FILLER and not any(c.isdigit() for c in w)})
    return " ".join(kept) or norm_title(title)


def job_key(company, title):
    """One key for the same job wherever it is posted. The city is left out: job sites disagree
    on it, and it changes between days."""
    raw = "%s|%s" % (employer_sig(company), title_sig(title))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- named employers

def employer_names(cfg):
    """The employers config/employers.yaml names: those whose own job system is collected, and the
    large ones listed under known_employers. As employer_sig, so job sites' spellings match."""
    names = [e.get("name") for kind, entries in cfg.items() if kind not in ("boards", "known_employers", "probe")
             and isinstance(entries, list) for e in entries]
    names += [b.get("name") for b in cfg.get("boards") or []] + list(cfg.get("known_employers") or [])
    names += ["Amazon"] * bool(cfg.get("amazon")) + ["Emirates"] * bool(cfg.get("emirates_group"))
    sigs = {employer_sig(n) for n in names if n} - {""}
    # a name whose signature is a bare place word is also kept whole: see named_employer
    return sigs | {full_name(n) for n in names if n and employer_sig(n) in PLACE_SIGS}


def full_name(name):
    """The key of an employer's whole name ("Dubai Holding - Careers" as "Dubai Holding")."""
    return "full:" + norm_company(re.split(r"\s[-–—]\s", clean(name))[0])


PLACE_SIGS = HERE.place_sigs  # signatures that are only a place word: for these the whole name must match


def named_employer(job, known):
    """True for a role at an employer with a name to check: one read from the employer's own job system
    or board, or posted on a job site under a name the config knows. Never an agency."""
    if is_agency(job.get("employer")):
        return False
    if job.get("source_type") in ("employer", "ats"):
        return True
    sig = employer_sig(job.get("employer"))
    if sig in PLACE_SIGS:
        return full_name(job.get("employer")) in known
    return sig in known


# ---------------------------------------------------------------- scoring

FAMILY_WEIGHT = {
    "data_analyst": 3.0, "bi": 3.0, "data_science": 3.0, "ai_ml": 3.0, "data_eng": 3.0,
    "graduate": 3.2, "software": 2.6, "product": 2.5, "business": 2.3, "analyst": 2.0, "it": 1.8,
    # the wider net ranks below the data and tech lanes
    "customer": 1.7, "collections": 1.7, "operations": 1.7, "admin": 1.5,
}
OLD_AFTER_DAYS = 30  # an employer posting open longer than this is ranked lower; aggregator posts are dropped sooner

# Recruitment agencies and unnamed posters: flagged, not dropped. Generic words first, then agencies
# that post UAE roles often. The flag means "the employer is not who it says", so expect a screening
# call before any employer, and often a wish for candidates already in the country.
AGENCY_RE = re.compile(
    r"recruit|staffing|manpower|headhunt|executive search|resourcing|outsourc|placement|"
    r"\btalent\b|consultanc(y|ies)|hr (advisory|solutions|consult)|managed services|^confidential\b|"
    r"\bhalian\b|\baiqu\b|\blnkd\b|joblet|madison pearl|referment|lobo management|\bquantin\b|dicetek|"
    r"brad contech|michael page|robert half|robert walters|\bhays\b|randstad|adecco|charterhouse|"
    r"cooper fitch|black pearl|mark williams|propel consult|\bantal\b|\breed\b|\btasc\b|nadia global|"
    r"bac middle east|huxley|mackenzie jones|guildhall|parker connect|inspire selection|"
    # seen often in the second week of November 2026
    r"jobgether|tandem interim|durlston|kingston stanley|involved solutions|la fosse|hire ?right+|"
    r"discovered mena|pyramid consulting|mcg asia|akkodis|^salt$|"
    # 30 November 2026: an IT staffing firm, and posters whose roles span unrelated fields through
    # third-party boards
    r"hire ?alpha|tech spectrum|kilonewtons" + HERE.agencies,
    re.I,
)


def is_agency(employer):
    return bool(AGENCY_RE.search(clean(employer)))
# whose copy of a job is listed when several sites have it: the lowest
SOURCE_RANK = {"employer": 0, "ats": 1, "indeed": 2, "linkedin": 3, "google": 4, "bayt": 5,
               "freehire": 2, "wuzzuf": 3, "egyincs": 4}


def score(job):
    s = FAMILY_WEIGHT.get(job["family"], 1.5)
    if job["seniority"] == "junior":
        s += 1.2
    if GRAD_TITLE_RE.search(job.get("title") or ""):  # a graduate programme or trainee role, in any lane
        s += 1.0
    if job.get("named_employer") and job["family"] in WIDE_FAMILIES:
        s += 1.0
    if job.get("is_new"):
        s += 1.0
    age = job.get("age_days")
    if age is not None and age <= 7:
        s += 0.5
    if age is not None and age > OLD_AFTER_DAYS:
        s -= 1.0
    if job.get("source_type") == "employer":
        s += 0.6
    flags = job.get("flags", [])
    if "nationals_preferred" in flags:
        s -= 3
    if "own_visa_preferred" in flags:
        s -= 1.5
    if "agency" in flags:
        s -= 0.5
    if "entry_level" in flags:  # the posting itself says a newcomer is welcome, or asks for a year at most
        s += 1.0
    if "mid_senior" in flags:   # LinkedIn's own label for the role
        s -= 1.0
    if "unverified" in flags:   # nobody read the posting's own words: nationals, years and visa unchecked
        s -= 1.5
    s += sum(mark.weight for mark in HERE.marks if mark.flag in flags)
    return round(s, 2)
