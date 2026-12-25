"""Which country this process collects jobs for, and what is different there.

One process, one country: the environment variable COUNTRY ("uae" when it is not set, or "egypt") is
read once, when this module is first imported, and the rest of the engine takes the places, the words
and the switches of that country from ACTIVE. Everything not named here is the same everywhere: the
lanes, the seniority rules, the years of experience, the ranking, the order of the lists.

The UAE's files stay where they always were (data/ and config/). Another country has a folder of its
own in both (data/egypt/, config/egypt/) and a module of its own (engine/country_egypt.py), loaded only
when that country is asked for. To add one: a line in OTHERS below, that module, its two config files,
and a workflow like .github/workflows/collect-egypt.yml.

Standard library only, and no other module of the engine is imported here.
"""
import importlib
import os
import re


class Mark:
    """Something a posting says that the reader should know and no rule decides: a flag on the row, a
    phrase in its Notes and, where it makes the role a worse fit, points off its score."""

    def __init__(self, flag, note, pattern, weight=0.0, unless=None, title_only=False):
        self.flag, self.note, self.weight, self.title_only = flag, note, weight, title_only
        self.pattern = re.compile(pattern, re.I)
        self.unless = re.compile(unless, re.I) if unless else None

    def on(self, title, desc):
        text = title if self.title_only else title + "\n" + desc
        return bool(self.pattern.search(text)) and not (self.unless and self.unless.search(text))


class Country:
    """The defaults are the UAE's, the first country: no extra words and no switch turned."""

    folder = ()               # the country's own folder under data/ and config/
    # switches
    internships = False       # True: internships and student placements are kept
    nationals = True          # False: no "UAE nationals only" rules
    visa = True               # False: no visa or sponsorship rules (nobody needs one to work there)
    remote = False            # True: the wider net keeps remote roles (no work visa hangs on an office)
    trust_own_sites = False   # True: a title that names another country is believed only on a job site
    newest_repost = False     # True: of an employer's several ads for one job, the newest gives the row its link and date
    text_search_pages = 25    # Workday, where an employer offers no location filter for the country: the pages of a
    #                           text search read instead (0 = not even one when its country filter lacks the country)
    # words added to the engine's patterns; each is a regex tail ("|word|word") or empty
    lane_words = {}           # family -> words of its titles
    title_drops = ()          # (rejection reason, pattern): titles out for good, in the country's language
    grad_exclude = ""         # more disciplines a graduate or internship title is dropped for
    female_words = any_gender_words = female_stated = ""
    female_not_asked = ""     # words that make a mention of women a benefit, not a condition
    partner_desk = False      # True: "Partner Care Advisor" is a service desk, not a firm's partner
    fresh_words = junior_words = ""
    agencies = reposters = ""
    aliases = {}              # employer spellings that are one employer
    qualifiers = frozenset()  # words job sites add to an employer's name
    # patterns of its own, or None
    student_re = None         # placements whose titles do not say "intern" ("Summer Training"), where internships are kept
    language_title_re = None  # a title that asks for another language without saying "speaker"
    language_choice_re = None  # ... unless English or Arabic is offered as the other choice
    language_desc_re = None   # a description that requires one
    language_plus_re = None   # ... unless it is only an advantage
    market_re = None          # another country in a title as the market served, not the place of work
    local_years_re = None     # years written in words or in the country's language: (number)(top of a range)
    local_numbers = {}        # what its words count ("five": 5, "سنتين": 2)
    local_experience_re = None  # the word near it that says the years are experience
    # what a description says that makes its title another job: (track or None for both, rejection reason, pattern,
    # how many of its first characters are read)
    desc_drops = ()
    marks = ()
    fold = 0                  # latest.md shows at most this many roles of one lane at one employer (0 = all of them)

    def __init__(self, **kw):
        for name, value in kw.items():
            setattr(self, name, value)

    @property
    def data_label(self):
        return "/".join(("data",) + tuple(self.folder))

    def facts_text(self):
        """The country's own words that decide what a description says: part of the version of the facts
        cached from it (engine.util.FACTS_VERSION), so that changing one reads those pages again."""
        parts = [rx.pattern for rx in (self.language_desc_re, self.language_plus_re, self.local_years_re,
                                       self.local_experience_re) if rx] + [self.female_not_asked, str(sorted(self.local_numbers.items()))]
        parts += ["%s %s %s %d" % (track, reason, rx.pattern, reach) for track, reason, rx, reach in self.desc_drops]
        parts += ["%s %s %s" % (m.flag, m.pattern.pattern, m.unless.pattern if m.unless else "") for m in self.marks]
        return "\n".join([self.key] + parts)


