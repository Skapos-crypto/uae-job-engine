"""Egypt: its places, its words and what is different there. Read engine/country.py first; this module is loaded
only by a run that collects for Egypt, so a mistake in it cannot stop the UAE's."""
import re

from .country import Country, Mark

# City names in English and in Arabic (Indeed writes them in Arabic: "القاهرة, C, Egypt"), as (name to
# show, pattern). A district or a new city says more than the governorate, so those are looked for first.
# Alexandria and Cairo are also towns in the United States.
_NOT_US = (r"(?!\s*,\s*(?:va|la|ky|mn|in|sd|nh|oh|on|ga|il|ny|ne|mo|wv|mi|nsw|us|usa)\b)"
           r"(?!\s*,?\s*(?:virginia|louisiana|kentucky|minnesota|indiana|ohio|ontario|georgia|illinois|new york|nebraska|"
           r"missouri|west virginia|new south wales|australia|united states)\b)")
_AFTER_US_STATE = r"(?<!va, )(?<!va - )(?<!va-)(?<!virginia, )(?<!virginia - )(?<!virginia-)(?<!la, )(?<!la - )(?<!la-)"
_EGYPT_DISTRICTS = (
    ("New Cairo", r"new cairo|القاهرة الجديدة|التجمع|(?:fifth|5th|first|1st) settlement|\bel[- ]?rehab\b|\bal[- ]?rehab\b|"
                  r"madinaty|مدينتي|الرحاب"),
    ("6th of October", r"\b(?:6(?:th)?|sixth) (?:of )?october\b|\boctober city\b|(?:السادس من|٦|6) [اأإآ]كتوبر"),
    ("Sheikh Zayed", r"sheikh zayed(?! (?:road|rd|street|st)\b)|الشيخ زايد"),
    ("Smart Village", r"smart village|القرية الذكية"),
    ("New Capital", r"new (?:administrative )?capital|العاصمة ال[اأإآ]دارية"),
    ("Nasr City", r"nasr city|مدينة نصر"), ("Maadi", r"\bmaadi\b|المعادي"),
    ("Heliopolis", r"heliopolis|مصر الجديدة"), ("Zamalek", r"zamalek|الزمالك"), ("Dokki", r"\bdokki\b|الدقي"),
    ("Mohandessin", r"mohandes+[ei]+n|المهندسين"), ("Mokattam", r"mo[ck]attam|المقطم"),
    ("10th of Ramadan", r"\b10th of ramadan\b|العاشر من رمضان"), ("Obour", r"\bobour\b|العبور"),
    ("Badr City", r"\bbadr city\b|مدينة بدر"), ("Sadat City", r"\bsadat city\b|مدينة السادات"),
    ("Borg El Arab", r"borg el[- ]arab|برج العرب"), ("Ain Sokhna", r"\bsokhna\b|السخنة"),
    ("El Gouna", r"\bgouna\b|الجونة"), ("Marsa Alam", r"marsa alam|مرسى علم"),
)
_EGYPT_CITIES = (
    ("Cairo", r"\bcairo\b" + _NOT_US + r"|القاهر[ةه]"), ("Giza", r"\bgi[sz]a\b|\bgizeh\b|الجيز[ةه]"),
    ("Alexandria", _AFTER_US_STATE + r"\balexandria\b" + _NOT_US + r"|ال[اأإآ]سكندري[ةه]"),
    ("Hurghada", r"hurghada|الغردق[ةه]"), ("Sharm El Sheikh", r"sharm[- ]el|شرم الشيخ"), ("Luxor", r"\bluxor\b|ال[اأإآ]قصر"),
    ("Aswan", r"\baswan\b|[اأإآ]سوان"), ("Port Said", r"port said|بورسعيد"), ("Ismailia", r"\bismailia\b|ال[اأإآ]سماعيلي[ةه]"),
    ("Suez", r"\bsuez\b|السويس"), ("Mansoura", r"\bmansoura\b|المنصور[ةه]"), ("Tanta", r"\btanta\b|طنطا"),
    ("Zagazig", r"\bzagazig\b|الزقازيق"), ("Damietta", r"\bdamietta\b|دمياط"), ("Assiut", r"\bass?iut\b|\basyut\b|[اأإآ]سيوط"),
    ("Sohag", r"\bsohag\b|سوهاج"), ("Minya", r"\bminya\b|المنيا"), ("Beni Suef", r"beni suef|بني سويف"),
    ("Fayoum", r"\bfayou?m\b|الفيوم"), ("Arish", r"\b(?:el[- ])?arish\b|العريش"),
)
_EGYPT_PLACES = [(name, re.compile(rx, re.I)) for name, rx in _EGYPT_DISTRICTS + _EGYPT_CITIES]
EGYPT_CITY_RE = re.compile("|".join(rx for _, rx in _EGYPT_DISTRICTS + _EGYPT_CITIES), re.I)


