# 🏙️ uae-job-engine

**A tiny robot that job-hunts in the UAE and Egypt while you sleep.**

| 🇦🇪 **[The UAE's list](data/latest.md)** | 🇪🇬 **[Egypt's list](data/egypt/latest.md)** |
|---|---|
| graduate programmes, no internships, visa rules on | internships and graduate programmes, no visa rules |

Twice a day for each country, a free GitHub Actions run visits employer career sites and job boards, collects every opening it can find, keeps the junior roles in data, BI, AI/ML, software and IT plus a wider net of customer-service, operations, admin and collections roles, and writes a tidy list of what's left. No servers, no accounts, no logins, no cost.

On a typical day it reads **~10,000 postings** for the UAE alone and keeps **a few hundred roles** worth looking at.

> Built for one person's job search, shared so you can fork it for yours: another city, another country, another career. 🍴

---

## 🤔 Why this exists

Job boards only show part of the market. Many big employers (banks, telcos, airports, government-linked companies) post openings on their own career systems: Oracle, Workday, SuccessFactors, Phenom and friends. Search engines index those pages poorly, and the roles often never reach LinkedIn.

Every one of those career sites is backed by a public listing (JSON, RSS or plain HTML) that the site's own job search uses. This project reads those listings directly, politely, and puts everything in one place.

## 📬 What you get

Everything lands in [`data/`](data) for the UAE and in [`data/egypt/`](data/egypt) for Egypt: the same files in both, refreshed after every run of that country.

| File | What it is |
|---|---|
| [`latest.md`](data/latest.md) | 📋 A status panel, then two readable tables, the data and tech roles and the wider net, each newest posting first and best fit first within a day. Start here. |
| [`latest.json`](data/latest.json) | 🤖 The same list, machine-readable (handy for a digest email or a chatbot) |
| [`health.json`](data/health.json) | 🩺 Which sources worked this run, how many jobs each returned, which were blocked, and what each job-site search query brought (`by_query`) |
| `direct_links.json` | 🧭 The employers' own job systems behind the roles the job sites showed, counted over 30 days: the next employers worth collecting directly |
| `streaks.json` | 📈 Failed runs in a row per source, so a source that keeps failing stands out from a one-off |
| [`rejected_sample.json`](data/rejected_sample.json) | 🗑️ Up to 60 dropped UAE roles per reason, for tuning the filters. A role dropped for its description carries the sentence that decided it (`why`) |
| `history/<date>.json` | 📅 Roles first seen on that day |
| `latest_workday.md`, `latest_bayt.md` | 🏠 Workday's and Bayt's roles, read from the owner's PC because both refuse GitHub's servers (see "Where it looks"; Egypt has no Bayt file). Files of their own: the run above doesn't write them. `pc_roles.json` holds the same roles as records, which the run merges into `latest.json` and `latest.md` |
| `seen.json`, `detail_cache.json` | 🧠 Memory between runs: what's been seen, and what each job page said |

`latest.md` opens with a status panel:

> **Sources:** 102 of 103 answered · **Blocked:** jobspy:linkedin, 1 of 8 queries blocked · **LinkedIn pages:** 15 of 15 new roles read; 2 dropped after reading (2 3+ years) · **New roles in the last 7 days:** 187 from Indeed and LinkedIn; 20 from employer sites and boards

and then the list. A few rows:

| # | New | Role | Employer | City | Lane | Posted | Found on | Notes |
|---|---|---|---|---|---|---|---|---|
| 1 | 🆕 | Marketing & Business Insights Junior Analyst | Medtronic | Dubai | BI / reporting | 2026-11-12 | workday + linkedin | entry level |
| 2 | 🆕 | Junior Full Stack Developer [L1] | Alef Education | Abu Dhabi | Software / backend | 2026-11-12 | indeed | asks 1 yr; [employer site](https://example.com) |
| 3 | | Data Analyst – Databricks AI/BI & FinOps | Etihad | Abu Dhabi | Data analyst | | linkedin + indeed | |

Each record in `latest.json` carries: `key, title, employer, sector, city, location, family, cv, seniority, url, source, source_type, posted, age_days, min_years, flags, first_seen, last_seen, is_new, score, snippet`. These field names are kept stable on purpose, so anything reading the file keeps working. In Egypt's list `flags` can also hold `internship` and `students_only`. Beside them since 13 December 2026: `max_years` (the top of a range such as "1 to 3 years"), `named_employer` (true for a role from an employer's own job system or board, or posted under an employer [`config/employers.yaml`](config/employers.yaml) names), and the flag `unverified` (nobody read the posting's own words). The rows are in the order of `latest.md`'s tables: newest date first, never an older row above a newer one. Newer fields are added beside them: `seen_on` (every site the job was found on), `apply_url` (the employer's own posting, when a job site named it) and `track` (`core` for the data and tech lanes, `wide` for the wider net). `summary.status` holds the status panel's numbers.

The **Notes** column says what the posting itself gave away: how many years it asks for, `entry level` when it welcomes newcomers, `LinkedIn says mid-senior`, `UAE nationals preferred`, `agency or unnamed employer`, in Egypt `internship` and `for current students`, a link to the employer's own posting when Indeed named one, and `last seen N days ago` on a role that is kept although no run has seen it since (it may have closed).

## ⚙️ How it works

```mermaid
flowchart LR
    A[Employer career systems<br/>Oracle, Workday, Phenom,<br/>SuccessFactors, Avature...] --> C
    B[Startup boards<br/>Greenhouse, Lever, Ashby,<br/>Workable, Pinpoint, Teamtailor] --> C
    J[JobSpy, once a day<br/>LinkedIn, Indeed] --> C
    C[Collect<br/>~10,000 postings] --> F{Filters}
    F -->|right country? junior? right lane?| D[Read full descriptions<br/>employer pages, new LinkedIn roles<br/>nationals-only? 3+ years?<br/>no visa sponsorship?]
    D --> R[Merge duplicates and rank]
    R --> O[UAE: data/latest.md<br/>Egypt: data/egypt/latest.md]
```

**Two countries, two workflows, one engine.** A run collects for one country, named by the environment variable `COUNTRY` (`uae` when it isn't set). What differs between countries, from city names to whether internships count, is in one file, [`engine/country.py`](engine/country.py); the filters, the ranking and the readers are shared. The UAE's workflow is [`collect-jobs`](.github/workflows/collect.yml), Egypt's is [`collect-egypt`](.github/workflows/collect-egypt.yml), and both run the steps in [`run-country.yml`](.github/workflows/run-country.yml). They are separate on purpose: a failure in one never costs the other, and either can be switched off by itself (Actions tab → the workflow → "…" → *Disable workflow*).

**One job, one row.** The same opening often appears on several sites, with the employer spelled differently ("Etihad" / "Etihad Airways", "Amazon" / "Amazon.com"), the title reworded ("Databricks Data Analyst" / "Data Analyst – Databricks"), a different city, or an agency's fresh reference code. Jobs are matched on fingerprints of the employer and the title that ignore all of that, so each job shows once, with every site it was found on, and a repost isn't announced as new.

| UAE (Dubai time) | Egypt (Dubai time) | What runs |
|---|---|---|
| Around 05:00 (first wake-up after 00:30) | Around 05:30 (first wake-up after 00:30) | ☀️ Career systems only |
| Around 12:30 (first wake-up after 12:00) | Around 14:30 (first wake-up after 14:00, which is noon in Cairo in winter) | 🌤️ Full run: every career system, the job sites, and every 6 days a probe that looks for new startup boards |
| On a push that touches it | On a push that touches it | 🔧 Career systems only, so testing a change never doubles the LinkedIn and Indeed queries |

**Why "around" and "first wake-up after"?** GitHub starts scheduled runs late: 4.5 to 8 hours after the cron time for this repository in November 2026, once more than 10. A cron line can't say when a run happens. Waking every half hour doesn't help either: GitHub keeps only one waiting start per cron line, and a half-hourly line was started once in 11 hours. So each workflow has five cron lines a day, placed where their starts have landed so far, and a tiny script ([`engine/when.py`](engine/when.py)) decides from the clock what a wake-up does: the first one after `systems_after` reads the career systems, the first one after `full_after` does the full run, and the spare ones exit within seconds without touching any site. Both values sit at the bottom of each country's workflow file, in Dubai time. The job sites are never searched twice within 12 hours, and a full run that was missed altogether is made up at the next wake-up. A full run that fails after it has searched them leaves word of that (`when.py --searched`), so the next wake-up refreshes the list from the career systems instead of searching a second time.

**Why midday?** Postings appear during the working day: in a sample of 443 UAE postings on Indeed (November 2026), 6% were posted before 05:00, 28% before 12:00, 54% before 15:00 and 82% before 18:00. A search before dawn finds yesterday's jobs. A midday run still finishes before an early-afternoon digest; if you read your list in the evening, a run around 17:00 catches four fifths of the day's postings the same day (move the cron lines about seven hours ahead of the time you want, then watch where the starts land).

**Saturdays:** Workday does its weekly maintenance on Saturday morning UTC, right when the full run starts, so its employers show as failing in that run. Their roles are carried over and read again by the next run.

A full run takes up to a quarter of an hour (most of it the slow LinkedIn page reading); a career-systems-only run about three minutes, most of it Workday, whose employers are asked one after another.

## 🕵️ Where it looks

| System | Employers |
|---|---|
| **Oracle Recruiting Cloud** | ADIB, Emirates NBD, Emirates Islamic, FAB, Mashreq, du, e&, Emaar, DP World, Dubai Airports, AD Ports, NMC, PureHealth, SEHA, SSMC, Aster, KPMG Lower Gulf, Dell, Oracle |
| **Workday** | Mastercard, Salesforce, HP, Shell, Baker Hughes, KBR, GSK, AstraZeneca, Novartis, Pfizer, Philips, Coca-Cola, Thomson Reuters, Rolls-Royce, Cleveland Clinic Abu Dhabi, Medtronic, Accenture, DXC Technology, Cigna, GE Vernova, GE HealthCare, NVIDIA, Snap |
| **Phenom** | ADCB, G42, Majid Al Futtaim, ADNOC |
| **SAP SuccessFactors** | EY, PwC Middle East, Al-Futtaim |
| **Avature** | Dubai Holding |
| **Jibe (iCIMS)** | M42, Schneider Electric |
| **Attrax** | talabat |
| **Own feeds** | Emirates Group (Emirates, dnata), Amazon (UAE only), Deriv |
| **Startup boards** | Careem, Tamara, Tabby, Chalhoub, Property Finder, Ziina, Checkout.com, qlub, dubizzle, Aldar, Yassir, Kraken, Fuse Energy, Brain Co., Easygenerator, Esri, Deliveroo, Bybit, OKX, Cohere, OpenAI, ElevenLabs and more |
| **JobSpy** (no login) | Indeed (20 searches a day) and LinkedIn (6, 20 to 40 seconds apart), plus up to 20 LinkedIn job pages. Bayt (4, from the owner's PC) is switched off since 24 December 2026. 26 searches a day in total, under a limit of 30 |

**In Egypt** ([`config/egypt/employers.yaml`](config/egypt/employers.yaml), about 200 sources): **Taleo** (CIB, e& Egypt, GB Corp, NBE), **Oracle** (Raya, Beltone, Mashreq, Marriott, Hilton, Honeywell and more), **Phenom** (Orange, Allianz, DHL, Majid Al Futtaim, P&G), **Eightfold** (Vodafone and VOIS, Microsoft, Ericsson, HSBC), **SuccessFactors** (Alstom, Capgemini, EY, PwC), **Siemens**, **IBM**, **Amazon**, call-centre firms' own sites (Sutherland, Concentrix, TTEC), the own sites of talabat, Accor, Danone, SAP, Deloitte, Aramex and Rabbit, **Recruitera** (Paymob, Cartona, Hassan Allam and more), about 95 boards of startups and small companies (Greenhouse, Lever, Ashby, Workable, Teamtailor, Zoho Recruit, Manatal, Breezy, Recruitee, JazzHR, BambooHR), 21 **Workday** employers read from the owner's PC, 4 job-site searches a day (3 Indeed, 1 LinkedIn) and two Egyptian boards read once a day: **Wuzzuf**, the country's largest (its newest-first listing, about 9 pages; its robots.txt disallows keyword search, so there is none), and **Egyincs**, internships and graduate programmes. Of these two only a title, an employer, a place, a date and a link are written here, never a posting's text (`PRIVATE_TEXT` in [`run.py`](run.py)). The readers that came with Egypt are in [`engine/portals.py`](engine/portals.py) and [`engine/job_boards.py`](engine/job_boards.py).

**Workday and Bayt from a PC.** Since 16 November 2026 Workday answers "too many requests" to the servers GitHub runs this collector on, at the first request of every run, while it answers a home connection; Bayt answered 403 to every search from those servers (10-13 November) and answers a home connection too. The collector records the refusal and doesn't route around it: no proxy, no other network, no changed headers. Instead, [`tools/workday_from_pc.py`](tools/workday_from_pc.py) lets the repository's owner read both from their own PC with the same filters: Workday with the same client, the same User-Agent and one request every 2 seconds, and the four Bayt searches listed under `pc_bayt` in [`config/search.yaml`](config/search.yaml), 8 to 15 seconds apart, without the date filter that Bayt's robots.txt disallows. Bayt's result cards state the years of experience and the career level, and the filters use those. With `--publish` it first brings its checkout up to date with `origin/main` (so it always reads with the newest filters), then reads the UAE, commits its three files, `data/latest_workday.md`, `data/latest_bayt.md` and `data/pc_roles.json`, and pushes them, and then does the same for Egypt (`data/egypt/latest_workday.md`, `data/egypt/pc_roles.json`), so that a slow second country never costs the first one its push. Those pushes don't start a run; a git step that fails is tried again. The country's next run merges the roles in `pc_roles.json` into `latest.json` and `latest.md` as rows of their own sources, new on the day they join the list, as long as the PC's read is at most 3 days old (`PC_FRESH_DAYS`); after that they age out like any row whose source didn't run, and `pc:workday` or `pc:bayt` shows as failing in the status panel. On a day when the collector's own run did read Workday, the script asks Workday nothing. It runs only on days that PC is on, so a file can be a day or two old: its first lines say when it was read.

**Bayt is switched off since 24 December 2026.** From 11 December it refused the owner's PC too (a 403 "blocked" once, then a connection timeout on every search), so `pc_bayt` in [`config/search.yaml`](config/search.yaml) is empty: the script reads Workday only, `latest_bayt.md` keeps its last read (9 December), and the status panel says Bayt is not searched. To try it again, put the four searches back under `pc_bayt`.

To run it by itself on Windows, use ONE scheduled task with ONE daily trigger. First look for one that already runs the script, and keep it if there is one (a second task would read Workday twice and run Bayt's searches twice, past the 30 a day):

```powershell
Get-ScheduledTask | Where-Object { $_.Actions.Arguments -like "*workday_from_pc*" } | Format-List TaskName, State, @{n="Args";e={$_.Actions.Arguments}}
```

If there is none, register it once, from a checkout kept only for this job (set the four values in the first line). `$py` is the `pythonw.exe` of the Python environment that has `requirements.txt` installed (a venv's `Scripts\pythonw.exe`), not whatever `pythonw.exe` is on PATH. The repository is public, so commit with your GitHub no-reply address, never a personal one. "Start when available" catches up after a day the PC was off, so no log-on trigger is needed:

```powershell
$repo = "C:\path\to\uae-job-engine-pc"; $py = "C:\path\to\venv\Scripts\pythonw.exe"; $name = "<github-user>"; $email = "<id>+<github-user>@users.noreply.github.com"
$action = New-ScheduledTaskAction -Execute $py -WorkingDirectory $repo -Argument "`"$repo\tools\workday_from_pc.py`" --publish --author-name `"$name`" --author-email `"$email`" --state `"$repo\.workday-state`" --log `"$repo\.workday-state\pc.log`""
$trigger = New-ScheduledTaskTrigger -Daily -At 12:10PM
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew
New-Item -ItemType Directory -Force "$repo\.workday-state" | Out-Null
Register-ScheduledTask -TaskName "Workday roles to GitHub" -Action $action -Trigger $trigger -Settings $settings -Force
```

Check it with `Start-ScheduledTask "Workday roles to GitHub"` and read `.workday-state\pc.log`. Bayt is asked at most once a day whatever starts the task (`--force` asks again, `--no-bayt` leaves it out), and a run whose push failed has its commit put back on top and pushed by the next run. The checkout repairs itself after a run that was cut short (the PC shut down in the middle of a git step, a file changed on GitHub meanwhile); it refuses to run in one that holds anybody else's changes or commits. If Workday answers "too many requests" to the PC as well, the script stops asking for that day.

**Other job boards, checked 30 November 2026.** GulfTalent (Cloudflare) and Dubizzle (Imperva) answer a plain request with a bot check, and Naukrigulf doesn't answer one at all: the collector doesn't get past a bot check, so they aren't read. Talent.com and Careerjet disallow their search pages in robots.txt, SmartRecruiters disallows its API, and JobSpy's Glassdoor reader doesn't cover the UAE.

Some big names aren't covered, and [`config/employers.yaml`](config/employers.yaml) says why for each one. Usually it's because their robots.txt says no, their jobs sit behind a login, or they only post on LinkedIn. Those still show up through the JobSpy searches.

**Why most new roles still come from LinkedIn and Indeed.** Junior roles are a long tail: in twelve days of November 2026, the kept roles from the job sites came from 252 different employers, and 209 of those appeared exactly once. No list of employers can cover that. What a list can do is follow the market: when an employer keeps showing up on the job sites, find its own job system and read it directly, for a direct link, the full description and no dependence on a site that may refuse the next search. Two files help: `data/direct_links.json` (where Indeed's "apply on company site" links lead) and `by_query` in `data/health.json` (which searches earn their place).

## 🧹 The filters

Out of ~10,000 postings, a role survives only if:

- ✅ **It's in the UAE.** That includes titles like "Data Analyst – Riyadh, KSA" whose listing claims Dubai: those are caught and dropped.
- ✅ **It's in a target lane:** data analysis, BI, data science, AI/ML, data engineering, product, business analysis, software/backend, IT, or a graduate programme; or in the wider net (below). Internships are out: employers in the UAE don't sponsor a work visa for them, while some graduate and trainee programmes do.
- ✅ **It isn't senior.** Director, head, VP and principal titles are always out. Senior, lead and manager titles are out unless the title also says junior, graduate, trainee or similar ("Senior Associate" counts as senior). A second level counts as senior too: "Data Analyst II", "Engineer 2", "[L2]", "Tier 2". The first level stays ("Engineer I", "L1").
- ✅ **It isn't a lookalike.** Audit, tax, nursing, design, frontend/mobile and similar roles are dropped, and so are talent pools, career fairs, "for future openings" ads and open applications. Finance and compliance titles survive only if they're clearly technical ("AML Data Analyst" stays).
- ✅ **It's still open.** Job-site postings (LinkedIn, Indeed) older than 21 days are dropped; employer and board postings older than 120 days too (those are evergreen ads, not openings), except graduate programmes and trainee roles: one still on its employer's own site is still open. Anything older than 30 days ranks lower.
- ✅ **The full description passes:**
  - Roles open only to UAE nationals are dropped. "Nationals preferred" roles are kept, flagged and ranked lower.
  - Roles asking for 3 or more years of experience are dropped (`MAX_YEARS` in [`run.py`](run.py)); roles asking for up to 2, or naming no number, stay. The number is the first requirement the posting states: in "6-8 years of experience, including at least 2 years in ..." it is 6, not 2. "Up to 7 years" is a ceiling, not a requirement, and doesn't count.
  - Roles that say they won't sponsor a visa are dropped, and so is a title that asks for the candidate's own or family visa ("Data Entry - Mandatory: Own Visa").
- 🧺 **The wider net** is a second list for someone who needs a job soon: customer service and call centre (airport passenger services included), operations and logistics (shipping, customs, procurement, inventory, planning, e-commerce operations, onboarding, trust and safety), admin and back-office work, and collections with accounts receivable, payable and billing. It has rules of its own (`wider_net` in [`engine/util.py`](engine/util.py)):
  - Out: every selling role (`SALES_RE`): any title that says sales, and the jobs that sell under other names, such as account managers, business development, telesales and lead generation, a bank's relationship officers, personal-banking and finance-product advisers, property, insurance and travel consultants, and retention desks. A data role about sales stays in the data and tech list ("Sales Analyst").
  - Out: roles for experienced people: a rank ("Team Leader", "Supervisor"), a title that itself asks for experience ("Collection Officer - Bank Experience Must"), and any posting that asks for a number of years, even one (`WIDE_MAX_YEARS` in [`run.py`](run.py); a named employer may ask for one year, `WIDE_NAMED_MAX_YEARS`), or that the site itself labels mid-career (LinkedIn's "Mid-Senior level", Bayt's "Mid Career"). A posting that names no number stays.
  - Out: HR and recruitment work of any kind (`HR_RE`), which asks for HR experience. A data role about HR stays in the data and tech list ("HR Data Analyst").
  - Out: the shop floor, field and commission-only work, contracts of a few months, part-time, temporary and remote roles (no work visa comes with those), errand jobs, receptionists, and coordinators of a specialist field ("Radiology Coordinator").
  - Kept: walk-in interviews, which is how call centres hire. For a data or tech role a walk-in day is a general hiring event and stays out.
  - An analyst, an engineer or a support desk stays in the data and tech list, whatever else its title says.
  - Out since 13 December 2026: ads open to one gender only (`gender-restricted`; the words are in `FEMALE_RE`, edit them for the ads you can't answer), and service titles whose description opens with selling ("Customer Service" that starts "Telesales Representative").
  - Within a day, roles at named employers come before the others.
  - Both tables are sorted by posting date, newest first, and by fit within a day, so a role posted today is at the top whatever its rank, and one an employer posted two months ago sits low even on the day it is first found. A posting without a date counts from the day it was first seen, shown as "seen" in the Posted column.
- 🗣️ **Another language.** A title that asks for a language other than English or Arabic ("Customer Service Agent - Russian Speaker") is dropped; "Russian or Arabic" stays. `OTHER_LANGUAGE_RE` lists the languages: edit it for the ones you speak.
- 🚫 **Reposting sites are out.** Joblet-AI and Jobgether repost other companies' vacancies under their own name, most of them remote roles nobody in the UAE stands behind (`REPOSTER_RE`).
- 🗓️ **A role stays for 7 days after it was last seen** (`KEEP_DAYS`). The job sites return only the newest postings of the last three days, so a role used to vanish from the list while it was still open. Now a job-site role stays a week after the searches last returned it, with `last seen N days ago` in Notes, and so does a role whose source failed. Not kept: a role its employer's own site stopped listing (it closed), one this run read and rejected, and one that no longer passes the rules.
- 🎓 **Graduate programmes first, within a day.** The graduate lane and any title that names a graduate programme or trainee role rank above ordinary roles of the same date; a row whose description nobody read (`unverified`: LinkedIn rows whose page was refused, postings that have no text) ranks below the ones that were checked. Rank never moves an older row above a newer one.
- 🧱 **Other trades are out of the data and tech lanes** (`other-discipline`): a title or opening lines about PLC, SCADA, ELV, MEP, fit-out, facade or civil work ("Automation Engineer" for PLCs, "Project Coordinator" for fit-out), unless the title is plainly a data, software or IT one.
- 🌱 **Junior signals.** Three roles in four name no years of experience, so the list marks the ones that say a newcomer is welcome: the posting asks for a year at most (a range that reaches past two years, "1 to 3 years", doesn't count), its words say so ("fresh graduates are welcome", "no prior experience required", "entry-level"; not "freshers please excuse"), or LinkedIn's own level label on the job page says "Entry level". Those get an `entry_level` flag and rank higher. "Mid-Senior level" on LinkedIn ranks a role lower (`mid_senior`) unless its title says junior, and "Internship", "Director" or "Executive" there drops it. One exception: LinkedIn files many graduate programmes under "Internship", so a title that says graduate or trainee stays.
- 🏷️ **Agencies are marked, not dropped.** A posting by a recruitment agency or an unnamed employer ("Confidential"; on Wuzzuf and Egyincs with the ad's number, since two hidden employers aren't one) gets an `agency` flag, shows "agency or unnamed employer" in Notes, and ranks a little lower: expect a screening call first, and often a wish for candidates already in the country. The list of agency names is `AGENCY_RE` in [`engine/util.py`](engine/util.py).
- 🔗 **LinkedIn roles get the same checks.** LinkedIn's search results come without a description, so the full run opens the public page of each LinkedIn role that's new that day: up to 20 a day, best fit first, one page at a time, 20 to 40 seconds apart. A page is read once; what it said is remembered. Jobs that another site already describes are skipped, so are titles that already say UAE nationals, and a copy of a job that came without any description takes the verdict of a copy that had one, so a nationals-only role can't sneak back in through the site that left the words out.

Every rule is pinned by a real title in [`tests/test_filters.py`](tests/test_filters.py) (500+ cases; Egypt's own are in [`tests/test_egypt.py`](tests/test_egypt.py)), so tuning one rule can't quietly break another.

### 🇪🇬 What is different in Egypt

Same lanes, same seniority rules, same years of experience (up to 2 for data and tech, none for the wider net), same order. These differ, all in [`engine/country.py`](engine/country.py):

- 🎒 **Internships and student programmes are kept**, marked `internship`. One that only takes people who are still studying is marked `for current students` and ranks lower. Internships outside the lanes (marketing, medical, production, sales, HR) are out. An internship an employer posted more than 120 days ago is dropped: last summer's stay listed long after they're over.
- 🛂 **No visa and no nationals-only rules**, and remote roles are welcome in the wider net: nobody needs a work visa here.
- 🗣️ **Another language, read twice.** Call centres in Egypt hire for German, French, Italian or Spanish, often without the word "speaker" ("English / French Bilingual"). A title or a description that requires one of them is out; "French is a plus" and "English or French" stay.
- ✍️ **Ads in Arabic.** Titles, years of experience ("خبرة لا تقل عن ٣ سنوات"), fresh-graduate and women-only wording are read in Arabic too, and years written in words ("minimum five years").
- 🌍 **"UAE Customer Care Advisor" in Cairo stays.** A country in a title is the place of work when it stands where a place does ("Accountant - Riyadh, KSA"), and the market served when it doesn't ("KSA Account"). An employer's own site is believed about where its job is; a job site isn't.
- 🏙️ **City names** are read in English and Arabic (Indeed writes القاهرة) and shown by district when the ad names one: New Cairo, Maadi, Smart Village, 6th of October.

## 🍴 Make it yours

Want this for Riyadh, London, or for marketing roles instead of data? Here's the recipe.

1. **Fork this repo.**
2. **Make it yours, not mine.** In [`engine/http.py`](engine/http.py), change `USER_AGENT` to point at *your* fork, so site owners can see who's visiting. Delete the files in `data/` to start with a clean history.
3. **Pick your employers** in [`config/employers.yaml`](config/employers.yaml). Remove the ones you don't care about and add your own (see the detective guide below).
4. **Pick your searches** in [`config/search.yaml`](config/search.yaml). Keep the daily total low (30 here: to add a search, take one out). An Indeed search is one request for up to 100 results, descriptions included; a LinkedIn search is three requests for 25 results without descriptions. `linkedin_pages` caps the LinkedIn pages read a day; 0 switches the reading off.
5. **Teach it your lanes** in [`engine/util.py`](engine/util.py):
   - `FAMILIES`: which job titles you want. The four lanes listed in `WIDE_FAMILIES` are the wider net: delete them if you only want your own field
   - `EXCLUDE_RE`, `SENIOR_HARD_RE` and friends: what to throw away
   - What belongs to a place is in [`engine/country.py`](engine/country.py): the UAE's and Egypt's city names, words and switches (internships, nationals-only, visa). For another country, write a `Country` like them, give it `config/<country>/` with its two files, and copy `collect-egypt.yml`; its list lands in `data/<country>/`

   Then update [`tests/test_filters.py`](tests/test_filters.py) with titles you've actually seen, and run the tests.
6. **Turn on Actions** in your fork (the Actions tab; forks start with scheduled workflows off). In [`.github/workflows/collect.yml`](.github/workflows/collect.yml), `full_after` and `systems_after` say after what time each run may happen, and the cron lines say when GitHub is asked to wake the workflow: watch for a few days when your fork's runs really start, then move the lines. The times are Dubai time (UTC+4); change `DUBAI` in [`engine/when.py`](engine/when.py) and [`engine/util.py`](engine/util.py) for another timezone.
7. **Wait for the first run**, then open `data/latest.md` and `data/health.json`. If the commit step fails with a permission error, check *Settings → Actions → General → Workflow permissions*.

## 🔎 Adding an employer: a little detective work

Open the employer's careers page, click through to a job, and look at the address bar or the page source. The job system usually gives itself away:

| If you see... | It's... | Add it under |
|---|---|---|
| `….oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1` | Oracle Recruiting Cloud | `oracle:` with `host` and `sites` |
| `….wd3.myworkdayjobs.com/SiteName` | Workday | `workday:` with `tenant`, `wd`, `site` |
| `phApp.ddo` in the page, URLs like `/global/en/job/123` | Phenom | `phenom:` with `base` |
| `/search/?q=&locationsearch=`, `/job/City-Title/123/` | SAP SuccessFactors | `successfactors:` with `base` |
| `….avature.net/…/JobDetail/…` | Avature | `avature:` |
| `boards.greenhouse.io`, `jobs.lever.co`, `jobs.ashbyhq.com`, `apply.workable.com`, `….pinpointhq.com`, `….teamtailor.com` | Startup boards | `boards:` with `ats` and `token` |
| `….jibeapply.com`, a page that loads `/api/jobs` | Jibe (iCIMS) | `jibe:` with `base`, and `country` for a worldwide site |

Not sure where to start? `data/direct_links.json` lists the job systems that Indeed's apply links point to, most frequent first: the host usually names both the system and the employer (`medtronic.wd1.myworkdayjobs.com`).

**⚠️ The Oracle trap.** Oracle sites have numbers (`CX_1`, `CX_1001`, ...). If you guess one that's wrong or inactive, Oracle doesn't complain: it quietly returns *another* site's jobs. So the collector refuses to guess. List the real ones with

```
https://{host}/hcmRestApi/resources/latest/recruitingCESites?onlyData=true
```

pick one whose `StatusCode` is `ORA_ACTIVE`, and check it matches the link on the employer's careers page. An entry with no `sites` fails on purpose and lists the active ones for you.

Before adding a new kind of system, check its `robots.txt`. If it says no, it's a no. 🙅

## 💻 Run it on your own machine

```bash
pip install -r requirements.txt
FULL_RUN=0 python run.py   # career systems only, about three minutes
python run.py              # everything, including JobSpy
COUNTRY=egypt FULL_RUN=0 python run.py   # the same for Egypt, into data/egypt/
python -m tests.test_filters
python -m tests.test_egypt         # Egypt's filters, and a whole run of it offline
python -m tests.test_when          # which wake-up does the full run
python -m tests.test_http          # the polite client's queues
python -m tests.test_offline_run   # the whole pipeline against fake responses, no network
python -m tests.test_applications  # the private applications log
```

Local runs write to `data/`. Don't commit that: let the Actions run own `data/` (`git checkout -- data` before committing code).

## Tracking what you applied to

[`tools/applications.py`](tools/applications.py) keeps a private log on your own PC, outside this repository: which roles you applied to, with which CV and by which channel, and what came back. `todo` shows the list minus what is already logged, `add KEY` and `skip KEY` log a role (copying its source, lane and dates from `latest.json`), `outcome KEY reply|interview|rejected|offer` records the answer, and `stats` counts answers by source, lane, CV and channel. `--country egypt` works on Egypt's list; the log is one for both. It sends nothing. The log lives at `~/uae-job-applications/applications.csv`, outside every checkout: let `add` create it, or copy [`tools/applications_template.csv`](tools/applications_template.csv) there first. Never fill in the template itself, which is part of this repository, and never commit a filled log.

## 🤝 Good manners

This project reads public listings that the sites' own job searches use, and it tries hard to be a polite guest:

- 🐢 **One request at a time per site**, at least a second apart, longer where a site's robots.txt asks for it. Workday's employers all sit behind one system, so they share one queue, two seconds apart, instead of being asked all at once.
- 🏷️ **An honest User-Agent** that says what it is and links back here
- 🤖 **robots.txt is respected.** Sites that say no (some do) are listed as not collected, never worked around.
- 🔐 **No accounts, logins, cookies or proxies.** Ever.
- 📉 **Low volume:** two runs a day for each country, 30 JobSpy searches a day in total for both, and at most 30 LinkedIn job pages, 20 to 40 seconds apart. The spare wake-ups contact no site at all.
- 🚫 **When a site blocks it,** that's recorded in `health.json`, and nothing tries to get around it: no proxies, no other networks, no disguised headers. (Workday and Bayt, which refuse GitHub's servers, can be read from your own PC instead: see "Workday and Bayt from a PC".) After two blocked searches in a row, the site is left alone for the rest of the run, and so is any host that answers "too many requests" three times in a row. The first refused LinkedIn page ends the page reading for the day, and no pages are read at all if LinkedIn refused the searches.

LinkedIn and Indeed (and Bayt, when it is switched on) don't allow automated access in their terms. JobSpy usage here is deliberately tiny, and you can switch any site off by removing its list from `config/search.yaml` (and the LinkedIn page reading with `linkedin_pages: 0`). JobSpy sends its own browser-style headers, not the User-Agent above, for its searches and the LinkedIn pages alike.

## ❓ FAQ

**Does it apply to jobs for me?** No. It finds them; applying is still your job (and your cover letter's).

**Why doesn't it cover company X?** Check the "Checked ... and not collected" list in `config/employers.yaml`. If X isn't there, it probably just hasn't been looked at yet. Open an issue or a pull request!

**LinkedIn shows `blocked` in `health.json`. Is something broken?** No. LinkedIn sometimes refuses automated requests. The run records it and keeps the LinkedIn roles it already had for up to seven days, re-checked against the current filters, so a filter change reaches the list at once.

**Why are there runs that take 15 seconds?** Those are spare wake-ups: they check the clock, find the day's run already done and exit. GitHub starts scheduled runs hours late and not at a steady delay, so the workflow keeps a few spare starts a day. See "How it works".

**Can I get the list by email or in a chat app?** Point anything at `data/latest.json`. A small scheduled script or a chatbot can read it and send you a daily digest of roles where `is_new` is true.

**Can I stop one country and keep the other?** Yes: Actions tab → `collect-jobs` (the UAE) or `collect-egypt` → "…" → *Disable workflow*. Its last list stays in `data/`; *Enable workflow* brings it back. To stop its Workday part on your PC as well, empty the `workday:` list in that country's `employers.yaml`.

**Does this cost anything, or run into a GitHub limit?** No. Standard runners are free for public repositories. In its first eight weeks, with one country, the collector made 251 runs without a failure and used about 7 hours of runner time in all; the longest took 13 minutes against a limit of 40 set here and 6 hours set by GitHub.

**Is my data in here?** There's nothing personal in this repo: no CVs, emails or phone numbers. Please keep it that way in your fork, because it's public.

## 🙌 Contributing

Found a great junior role that got filtered out, or a senior one that slipped through? That's the most useful thing you can report. Open an issue with the title and the reason. Even better, add it to `tests/test_filters.py` and fix the rule in a pull request.

New employers, new job systems and better filters are all welcome. Please keep the good-manners rules above.

## 📜 License and disclaimer

The code is [MIT licensed](LICENSE): use it, fork it, change it, share it.

Not affiliated with any employer or job site listed here. Job data belongs to the employers who posted it; this tool only links back to their own pages. Listings change constantly, so always check the original posting before applying.
