# JobQuest

A job-hunting companion. It reads your resume, builds an RPG-style character sheet of your skills,
then keeps scouting job boards in the background. Every posting is checked for **fit** and
**legitimacy**, and you only hear about the ones that pass both. Run it on your own Windows PC (it
lives in the system tray), or share one copy with family and friends, who use it from any browser.
See **[HOSTING.md](HOSTING.md)**.

![JobQuest's Home page: today's next step with Bramble the scout, what's coming up, and the week so far](docs/img/home.webp)

Built for people who are burned out on job searching: small daily quests sized to your energy, XP
for each step, streaks that forgive a missed day, and a "rest day" button that counts as progress.

**Highlights**

- **Share it with family and friends**: one always-on computer runs JobQuest for everyone; each
  person signs in from any browser and their data stays theirs. Invite links, password resets, and a
  fair share of the AI for each person, and everyone's data backed up daily. About $0 a month (see
  [HOSTING.md](HOSTING.md)).
- **The Field Kit look**: parchment and pine green, buttons you can press, one clear next step on
  Home, and details only when you ask for them. Day, Night or Auto; other looks are one click away.
- **Screening that respects your time**: one card per job across boards, jobs you can't take set
  aside with the reason (where you live, clearance, a big level jump), years and tools weighed, other
  names for the same job counted (a Help Desk Technician posting for an IT Support Specialist), fresh
  postings first, and learning from what you keep and pass on.
- **You set the AI's power**: Low, Balanced or Full, with automatic full power while you're away,
  gentle mode on battery, and a pause while you game. A live meter shows what it's doing.
- **AI optional**: run it on your own computer (Ollama), use Claude, or skip it. Without one, JobQuest
  reads your resume and judges jobs with its own rules; cover letters and the Forge need an AI.
- **Applications that remember for you**: follow-up reminders after you apply, interview dates with
  reminders and a calendar file, thank-you notes afterwards, and *Coming up* on Home. Paste an
  employer's email and JobQuest updates the right application.
- **Kind on the hard days**: closing a job asks what happened; a rejection gets a kind word, your
  own plan for a day like this, and XP for facing it. A private journal, an end-of-day wrap, and a
  week of days you showed up instead of a streak to break.
- **Ghost-job hints, your numbers, typical pay**: old and reposted listings flagged with reasons,
  what's getting replies, and what jobs like yours pay.
- **People and offers**: who you know at each company, with a referral ask drafted from your notes;
  offers compared side by side, with a polite *ask for more* email.