def _egypt_city(location):
    found = [(n >= len(_EGYPT_DISTRICTS), m.start(), n, name)
             for n, (name, rx) in enumerate(_EGYPT_PLACES) for m in [rx.search(location)] if m]
    return min(found)[3] if found else "Egypt"


_OTHER_LANGUAGES = (r"wolof|german|deutsch|french|fran[cç]ais|italian|spanish|portuguese|turkish|russian|polish|dutch|greek|romanian|"
                    r"czech|hungarian|swedish|danish|norwegian|finnish|hebrew|chinese|mandarin|japanese|korean|persian|farsi|"
                    r"hindi|urdu")
# "the Greek Campus" is an office park in Cairo; the German and French universities are there too
_NOT_A_LANGUAGE = r"(?! (?:campus|(?:international )?university|embassy|chamber))"
# Countries and cities outside Egypt, in location position: followed by a separator or the end of the title.
# "KSA Market" and "UAE Customer Care Advisor" name the customers a desk in Cairo serves.
_ABROAD = (r"ksa|saudi(?: arabia)?|uae|u\.a\.e\.?|united arab emirates|qatar|bahrain|kuwait|oman|libya|iraq|jordan|lebanon|"
           r"sudan|algeria|morocco|tunisia|nigeria|kenya|turkey|pakistan|india|riyadh|jeddah|dammam|khobar|ma[ck]kah|"
           r"madinah|neom|doha|manama|muscat|dubai|abu ?dhabi|sharjah|ajman|amman|beirut|baghdad|erbil|tripoli|benghazi|"
           r"khartoum|casablanca|london|السعودي[ةه]|الرياض|جد[ةه]|الدمام|ال[اأإآ]مارات|دبي|[اأإآ]بوظبي|[اأإآ]بو ظبي|قطر|الدوح[ةه]|"
           r"الكويت|البحرين|سلطن[ةه] عمان|ليبيا|العراق")
# "Business Developer", "Course Developer", "Land Developer": the word is not always about software. React, Angular and
# Vue are front-end work, which every country's list leaves out; a game is a trade of its own.
_NOT_SOFTWARE = "".join("(?<!%s )" % w for w in (
    "business", "content", "estate", "property", "sales", "land", "partnership", "partnerships", "market", "franchise", "client", "talent",
    "curriculum", "course", "instructional", "learning", "training", "product", "recipe", "fabric", "leather",
    "react", r"react\.js", "reactjs", "react js", "angular", "angularjs", "angular js", "vue", r"vue\.js", "vuejs", "vue js", "game", "games", "unity", "unreal"))
# grades past two years that the shared rule does not read: "Intermediate Java Engineer", "Quality Engineer - Mid Level",
# "Staff Backend Engineer". Not "Intermediate English" or "IT Staff", and not a graduate's or an intern's title.
_PAST_JUNIOR = (r"^(?!.*\b(?:junior|jr|entry|fresh|grads?|graduate|trainee|intern(?:ship)?)\b).*(?:\bmid[- ]?(?:level|senior)\b|"
                r"\bintermediate\s(?!english)(?=.*\b(?:engineer|developer|analyst|administrator)\b)|"
                r"(?<!\bit )(?<!technical )(?<!support )\bstaff\s(?=.*\b(?:engineer|developer)\b))")