# ---------------------------------------------------------------- the United Arab Emirates

UAE_CITY_NAMES = {"abudhabi": "Abu Dhabi", "dubai": "Dubai", "sharjah": "Sharjah", "ajman": "Ajman",
                  "alain": "Al Ain", "fujairah": "Fujairah"}
UAE_CITY_RE = re.compile(
    r"dubai|abu ?dhabi|sharjah|\bajman\b|ras al[ -]?khaimah|fujairah|umm al[ -]?quwain|\bal ain\b",
    re.I,
)


def _uae_city(location):
    m = UAE_CITY_RE.search(location)
    if not m:
        return "UAE"
    return UAE_CITY_NAMES.get(m.group(0).lower().replace(" ", ""), m.group(0).title())


UAE = Country(
    key="uae",
    label="UAE",
    # what a job site or a career system is asked for
    place_name="United Arab Emirates", place_code="AE", bayt_place="UAE", amazon_code="ARE", jobspy_country="UNITEDARABEMIRATES",
    place_re=re.compile(
        r"united arab emirates|\bu\.?a\.?e\b|\bae-[a-z]|dubai|abu ?dhabi|sharjah|\bajman\b|ras al[ -]?khaimah|"
        r"fujairah|umm al[ -]?quwain|\bal ain\b|jebel ali|musaffah|mussafah|ruwais|\bdifc\b|\badgm\b|"
        r"دبي|أبوظبي|ابوظبي|الإمارات|الامارات|الشارقة",
        re.I,
    ),
    city_re=UAE_CITY_RE,
    city_of=_uae_city,
    # left out when two titles are compared
    title_noise_re=re.compile(r"\b(uae|united arab emirates|remote|hybrid|on-?site)\b"),
    # A place outside the UAE named in the title ("IAM Business Analyst - Riyadh, KSA") when the
    # listing's location field says Dubai: aggregators often attach the poster's office instead.
    # Cities count only in location position, since some are also first names ("Lab of Dr. Riyadh A.").
    elsewhere_re=re.compile(
        r"\b(ksa|saudi|qatar|bahrain|kuwait|oman|egypt|lebanon|morocco|pakistan|india)\b|"
        r"\b(riyadh|jeddah|dammam|khobar|doha|manama|muscat|cairo|amman|jordan|beirut|karachi|lahore|"
        r"bengaluru|bangalore|hyderabad|mumbai|london|singapore)\b(?=\s*([-–,)/&|]|$))",
        re.I,
    ),
    # Signatures that are only a place word: "Dubai Holding" signs as "dubai", "Emirates" as "emirates", and
    # so would "Dubai Global Services LLC" and "Emirates Tech Services". For these the whole name must match.
    place_sigs=frozenset({"dubai", "emirates", "abu", "sharjah", "ajman", "uae", "gulf", "arabian", "al"}),
)


# ---------------------------------------------------------------- the others

OTHERS = {"egypt": "Egypt"}  # key -> label; its folder is its key, its words are in engine/country_<key>.py
# every country by name, enough to find its files (tools/workday_from_pc.py, the links between the lists)
COUNTRIES = dict({"uae": UAE}, **{key: Country(key=key, label=label, folder=(key,)) for key, label in OTHERS.items()})

_asked = os.environ.get("COUNTRY", "").strip().lower() or "uae"
if _asked not in COUNTRIES:  # never fall back to another country's files
    raise ValueError("COUNTRY=%s: one of %s" % (_asked, ", ".join(COUNTRIES)))
if _asked == "uae":
    ACTIVE = UAE
else:
    ACTIVE = COUNTRIES[_asked] = importlib.import_module("%s.country_%s" % (__package__, _asked)).COUNTRY