- **New jobs**: one card at a time with the essentials; swipe (or press ← →) to keep or pass.
- **Bramble, your job scout**: wrong kind of jobs coming back? Tell him in plain words ("too much
  experience, no COBOL") and he remembers, on every search.
- **Mossworth builds your resume**: no resume, or an old one? He asks easy questions (typed, or as a
  voice call) and writes it with you, only from your own words.
- **Job briefs**: every posting boiled down to boxes: pay, where, schedule, level, must-haves
  (checked against your skills), nice-to-haves, duties, tools, perks, deal-breakers. The full
  posting is one tab away, cleanly formatted.
- **The big boards** (opt-in): Indeed, LinkedIn, Dice and ClearanceJobs searched every few hours
  alongside the free feeds, plus We Work Remotely and Workable, Recruitee and SmartRecruiters boards.
- **The Squire**: fills in job applications for you in its own browser window, from your saved
  details and resume (optionally tailored per job). It asks you about anything it can't back up,
  learns your answers, and only auto-submits if you choose that mode.
- **Choose your path**: tell the wizard the career you *want*, not just the one you have. He finds
  stepping-stone jobs you can land now, scores your readiness, and gives you a quest line; the Hunt
  leans toward it as much as you like.
- **Mumblewick the Mostly Wise**: the (mildly forgetful) wizard who does all the AI work, with
  his own sprite and animations. Talkative or quiet, your call.
- **Check a job**: paste anything (a posting, a recruiter's message) or a link, and get the same
  fit, legitimacy and brief checks.
- **The Forge**: tailors *your own* resume to one job. A Word file is edited in place (your name,
  fonts and layout untouched); every change is checked, highlighted and can be switched off.
- **Interview boss battles**: likely questions for that exact job, practice answers, kind and
  honest AI feedback. Good answers deal damage until the boss falls.
- **The interview call**: the boss calls you. A talking dragon asks the questions out loud, with
  captions and a transcript; answer with your mic or by typing.
- **The Tavern** (optional): friends, parties with a shared weekly goal, guilds with weekly chest
  quests, chat, cheers and leaderboards, through a JobQuest *Realm* server, or built in when you share
  JobQuest with family and friends.
- Works on a phone (bottom tab bar, swipeable cards, the job's tabs all on screen), including a shared JobQuest opened in a phone's browser.

## Install (Windows)

Run **`JobQuest-Setup-<version>.exe`**. The wizard installs JobQuest for your Windows account (no
admin rights) and lets you choose a desktop shortcut and starting with Windows. Uninstall it from
Windows Settings → Apps; it asks before deleting your data. Nothing else is needed: Python is
bundled, and JobQuest's own setup wizard handles AI (it can install Ollama for you, with your OK).

The installer isn't code-signed yet, so Windows SmartScreen may say "Windows protected your PC" the
first time: choose **More info → Run anyway**.

## Quick start from source (Windows)

Requirements: Python 3.12+, Node.js 20+, and either [Ollama](https://ollama.com) (free, local) or an
Anthropic API key.

```bat
setup.bat      :: one time: Python env + web UI build
run.bat        :: starts JobQuest in the tray and opens http://127.0.0.1:8765
```

`run-debug.bat` does the same but with a console window showing logs.

The first launch opens your browser with a short welcome tour: an arrow on your actual screen points
at JobQuest's tray icon (or at the **^** button, where Windows 11 tucks new tray icons), then it
offers to bookmark JobQuest (Ctrl+D, recommended) and to add a desktop shortcut if you don't have
one. Replay it any time from Settings. After that it walks you through choosing an AI, uploading your
resume, revealing your character sheet, and setting preferences. Then the first scan starts.

Starting JobQuest yourself (Start menu, desktop shortcut) opens the browser; starting automatically at
sign-in stays quiet in the tray. Click the gold shield whenever you want it.

### Coming from JobBot?

JobQuest is the same app under its new name. Quit the old JobBot from the tray first (JobQuest
reminds you if you forget). On first start, JobQuest copies your data from `%LOCALAPPDATA%\JobBot`
into `%LOCALAPPDATA%\JobQuest`, moves any saved API keys, and updates start-at-login. The old
folder is left as a backup; delete it once you're happy everything came across.

### AI setup wizard

First run (and Settings → Your AI) walks you through it:

1. **Your computer:** detects your graphics card and video memory, RAM, processor and free disk,
   and says plainly what local AI will be like on it. (Windows' usual GPU query caps video memory
   at 4 GB, so JobQuest reads the real figure from the display-driver registry and `nvidia-smi`.)
2. **Ollama:** if it isn't installed, JobQuest offers to install it, and only does so after you click
   *Yes*. It downloads the official installer, checks Windows reports a valid digital signature
   from **Ollama Inc.** (anything else is deleted unrun), installs it for your account only (no
   admin rights), and starts it. Installed but not running? It starts it. Out of date? It offers the
   same flow as an update.
3. **Model:** a recommendation for your hardware, lighter options that leave your PC free for work
   or games, and bigger ones that run partly on the processor. Each card shows quality, speed,
   memory use and download size. Models you already have are recognized even under other tags.
   Optionally pick a **lighter model for background job scanning**, so hourly scans stay gentle
   while your main model writes letters and analyzes your resume.
4. **Download and test:** live progress (keeps going if you close the window), then a speed test
   that reports words per second and whether the model runs fully on your graphics card.

"✨ Set it up for me" does all of this with the recommended choices (still asking before any
install).

**Or skip it.** *No AI for now* (or *Turn AI off* later) runs JobQuest on its own rules: the character
sheet comes from what your resume lists (titles, dates, skills, certificates, clearance, schools), the
search starts from your recent job titles, and jobs are scored by the prefilter rules on the AI's
scale. Cover letters, the Forge and feedback on practice answers say they need an AI; everything else
works. The model catalog lives in `jobquest/services/model_advisor.py`; entries are checked live
against Ollama's registry, so removed models are hidden and download sizes are exact.

## How it works

```
sources ──► normalize ──► dedupe ──► prefilter (rules) ──► AI fit score ──► legitimacy check ──► feed + notification
```

1. **Scan** (every 60 min by default): queries each enabled source with search terms from your
   target roles. Every source is rate-limited to what its owners ask.
2. **Dedupe**: the same company+title from several posters is stored once, with a repost count.
3. **Prefilter**: cheap keyword and location rules drop obvious misfits (excluded words, wrong
   country, pay below your minimum, older than 45 days). Only the top N per scan (default 15) go to
   the AI, which keeps local models responsive and API costs predictable.
4. **Fit** (0–100): the AI acts as a hiring manager. You get why it fits, gaps, and hard blockers.
   With a path chosen, it also scores how far the job moves you toward it. With the AI off, the
   prefilter's score stands in, converted to the AI's scale (a rules 60 is an AI's 65, measured on jobs
   scored both ways), and each scan judges up to 60 jobs instead of 15.
5. **Legitimacy** (0–100): transparent evidence signals plus an AI fraud-analyst review.
   - Signals: hosted on the employer's own ATS, company website found, domain age (RDAP), careers
     page, salary listed, description detail, red-flag phrases (chat-app interviews, equipment-check
     scams, fees, SSN/bank requests), personal-email contacts, stale or reposted listings.
   - With Claude, the reviewer also **researches the company on the live web**.
   - Every point is shown in the breakdown. It's a heuristic, not a guarantee.
6. Jobs at or above both thresholds (Settings → Quality gates) land in **Loot** and trigger a
   desktop notification.

### Job sources

**New in 0.12:** *Google Jobs* through SerpApi (user's key; covers LinkedIn, Indeed, Glassdoor,
ZipRecruiter, Monster, CareerBuilder and career sites; `jobquest/sources/google_jobs.py`), *Built In*
(with the big boards) and *Workday* career sites (a watchlist of `myworkdayjobs.com` addresses).

| Source | Key needed | Notes |
|---|---|---|
| Indeed, LinkedIn, Dice, ClearanceJobs | no | **Opt-in** "big boards" (see below). ClearanceJobs is off until you tick it |
| Himalayas, Remotive, Remote OK, Jobicy, We Work Remotely | no | Remote jobs. Credit: Himalayas, Remotive, Remote OK, Jobicy, We Work Remotely |
| Greenhouse / Lever / Ashby / Workable / Recruitee / SmartRecruiters boards | no | Add company slugs to watch (e.g. `spacex`). Straight from employers |
| Arbeitnow | no | Europe-focused, off by default |
| USAJOBS | free | Federal jobs: [developer.usajobs.gov](https://developer.usajobs.gov/apirequest/) |
| Adzuna | free | Best source for on-site/hybrid US jobs: [developer.adzuna.com](https://developer.adzuna.com/) |
| Jooble | free | [jooble.org/api/about](https://jooble.org/api/about) |

**The big boards.** Indeed, LinkedIn, Dice and ClearanceJobs have no public API, and their terms
don't allow automated access, so they're off until you turn them on in Settings and tick "I
understand". JobQuest then reads their public, logged-out search the way a visitor would
(`jobquest/sources/big_boards.py`): a few searches per board every few hours, a random 2-5 second
pause between requests, full job pages opened only for relevant jobs it hasn't seen, no sign-in, no
proxies, no CAPTCHA solving. If a site refuses or shows a bot check, JobQuest leaves it alone for 6
hours (24 if it happens twice in a row) and says so under that board in Settings. Indeed's and
LinkedIn's request shapes follow the open-source [JobSpy](https://github.com/speedyapply/JobSpy)
project (MIT). Sites change their pages without warning, so a board can stop returning jobs until
JobQuest is updated. Workday career sites and ClearedJobs.Net sit behind bot protection and aren't
read at all.

New sources go in `jobquest/sources/` (implement `JobSource`, register in `sources/__init__.py`).

## Choose your path

Your character sheet describes the road you're on. If you'd rather be somewhere else, open
**Character → Your path** and tell the wizard where you want to go, in your own words. He works from
your sheet and your measured work timeline and returns:

- **Stepping stones**: real job titles you could land now that use your experience and build toward
  the goal (for an IT support person heading to data: reporting-heavy support analyst roles,
  healthcare IT analyst, and so on), each with a readiness score and typical pay.
- **The destination**: entry-level roles in the new field, with an honest readiness score.
- **What comes with you** and **what to pick up**, then 5-8 **path quests** (learn a skill, build
  one portfolio project, a certification if it really helps, rewrite your headline), +30 XP each.

Then choose how hard the Hunt leans in. **Stay the course** keeps searching for your current kind
of job. **Blend** adds stepping-stone and goal roles to every scan. **Pivot** leads with them. Fit
scoring knows the goal too, so it credits jobs that move you along and shows a 🧭 badge on them.

## Mumblewick, the wizard

Mumblewick the Mostly Wise does the AI's reading and writing: reviewing postings, writing letters,
forging resumes, summoning interview bosses, planning paths. (Bramble the hound does the searching, and
Mossworth the frog builds resumes with you.) He lives in the sidebar showing what
he's working on, appears wherever a spell is in progress, and tells a quip if you click him. Settings
→ Display sets how chatty he is (chatty, some, quiet). Calm mode keeps him still.

## Bramble, the job scout

Bramble the tracker hound does the searching (the sidebar corner shows him while he's out). If the jobs
he brings back aren't right, open **Tell Bramble** (New jobs, Matches, any job's details, or after you
pass on a job) and say what's off in your own words. He proposes changes in plain language, with how
many waiting jobs each would clear, and nothing changes until you press *Do it*.

| You say | He remembers |
|---|---|
| "too much experience" | Skip jobs asking for more than your years + 2 (he says the number; correct him) |
| "no COBOL" / "I don't have a CCNA" | Skip jobs that *require* it (a "nice to have" mention only lowers the score) |
| "no sales jobs" / "nothing senior" | Skip titles with that word / at that level |
| "skip Acme" | Skip that company |
| "prefer small teams" | A note the fit check weighs |
| "only remote, nothing under 60k" | Changes your preferences |
| "I want to get into data analytics" | Has Mumblewick plan a new path |

Rules are checked in code on every search, clear matching jobs from New jobs at once (see Matches →
Screened out, each with its reason), and are passed to the fit check. *What he remembers* lists them
with your own words; *Forget* brings the jobs back. Code: `jobquest/services/scout.py`.

## Mossworth, the resume builder

For anyone with no resume, or an old one: setup's resume step (*Build one with Mossworth*) or Profile
(*Update it with Mossworth*). Mossworth the frog asks one easy question at a time: your contact details,
the work you want, each job (title and place, dates, a normal day, one follow-up question), school and
certificates, skills, and a summary. The resume fills in live beside the chat, and every line can be
clicked and changed. *Call Mossworth* does the same as a voice call, with captions.

Honesty works like the Forge's: a bullet with a number or a named tool you never said is held back and
shown with the reason; skills only the AI suggested are offered, never ticked for you. An old resume is
read in code in seconds (jobs, dates and bullets copied exactly); Mossworth then asks what's changed.
The result downloads as a clean Word file, or becomes your JobQuest resume so the Forge can tailor it
in place. Code: `jobquest/services/builder.py`, `web/src/builder/`.

## Applications: dates, people and offers

**Dates.** Moving a job to Applied schedules a follow-up reminder a week later (and one more after that).
Interviews get a day and time from a job's *Dates & notes* tab, a desktop reminder the day before and an
hour before, and a calendar file. After the interview, *How did it go?* saves how it felt and what to
remember, and a thank-you reminder appears; its *Draft it* writes the note from those notes (or a plain
template without an AI). Home's *Coming up* lists interviews, due reminders, people to check in with,
and applications quiet for 30 days. Code: `jobquest/services/tracker.py`.

**Got an email?** Paste a reply from an employer on Applications. The job is matched in code (company
and title words), the local AI (or phrase rules) says what kind of reply it is, and you confirm before
anything changes. Only a one-line summary is kept. Code: `jobquest/services/inbox.py`.

**Closing a job** asks what happened. Rejections earn XP and show a short recovery card with your own
plan for a hard day (Journal → *Your plan for a hard day*), plus a private note and a few gentle next
steps. Without an AI, everything here still works with templates.

**People you know** are matched to jobs by company name; a message (referral ask, a question about the
company, a hello, a thank-you) is drafted from your notes about them. **Offers** keep the details, show
the pay against typical pay for jobs like yours, add the decision deadline to the calendar, compare side
by side, and draft a counter-offer from your figure and reasons. Code: `jobquest/services/people.py`,
`jobquest/services/offers.py`.

**Your numbers** (Applications → *Your numbers so far*): reply and interview rates and the typical wait,
by source, fit and tailoring (`jobquest/services/insights.py`). **Ghost-job hints** come from the
posting's age, JobQuest's own memory of reposts, talent-pool wording, and companies that ignored you
before; they're hints with reasons, never filters (`jobquest/services/ghost.py`).

## On hard days

- **Journal** (More → Journal): a five-day *write it out* series, one step a day, modeled on the
  expressive-writing study with laid-off engineers (Spera, Buhrfeind and Pennebaker, 1994); a daily
  question; and prompts for the moment. Private: never scored and never sent to an AI.
- **The end-of-day wrap** on Home (in the evening, or once today's goals are done): what you did in
  plain words, permission to stop, and tomorrow's first step, picked tonight.
- **A week of showing up**: days you were active and days you rested, Monday to Sunday. Nothing to break.

## The Squire (application helper)

Send the Squire from a job's panel, or from the Squire page for any job you've claimed (one at a
time or all at once). It opens the application in its own Edge window (a separate JobQuest browser
profile) and fills it in:

- **Your details** (Squire → Your details): contact info, work authorization, sponsorship,
  clearance, salary expectation, start date and so on. Eligibility, salary and personal questions are
  answered **only** from here. Voluntary EEO questions default to "I don't wish to answer".
- **Your resume file** is attached (or, with *tailor my resume* on, a version the Forge writes for
  that job). Cover letters: only when the form asks, always, or never.
- **The answer book**: questions it can't answer are left blank and outlined in yellow. Whatever you
  type before pressing Submit is remembered, and next time it answers that question itself.
- **The AI** fills the rest only when it can back it up: skills and years from your resume, and short
  drafts for "Why do you want to work here?" questions (outlined in blue so you read them). It never
  answers accommodation, health or identity questions.

**Review mode** (the default) stops there: you check the form in the Squire's window and press
Submit. **Auto mode** presses Submit itself, but only when every required answer came from you or
your resume, no CAPTCHA appeared, and you're under your daily limit (10 by default). An application
counts as sent only when the employer's confirmation page appears; JobQuest keeps a screenshot. With
**autopilot** on, every new find above a fit score you choose is queued for the Squire.

It works best with Greenhouse, Lever, Ashby, Workable, Recruitee and SmartRecruiters forms. On
Workday, iCIMS and other sites that need an account per employer, it fills each page while you click
through. It never drives LinkedIn Easy Apply or Indeed Apply (they restrict accounts that use bots);
for Indeed jobs it uses the employer's own application page when Indeed links one. It never solves
CAPTCHAs; those are handed to you.

## Cover letters

Open any job → **🪶 Cover letter**. Pick a tone (warm, formal, enthusiastic, concise) and length, add
optional notes ("I finish my B.S. in May"; facts you add count as true), and JobQuest drafts it.

The resume is the only source of facts, and every draft is checked before you see it:

1. **Draft:** written from your full resume plus this job's fit notes. Requirements your resume
   doesn't cover are listed under *Left out on purpose* instead of being claimed.
2. **Figures check (deterministic):** every number in the letter must appear in your resume, your
   notes or the posting. An invented "cut costs by 35%" can't slip through.
3. **AI fact check:** a separate pass lists any statement your resume doesn't support, including
   quiet inflation ("led" when you did the work, "over 2,000" when your resume says ~2,000).
4. **Automatic fix:** if either check finds something, the letter is revised once and checked again.
   Anything still unsupported is shown to you with a suggested truthful rewording.

Edit in the browser (autosaves), keep multiple versions per job, copy the text, or download a
left-aligned **.docx** with your name and contact line on top (edit the header under *Your letter
header*). Re-check facts after editing with one click.

## AI power (how hard it works)

A model running on your own computer is heavy: while it thinks it can use most of a graphics card,
several GB of memory and a good share of the processor, like a game. The power meter (bottom of the
sidebar, More on a phone, Settings → Your AI, or the tray menu) sets how much it asks for:

| Level | What it does |
|---|---|
| **Low** | A quarter of your processor threads, a rest three times as long as each background job took, and the model's memory freed 2 minutes after its last job. Slower, gentle. |
| **Balanced** (default) | Half your threads, rests as long as each job took, memory freed after 5 minutes. |
| **Full** | Everything it can use, no rests, the model kept loaded for 30 minutes. Best when you're away. |

Optional automatic switches: **full power while you're away** (no mouse or keyboard for 10 minutes),
**low power on battery**, and **pause during games and full-screen video** (Windows' own "busy"
signal). Work you're waiting on, like a cover letter or the interview call, never waits for a rest;
it only follows the thread limit. Code: `jobquest/services/power.py`.

## New jobs

**New jobs** deals your undecided matches one card at a time: new ones first, then best fit. The card
shows what you need to decide: how well it fits, pay, work mode, level, schedule, a one-line summary,
why it fits, and its must-haves checked against your skills. *Show details* (on wide screens) puts
the full fit notes beside the card.

| Action | Mouse/touch | Keys |
|---|---|---|
| Keep (saved to Applications, +XP) | swipe right or Keep | → or D |
| Pass | swipe left or Pass | ← or A |
| Open the full details | swipe up or Details | ↑ or Enter |
| Undo | Undo | Z or Backspace |

After a pass you can say why in one tap (pay, location, skills…). When you're done, JobQuest suggests a
preference tweak if one reason keeps coming up. XP for sorting is capped daily, so it rewards sorting,
not spamming.

## Job briefs

Open any job and the **📋 Brief** tab shows the posting as boxes instead of a wall of text. A quick
brief appears instantly from the posting's own headings; then the AI reads the whole posting and
fills the boxes properly. With a local Ollama model, JobQuest also does this in the background for every
job in your feed while it's idle; with Claude it only runs for jobs you open, so you're never billed for
postings you don't look at. Requirements that name a skill on your character sheet get a ✓; ones the fit review
flagged as gaps get a !. Nothing is invented: if the posting doesn't say, the box says so.

## Check a job you found

**➕ Check a job** (Loot, Quest Log, or the Hunt): paste a posting or a recruiter's message, or give
a link to a company careers page. JobQuest pulls out the title, company and pay, runs the fit and
legitimacy checks (legitimacy always runs for jobs you add, since "is this real?" is often the point),
writes the brief, and puts it in your Quest Log. With the big boards turned on, LinkedIn, Dice and
ClearanceJobs links are read directly; Indeed, Glassdoor and similar links aren't fetched, so paste
the text instead.

## The Forge (tailored resumes)

Open a job → **⚒️ Resume** → *Forge my resume*. The AI rewords lines of your real resume so what this
job cares about comes first, in the posting's own vocabulary where it honestly applies.

- **Word resume (.docx)**: the Forge edits your own file. Only summary, bullet and skills lines can
  change; your name, contact details, headings, job titles, companies, dates, fonts and layout are
  locked. The download is your document with the changes.
- **PDF or text resume**: the same line-by-line edits; every line, heading and section stays yours,
  in your order, laid out in a clean Word file. (Upload a .docx to keep your exact design.)

Each rewrite is checked before you see it: no numbers, tools or skills your resume doesn't have, no
duties copied from the posting, no figures or skills dropped, and about the same length so the page
doesn't reflow. The AI then double-checks every change for claims added or left out. Held-back
suggestions are listed with the reason. Changes are highlighted against your original wording and
each can be switched off; requirements it can't honestly claim are shown separately, so you know
what to address in an interview instead.

## Interview boss battles

Mark a job as *Interview* (or open **🐉 Prep** on any job) and summon its boss: the AI predicts 6-8
questions this employer is likely to ask, with what each one is really testing, a tip, and an
answer outline drawn only from your real resume. Practice an answer and the AI grades it (0-100)
with strengths, improvements, and a tightened version of *your* answer. Each answer deals damage
equal to its score; retries keep your best, so practice never heals the boss. Without an AI you
still get a classic question set with tips.

**Take the call.** *Start the call* on the Prep tab and the boss rings you: a dragon hiring manager
asks the questions out loud (live captions, transcript, optional camera self-view), reacts to what
you said, may ask a follow-up, and takes your questions at the end. Answer with your microphone or
by typing. Speech-to-text uses your browser's own speech service (Microsoft in Edge, Google in
Chrome), so prefer typing if you'd rather nothing leave your computer. Answers are graded in the
background and summed up when you hang up.

## The Tavern (social, optional)

The Tavern connects JobQuest to a **Realm**: a small server where people have accounts, add friends,
form **parties** (2-6 people chasing one weekly goal, like "10 applications between us"), join
**guilds** (up to 50, with roles, chat and a weekly chest quest scaled to the guild's size), cheer each
other's milestones, and climb weekly leaderboards (friends, guild, or the whole realm).

When friends cheer your milestones or send you a friend request, JobQuest tells you (in the app and
as a desktop notification). Tap anyone to see their profile card (level, streak, guild, this week's numbers, recent milestones).
Reaching a party goal pays every member +100 XP in their own game, and each guild chest opened pays
+40 XP. **Report or block** anyone from their posts, chat messages or profile: blocking hides you from
each other everywhere (search, feeds, chat, friend requests).

**What's shared:** level, title, XP, streaks, achievement count, this week's tallies, and milestone
posts ("landed an interview!"). Job titles and companies only if you turn on *Include job details*.
**Never shared:** your resume, notes, letters, AI output, or which jobs you look at. Your realm
password goes to the realm (which stores a salted scrypt hash); the session token stays in Windows
Credential Manager and the browser never sees it.

### Running a realm

- **On this PC (testing or a LAN):** `run-realm.bat`, then in the Tavern use `http://127.0.0.1:8800`.
  For friends on your network, set `REALM_HOST=0.0.0.0` first and share `http://YOUR-PC-IP:8800`.
- **On a server with HTTPS:** `realm/docker-compose.yml` runs the realm behind Caddy, which gets a
  free certificate automatically. Point a DNS name at the server, set `REALM_DOMAIN`, then
  `docker compose -f realm/docker-compose.yml up -d`.
- Settings (environment): `REALM_DATABASE_URL` (SQLite by default; any SQLAlchemy URL such as
  Postgres), `REALM_PORT`, `REALM_ALLOWED_ORIGINS` (for a future website calling it directly),
  `REALM_TRUST_PROXY=1` behind a reverse proxy. API docs are served at `/realm/docs`.
- JobQuest refuses plain `http://` realms on the internet, so passwords always travel encrypted.
- Looking after a realm: `python -m realm stats`, `python -m realm reports`, `python -m realm resolve ID`,
  `python -m realm ban USERNAME` (signs them out everywhere) and `unban`. With Docker, prefix with
  `docker compose -f realm/docker-compose.yml exec realm`.

## The RPG layer

- **Character sheet**: class, six attributes (radar chart), skill levels, perks, signature moves,
  growth quests, and the roles that suit you, with salary ranges and demand.
- **Loot rarity** follows fit: Common < 60 ≤ Uncommon < 70 ≤ Rare < 80 ≤ Epic < 90 ≤ Legendary.
- **XP**: viewing finds, saving, applying (+50), interviews (+150), offers (+500), journaling.
- **Daily quests**: "Show Up" is always one of them. Opening the app counts.
- **Energy check-in**: tell the Hub how you feel today (running on fumes, okay, ready to go) and the
  day's quests resize to match. A low-energy day gets one tiny quest.
- **HUD**: your avatar, level ring, XP bar, streak and quest progress stay at the top of every page;
  level-ups, quests and achievements get a proper celebration (sound can be muted with 🔊).
- **Streaks**: one missed day per week is forgiven automatically. **Rest days** earn XP.
- **Weekly goal**: you choose how many applications per week feels doable.
- **Quest Log**: drag-and-drop tracker (Targets → Applied → Interviewing → Offers → Closed; on a
  phone the columns stack), topped by a **journey map** of everything so far (scouted → reviewed →
  passed → claimed → applied → interviews → offers).
- **Send a raven**: after 7 quiet days on an application or interview, JobQuest offers to draft a
  short, friendly follow-up email (copy it or open it in your email app). Sending one earns XP and
  restarts the timer.
- **Daily treasure chest**: once a day on the Hub, a chest with a little XP (random rarity) and a
  practical job-search tip.
- **Calm mode** (Settings → Display and sound): no sparkles, confetti or sound effects and minimal
  animation, for days when the game layer is too much. Everything else works the same.
- **Themes**: color themes unlock as you level up (Emerald Grove at 3, Crimson Keep at 5, Frost Peak
  at 8, Golden Age at 12); pick one on the Character page.
- **This week** chronicle on the Hub, an avatar of your choosing (Character page), and a
  *Start the Hunt* shortcut in the tray menu.

## Voices

The dragon (interview call) and Mossworth (resume call) speak with natural voices made on this computer
by Gradium's open **Phonon 31M** model (`ptts`, Apache-2.0): CPU only, several times faster than real
time, sentence by sentence so a call starts talking within a second or two. The model and voices (about
200 MB) download once into `%LOCALAPPDATA%\JobQuest\voices`. Each character has a voice (Settings →
Voices, with previews); the browser's speech synthesis is the fallback. Code: `jobquest/services/voice.py`,
`web/src/call/speech.ts`.

## Updates

JobQuest checks `https://api.github.com/repos/joseph-schiro/JobQuest/releases/latest` once a day (and on
*Check now*). A release is picked up when it has an asset named `JobQuest-Setup-<version>.exe` and a tag
like `v0.11.0`. The download is checked against the SHA-256 digest GitHub publishes for the asset, then
the installer runs with `/SILENT` and restarts the app. To publish: create a release on GitHub, tag it
`v<version>`, paste the CHANGELOG section as the notes, and attach `dist\JobQuest-Setup-<version>.exe`.
Code: `jobquest/services/updates.py`.

## Privacy and security

- Everything is stored locally in `%LOCALAPPDATA%\JobQuest` (SQLite database and log). On a shared
  JobQuest, each person's data is a separate database under `people\<id>\`, and accounts live in
  `host.db` (passwords as salted scrypt hashes; sign-in cookies are HttpOnly and SameSite).
- API keys go in **Windows Credential Manager** (via `keyring`), never in the database.
- The Tavern is opt-in: nothing goes to a realm until you sign in to one, and then only game stats
  and milestones (see *The Tavern*). Signing out stops all syncing.
- Your resume is sent only to the AI provider you choose. With Ollama, nothing leaves your PC except
  job-board queries and company-website checks.
- The Squire's details, answer book, resume file and confirmation screenshots stay in that folder too;
  they're only typed into the application forms you send. Its browser profile
  (`squire-browser`) keeps any logins you make on employer sites, separate from your own browser.
- Voices are made on this computer; nothing a character says is sent anywhere. The update check is an
  anonymous request for GitHub's public release information.
- The journal is never sent to any AI. A pasted employer email goes only to the AI you set up (or is
  read with simple rules), and only a one-line summary of it is kept.
- The server listens on `127.0.0.1` only and rejects requests from other websites (host and origin
  checks), so pages open in your browser can't talk to it. When shared, only the tunnel reaches it,
  everyone must sign in, and links people paste are never fetched from the host's home network.

## Troubleshooting

- **Log file:** `%LOCALAPPDATA%\JobQuest\jobquest.log`. Server errors *and* browser-side crashes are
  recorded there, so it's the first thing to check (or share) when something misbehaves.
- **A screen says "Something broke"**: that's the crash guard. Click *Try to continue* or *Reload*,
  and the details are in the log.
- **Nothing happens after double-clicking `run.bat`**: the shield appears in the tray within a second
  or two; the browser opens once the server is ready (a few seconds on first start). Launching it again
  is safe: a second copy just opens the running one.
- **"Can't reach Ollama"**: start the Ollama app, then click *Refresh* in Settings → AI oracle.
- **Can't find the tray icon**: click **^** next to the clock. To keep the shield always visible:
  Settings → Personalization → Taskbar → *Other system tray icons* → turn on JobQuest. If your taskbar
  auto-hides, move the mouse to the bottom edge first.

## Development

```bat
.venv\Scripts\python -m jobquest --no-tray    :: API + built UI on :8765
cd web && npm run dev                        :: hot-reload UI on :5173 (proxies /api)
.venv\Scripts\python -m pytest               :: tests
build-exe.bat                                :: dist\JobQuest\JobQuest.exe via PyInstaller
build-installer.bat                          :: dist\JobQuest-Setup-<version>.exe (the setup wizard)
```

### Building the installer

`build-installer.bat` builds the web UI, draws the icon and wizard artwork from JobQuest's emblem
(`installer/make_assets.py`), bundles the app with PyInstaller, then compiles
`installer/JobQuest.iss` with [Inno Setup](https://jrsoftware.org/isinfo.php) 6.7+ (one-time:
`winget install JRSoftware.InnoSetup --scope user`). The version comes from `VERSION` in
`jobquest/config.py`; bump it before building a release. Never change the `AppId` in the script: it's
how a newer installer finds and upgrades an existing install.

To sign releases (removes the SmartScreen warning), get a code-signing certificate and add Inno
Setup's `SignTool` directive.

Layout:

```
jobquest/
  __main__.py      entry: server thread + tray icon
  app.py           FastAPI app, security middleware, serves the UI
  api/             HTTP routes (profile, jobs, letters, ollama, desktop, system/settings/game/events)
  llm/             provider interface: Ollama, Claude (+ web search)
  prompts/         every prompt as a .md file
  services/        resume parsing, analysis, prefilter, matching, legitimacy, scanner, game
  sources/         one module per job source + shared helpers
  tray.py          system tray + notifications
  tray_pointer.py  the welcome tour's on-screen arrow at the tray icon
  desktop.py       desktop shortcut, taskbar settings (for the welcome tour)
web/               React + Vite + TypeScript UI (builds into jobquest/static)
installer/         Inno Setup script + artwork generator for the setup wizard
tests/             pytest
realm/             the Realm social server (FastAPI): accounts, friends, parties, guilds, feed, chat
```

### Sharing (host mode)

Settings → Share writes `host.json` in the data folder; the next start serves everyone who signs in
(`jobquest/hosting.py`, `gate.py`, `tenancy.py`). Each person's data is its own SQLite database, picked
per request (and per background job) by `db.tenant()`; per-person services (the scanner, the realm
sync) are `PerTenant` instances. Computer-wide settings (`settings.HOST_KEYS`) come from the owner.

Environment overrides: `JOBQUEST_PORT` (default 8765), `JOBQUEST_DATA_DIR`, `JOBQUEST_HOST_MODE=1`,
`JOBQUEST_PUBLIC_URLS`, `JOBQUEST_BIND` (containers only) and `JOBQUEST_OLLAMA_URL`.

## Roadmap

- Embedding-based dedupe across staffing firms
- Weekly recap
- Realm: guild events, direct messages, a web admin screen
- Web push notifications for people using a shared JobQuest
- Query expansion with related job titles (O*NET), and a search bandit for the busiest boards