# a degree in medicine or pharmacy that a role requires ("Medical background is a must"), not one that only helps or that
# stands beside others ("Pharmacy, Computer Science or a related field")
_MEDICAL = r"(?:medical|medicine|pharmac\w*|nursing|dental|dentistry|veterinary|paramedical|physiotherapy|physical therapy)"
_ONLY_HELPS = (r"(?![^.;\n]{0,60}\b(?:not (?:required|needed|necessary|a must)|any other|prefer\w*|plus|advantage|ideal\w*|asset|beneficial|bonus|welcome|any (?:field|degree|major)|"
               r"computer|engineering|business|commerce|statistics|economics|related field))")
_MEDICAL_DEGREE = (r"(?:degree|bachelor\S*|graduates?|qualification) (?:of|in|from) (?:the )?(?:faculty of )?" + _MEDICAL + r"\b" + _ONLY_HELPS +
                   r"|(?<!no )(?<!any )(?<!require a )(?<!need a )(?<!without a )\b" + _MEDICAL + r"(?:\s*[/,&]\s*\w+|\s+(?:or|and)\s+\w+)?\s+(?:background|degree|qualification|graduates?|stream)\b" + _ONLY_HELPS)
# "2+ years in marketing operations", "4-6 years in ...", "minimum 3 years in ...": a requirement without the word experience.
# A bare "9 years in logistics" is as often the company's own age, or "a plus"
_YEARS_IN = (r"(?:(?<!\bfor )(?<!\bover )(?<!\bhas )(?<!\bhave )(?<!leader with )(?<!company with )(?<![\d.,])(\d{1,2})\s*(?:\+|(?:-|–|to)\s*(\d{1,2})\s*\+?)|"
             r"\b(?:minimum|min\.?|at least)(?: of)?\s+(\d{1,2}))\s*(?:years?|yrs?)\s+in\s+"
             r"(?!a row|succession|advance|university|college|school|rotation|total|business|operation|egypt|cairo|"
             r"the (?:market|business|region|industry|company|world|last|past|next|first|uae|gulf|middle))"
             r"(?![^.;\n]{0,50}\b(?:is|are) (?:an? )?(?:plus|preferred|advantage|asset|bonus))")
_AR_SENIOR = r"\b(?:مدير|مدير[ةه]|رئيس|مشرف|مشرف[ةه]|قائد|كبير|خبير)\b"
_AR_SALES = r"مبيعات|مندوب|تسويق|تيلي ?سيلز|\bسيلز\b"
_AR_OTHER_JOBS = (r"محاسب|سائق|طبيب|دكتور|صيدل|ممرض|تمريض|مدرس|معلم|شيف|طباخ|كاشير|حارس|[اأإآ]فراد [اأإآ]من|\bعمال\b|\bعامل|نظاف|"
                  r"ميكانيك|كهربائ|سباك|نجار|لحام|خياط|كوافير|مصمم|مصور|ويتر|(?<!دعم )\bفني\b(?! (?:كمبيوتر|حاسب|دعم|شبكات))")

COUNTRY = Country(
    key="egypt",
    label="Egypt",
    folder=("egypt",),
    place_name="Egypt", place_code="EG", bayt_place="Egypt", amazon_code="EGY", jobspy_country="EGYPT",
    place_re=re.compile(r"\begypte?\b|\begy\b|(?:^|[,;(/\-–]\s*)eg(?=\s*(?:$|[,;)/\-–]))|\bمصر\b|" + EGYPT_CITY_RE.pattern, re.I),
    city_re=EGYPT_CITY_RE,
    city_of=_egypt_city,
    title_noise_re=re.compile(r"\b(egypt|remote|hybrid|on-?site|مصر)\b"),
    elsewhere_re=re.compile(r"(?<!\w)(?:" + _ABROAD + r")(?=\s*(?:[-–,)/&|]|$))", re.I),
    market_re=re.compile(
        r"\be ?& ?uae\b|(?<!\w)(?:" + _ABROAD + r")\s*(?:accounts?|markets?|projects?|campaign|clients?|customers?|line|portfolio|time ?zone|shift|"
        r"operations|desk)\b|\b(?:accounts?|markets?|clients?|customers?|project|campaign)\s*[:(\-–]*\s*(?:" + _ABROAD + r")(?!\w)", re.I),
    place_sigs=frozenset({"egypt", "egyptian", "cairo", "alexandria", "misr", "nile", "delta", "al", "el", "arab", "middle"}),
    # nobody needs a visa here: internships are worth having, remote work is as good as an office, and the
    # nationals-only and sponsorship rules have nothing to say
    internships=True, nationals=False, visa=False, remote=True, trust_own_sites=True, text_search_pages=3,
    fold=5, newest_repost=True,  # one call-centre firm posts forty ads for the same job, and posts them again every week
    lane_words={
        "graduate": r"|\bintern(ship)?s?\b|fresh ?grads?\b|\bnew[- ]grads?\b|work experience program|summer (training|trainee)|student (program|training)|حديث[ىي]? التخرج|خريج|متدرب|"
                    r"تدريب (?:صيفي|عملي|ميداني)|برنامج تدريب|فرص[ةه] تدريب",
        "customer": r"|(partner|merchant|seller|captain) (care|support)|(?<!skin )(?<!hair )(?<!home )(?<!child )\bcare advis[eo]r|medical services advis[eo]r|support chat|customer portal support|live operations? agent|complaints? (specialist|officer|agent|advis[eo]r|executive)|\(complian?i?a?n?ts\)|customer experience (specialist|operator)|^\W*(junior )?customer experience\W*$|"
                    r"customer specialist|digital ambassador|chat (support|account)|support rep\b|"
                    r"خدم[ةه] (ال)?عملاء|كول ?سي?نتر|رعاي[ةه] (ال)?عملاء|مركز (ال)?اتصال",
        "collections": r"|(executive|officer|specialist|associate) \((accounts (receivable|payable)|billing)\)|تحصيل|محصل|accounts (receivables|payables) (advisor|adviser|analyst|specialist|associate|officer)",
        "admin": r"|(executive|officer|specialist) \(administration\)|virtual assistant|transcription (agent|specialist)|[اأإآ]دخال (ال)?بيانات|مدخل(ي|[ةه])? بيانات|سكرتير|\b[اأإآ]داري\b|شؤون [اأإآ]داري[ةه]",
        "operations": r"|operational officer|\bdispatcher\b|(workforce|\bwf) (planner|scheduler|coordinator)|لوجست|مشتريات",
        "data_analyst": r"|\blidar\b|\bannotat(?:ion|or)|تحليل (ال)?بيانات|محلل (ال)?بيانات",
        "business": r"|محلل [اأإآ]عمال",
        "software": r"|software (qa|quality)|testing automation|\bapex (developer|engineer)|" + _NOT_SOFTWARE + r"\bdeveloper\b|\bsap\b.*\bassociate\b|(software|salesforce) testing|^\W*testing engineer\W*$|مبرمج|مطور|مهندس برمجيات|\bodoo\b",
        "it": r"|^\W*it\W*$|\bit (network|systems?) |linux admin|\b[o0]365 admin|network technician|\bit assistant|\bjunior it\b|\bit junior|windows administrator|help ?desk|دعم فني|تكنولوجيا المعلومات|تقني[ةه] المعلومات|مهندس شبكات|فني (كمبيوتر|حاسب|شبكات)",
    },
    title_drops=(("senior", re.compile(_AR_SENIOR)), ("senior", re.compile(_PAST_JUNIOR, re.I)), ("sales", re.compile(_AR_SALES)),
                 ("hr", re.compile(r"موارد بشري[ةه]|توظيف")), ("excluded-title", re.compile(_AR_OTHER_JOBS)),
                 # "3D Visualization Coordinator": interiors, not BI. The rest: trades that share a lane's words
                 ("excluded-title", re.compile(
                     r"^(?!.*(?:data|annotat|lidar)).*\b3d\b|rendering|\blab analyst|microbiolog|audit (&|and) assurance|investor relations|\bir analyst|analytical technical services|\bfield data collect|food (and|&) beverage|"
                     r"\bfm coordinator|medical devices?\b|signalling|interlocking|\bgsm-r\b|video creator|airbnb|vacation rental|"
                     r"محلل معمل", re.I)),
                 # an internship outside the lanes, whatever word of a lane it carries ("Sustainability & CSR")
                 ("graduate-other-discipline", re.compile(
                     r"^(?=.*\b(intern|internship|trainee|training)\b).*\b(qc|content creation|video editing|whs|csr|sustainability|"
                     r"manufacturing|creative|marine|specification)\b", re.I))),
    partner_desk=True,
    grad_exclude=r"|\bproduction\b|journalis|public relations|media buy|agricultur|veterinar|textile|supply planning",
    female_words=r"|\bلل[اأإآ]ناث\b|\b[اأإآ]ناث\b|\b[اأإآ]نس[ةه]\b|\b[اأإآ]نسات\b|\bسيدات\b|\bبنات\b|\bفتيات\b|\bسكرتير[ةه]\b|\bموظف[ةه]\b",
    any_gender_words=r"|\bذكور\b|الجنسين|\bشباب\b|\bرجال\b",
    female_stated=r"|[اأإآ]ناث فقط|لل[اأإآ]ناث فقط|للسيدات فقط|للبنات فقط",
    # "transportation for ladies", "females' shifts end at 9 PM": how call centres here get staff home
    female_not_asked=r"|transport|door[- ]to[- ]door|drop[- ]?off|\bshifts?\b|\bbenefits?\b|مواصلات|انتقالات",
    agencies=r"|employment solutions|\bon[- ]hire\b|hire ?hangar|scale army|migrationit|\btawzef\b|connectalents|leadintop|allshore|"
             r"\bnokhc\b|\bhr hub\b|human capital|unitriteam|\butt\b|cross border talents|\bethics hr\b",
    junior_words=r"|\bgrads\b",
    fresh_words=r"|\bgrads only\b|\bunder ?grads?\b|\bundergraduates\b|\bgap year\b|حديث[ىي]? التخرج|(?:بدون|لا يشترط|لا تشترط) (?:ال)?خبر[ةه]",
    student_re=re.compile(r"summer (?:training|trainee|student)|student (?:program|training)|work experience program|"
                          r"تدريب (?:صيفي|عملي|ميداني)|فرص[ةه] تدريب", re.I),
    language_title_re=re.compile(r"\b(?:fr|de|es|pt|nl) ?/ ?en\b|\ben ?/ ?(?:fr|de|es|it|pt|nl)\b|\b(?:" + _OTHER_LANGUAGES + r")\b" + _NOT_A_LANGUAGE, re.I),
    language_choice_re=re.compile(r"\b(?:english|arabic) or\b|\bor (?:english|arabic)\b", re.I),
    language_desc_re=re.compile(
        r"(?:\bfluen\w*|\bnative|proficien\w*|\bexcellent|command of|mother tongue|bilingual)[^.\n;:]{0,40}\b(?:" + _OTHER_LANGUAGES + r")\b" + _NOT_A_LANGUAGE + r"|"
        r"\b(?:" + _OTHER_LANGUAGES + r")\b" + _NOT_A_LANGUAGE + r"[^.\n;]{0,25}(?:speaker|speaking|\bfluen\w*|\bnative|proficien\w*|\b[bc][12]\b|required|mandatory|"
        r"is a must|language skills|skills)",
        re.I),
    language_plus_re=re.compile(r"\bplus\b|advantage|preferred|preferab|\basset\b|bonus|desirable|nice to have|beneficial|optional|"
                                r"\bor (?:arabic|english)\b|english or\b", re.I),
    desc_drops=(
        # pre-sales and phone sales under an analyst's or engineer's title; a laboratory, a farm auditor
        ("core", "sales", re.compile(r"work closely with a sales representative|support the sales organi[sz]ation|"
                                     r"focus on (?:sales|selling) and up-?selling", re.I), 600),
        ("core", "other-discipline", re.compile(r"stability samples|review of farms", re.I), 600),
        (None, "other-discipline", re.compile(_MEDICAL_DEGREE, re.I), 6000),
    ),
    marks=(
        # shown and ranked lower, not dropped: whether to answer such an ad is the reader's to say
        Mark("reserved", "for people with disabilities", r"(?:people|persons?|candidates?) with disabilit|disability hiring|\bpwds?\b|"
             r"ذوي (?:الهمم|الاحتياجات|ال[اأإآ]عاق[ةه])", weight=-1.5, title_only=True),
        Mark("students_only", "for current students",
             r"open to: student\.|students? only|(?:currently|presently) (?:enrolled|studying|pursuing|a student)|(?:undergraduate|final[- ]year|penultimate[- ]year|"
             r"senior[- ]year|(?:3rd|4th|third|fourth)[- ]year) students?|must be (?:a |an )?(?:\w+ ){0,2}(?:student|enrolled)|"
             r"enrolled (?:in|at) (?:a |an )?(?:\w+ ){0,3}(?:university|college|bachelor|degree)", weight=-1.5,
             unless=r"(?:fresh|recent|new)(?:ly)?[- ]grad|graduates? (?:are )?(?:also )?(?:welcome|eligible)|or (?:a )?(?:recent |fresh )?graduates?\b|"
                    r"students?(?:,)? (?:and|or|&|/) (?:\w+ )?graduates?"),
    ),
    local_years_re=re.compile(
        _YEARS_IN + r"|"
        r"\b(?:[1-9]|1[01])\s*(months?)\s*(?:to|-|–)\s*(\d{1,2})\s*(?:years?|yrs?)\b|"
        r"(?<!outs for at least )\b(one|two|three|four|five|six|seven|eight|nine|ten)\b\s*(?:\(\d{1,2}\)\s*)?\+?\s*(?:(?:-|–|to)\s*"
        r"(two|three|four|five|six|seven|eight|nine|ten)\s*)?(?:\(\d{1,2}\)\s*)?(?:or more\s*)?\+?\s*years?\b|"
        # "3 سنوات", "من 1 الى 3 سنوات", "سنتين", "سنة"
        r"(?<![\d.,])(\d{1,2})\s*(?:-|–|[اأإآ]لى)\s*(سنتين|سنتان|عامين|سن[ةه]|عام)(?!\w)|"
        r"(?<!حتى )(?<![\d.,])(\d{1,2})\s*(?:(?:-|–|:|[اأإآ]لى|ل)\s*(\d{1,2})\s*)?(?:سنوات|سنين|سن[ةه]|[اأإآ]عوام|عام)(?!\w)|"
        r"(?<!حتى )(?<!\w)(?<!\d )(سنتين|سنتان|عامين|سن[ةه]|عام)(?!\w)", re.I),
    local_numbers=dict({w: n for n, w in enumerate("one two three four five six seven eight nine ten".split(), 1)},
                       **{"month": 0, "months": 0, "سنة": 1, "سنه": 1, "عام": 1, "سنتين": 2, "سنتان": 2, "عامين": 2}),
    local_experience_re=re.compile(r"experience|خبر[ةه]|" + _YEARS_IN, re.I),
    aliases={
        # one employer read from two career sites (config/egypt/employers.yaml): the job sites know one name
        "pwc graduates": "pwc", "pwc middle east": "pwc", "visa early careers": "visa", "ncr atleos internships": "ncr atleos",
        "unilever early careers": "unilever", "dxc luxoft": "dxc",
        "vodafone egypt telecommunications": "vodafone", "sutherland global": "sutherland", "nestle egypt": "nestle",
        "teleperformance": "tp", "teleperformance egypt": "tp", "tp egypt": "tp",
        "vodafone egypt": "vodafone", "vodafone intelligent solutions": "vodafone", "vois": "vodafone", "_vois": "vodafone",
        "etisalat egypt": "e&", "etisalat misr": "e&", "e& egypt": "e&", "etisalat by e& egypt": "e&",
        "commercial international bank": "cib", "commercial international bank cib": "cib", "cib egypt": "cib",
        "national bank of egypt": "nbe", "arab african international bank": "aaib",
        "qatar national bank alahli": "qnb", "qnb alahli": "qnb", "qnb al ahli": "qnb",
        "fab misr": "fab", "fabmisr": "fab",
    },
    qualifiers=frozenset({"cairo", "alexandria"}),
)
