# Changelog

## 0.15.0: AI optional

- **AI is optional.** Choose *No AI for now* during setup, or *Turn AI off* in Settings → Your AI, and
  JobQuest runs on its own rules. It reads your resume in code for the character sheet (your name, job
  titles and dates, years measured from them, the skills and tools you list, certificates, clearance
  and schools) and starts the search from your own recent job titles. Jobs are still found, screened,
  scored against your resume and checked for trustworthiness by their evidence; employer emails are read
  with phrase rules, interview practice uses a classic question set, and Auto-apply fills in what it
  knows. Cover letters, the Forge and feedback on practice answers need an AI and say so. Turn one on
  any time.
- **Rule scores on the AI's scale.** Without an AI, a job's fit is the rules' score, converted so
  *Minimum fit* means the same thing either way: on jobs scored both ways, a rules score of 60 sits
  where an AI's 65 does. Each scan judges up to 60 new jobs by rules (an AI judges 15), and a job you add
  yourself gets a real rules score instead of its place in line.
- Home stops asking you to set up an AI once you've chosen to go without, and offers the big job boards
  either way. The old "Settings → AI oracle" hints now point to Settings → Your AI.
- **Fixed:** the log file (`jobquest.log`) dropped every line containing a character like → or …, because
  Windows wrote it in its old default encoding. It's UTF-8 now.

## 0.14.0: Bring your friends

- **Share JobQuest with family and friends.** Run it on one always-on computer and people use it from
  any browser, on a phone or a laptop, with nothing to install. Everyone signs in with their own
  account; their resume, jobs, journal and progress are kept apart, each in its own database. Turn it
  on in Settings → Share, reach it through a free tunnel (Tailscale Funnel or Cloudflare Tunnel), and
  invite people with one-time links. You keep the computer's controls (the AI model, power, updates,
  the big boards, Auto-apply); everyone shares the AI fairly, one job at a time, and each job board
  sees one polite search at a time from the whole house. The new **HOSTING.md** explains why the old
  GTX 1660 Super desktop at home beats the free cloud plans for this (the big boards block cloud
  servers, and a real graphics card runs the AI), step by step, for about $0 a month. There's also a
  Docker setup for a Linux server, and a public page for GitHub Pages in `docs/`.
- **The Tavern comes built in when you share.** Everyone on a shared JobQuest gets a Friends account
  automatically and can find each other, send cheers, form a party with a weekly goal, or start a
  guild, with no realm server to set up. Nobody from outside can sign up to it.
- **Restart now**: switching sharing on or off restarts JobQuest with one click.
- **Daily backups**: a shared JobQuest copies everyone's data once a day and keeps the last week, safely
  even while people are using it (the downloaded voices stay out: they come back on their own). The Family panel shows when the newest one was made, and HOSTING.md
  covers copying them to another drive and restoring one.
- **Make it yours**: give your shared JobQuest a name ("Sam saved you a seat at the Rivera house"), and
  each invite link comes with a friendly message to copy and send. When several people ask the AI for things
  at once, the side panel says it's busy and how many are in line, so a slow answer has a reason.
- People using a shared JobQuest from a browser get **browser notifications** for new finds and
  reminders while the tab is in the background.
- **Built for the open internet**: salted scrypt passwords, rate-limited sign-in that a visitor can't
  dodge by faking their address, sign-in cookies other sites can't use, a content security policy and no
  framing by other sites, a new password signs you out everywhere else, and links people paste are never
  fetched from the host's home network (even if a web address switches to a private one mid-request).
  The sign-in cookie is only ever sent over HTTPS on your public address, even behind a tunnel that
  doesn't say so. Guests can't see what the host computer's owner is doing on it.
- **A new look: the Field Kit.** JobQuest's own style instead of a generic one: parchment pages, a
  pine-green cover down the side (the tab bar on a phone), moss for actions, gold only for rewards,
  Rubik headings and the very readable Atkinson Hyperlegible for text, buttons with a hard edge that
  sink when you press them, and sticker outlines for the moments worth celebrating. Day, Night, or Auto.
  Home is one quest card with Bramble or the wizard, then plain lists, and a side rail for the week, the
  chest and the search. Job cards show pay, place and level as small icon facts. Emoji used as icons
  are replaced with drawn ones across the app (the interview boss is the drawn dragon from the call, and
  Mossworth stands at the Forge), and the sign-in page gets the crew. On a phone, a job's six tabs all
  fit on screen. The old looks stay in Settings.
- **Much better at finding the right jobs:**
  - The same job posted on several boards becomes one card (even when it's retitled or reposted),
    keeping the company's own apply link and every board's link.
  - Jobs you can't take are set aside with the reason instead of wasting your time: "Needs someone
    living in Texas", a clearance you don't have, a time zone, a Director role when you're starting out.
    They're listed under Matches → Screened out.
  - Other names for the same job count: "Help Desk Technician" and "Service Desk Analyst" postings score
    like "IT Support Specialist" ones and say why ("Same job as IT Support Specialist, by another name"),
    and someone with only a role or two gets those names searched too. 54 families of titles, from IT to
    offices, clinics and warehouses; a step up or a neighbouring specialty is never counted as the same job.
  - Level and years asked are weighed against yours ("Asks for 8+ years; you have 4"), titles from a
    different line of work drop ("Power Systems Engineer" for an IT systems engineer), and the job
    drawer shows which of the asked-for tools you have.
  - Postings from the last three days are flagged and rise a little, and Matches can show only those:
    early applicants hear back more often.
  - Pay is read in the period it's quoted in: USAJOBS wage-grade jobs, Lever and Himalayas ranges, and pay
    from Built In and Dice job pages used to come through as about $29 a year when quoted by the hour, and
    were screened out as below the minimum salary of anyone who set one.
  - JobQuest learns from what you keep and pass on (and why), a little at a time, and says so ("You've
    passed on 5 call center roles").
  - Cards say when you know someone at the company: a referral is the biggest lift there is.
- The AI's verdict on each job now talks to you ("your automation work covers most of it"), not about
  "the candidate".
- **Faster to open, especially on a phone**: pages and the app itself are sent compressed (about a fifth
  of the size), and the browser keeps the app's files between visits, while an update still shows up the
  next time the page loads.
- Fixes: reading a pasted email without an AI picks the job only when the email names its company (as a
  whole word: "Unity" isn't in "opportunity", while "AT&T" and "Microsoft" for "Microsoft Corporation" are
  found) and one job clearly leads, so a rejection can't land on the
  wrong application; the power panel answers at once when Ollama isn't running.

## 0.13.0: Out of your way

- **Completely quiet while you game.** The moment a game or video goes full-screen (including games
  in a borderless window), JobQuest stops everything: no AI work, no job searches, no pop-ups, and the
  AI model is unloaded from memory at once, so your graphics card is all yours. Before, the model could
  hold its memory for up to half an hour after its last job.
- **Windowed games too**: on NVIDIA graphics cards, JobQuest also goes quiet while another app keeps
  the card busy.
- **Only when I'm away**: a new power choice that does no AI work at all while you're at the computer
  and catches up once you step away.
- **Pause JobQuest** for an hour, three hours, or until you turn it back on, from the power panel or
  the tray menu.
- The power panel says in plain words what's happening ("PotatoPlease is full-screen, so JobQuest has
  stopped and let go of its memory") and is reorganized: while you're using the computer,
  automatically, and take a break.
- The voices put their model away after ten idle minutes, and whenever JobQuest goes quiet.
- Measured: while quiet, JobQuest uses about 0.4% of one processor core.

## 0.12.0: The big job sites

- **Google Jobs**: Google's job search gathers listings from LinkedIn, Indeed, Glassdoor, ZipRecruiter,
  Monster, CareerBuilder, SimplyHired and companies' own career sites, including the boards that block
  direct reading. Add a free SerpApi key in Settings → Job sites (250 searches a month; JobQuest keeps
  count and stays under it). Each job says which board it came from, and *Apply* goes straight there.
- **Built In** joins the big boards: US tech and tech-adjacent jobs, with pay on most listings.
- **Workday career sites**: paste the careers page of any company that uses Workday (an address with
  `myworkdayjobs.com` in it) and JobQuest searches it for your roles, with full descriptions.
- **Home now offers the big boards** (Indeed, LinkedIn, Dice, Built In) if they're switched off, with
  the same honest note as Settings. In testing, one search with them on found 238 new jobs instead of a
  handful from the small remote-work sites.
- Not possible: ZipRecruiter, Glassdoor, Monster and CareerBuilder block automated reading with bot
  checks, and FlexJobs has no public listings; Google Jobs brings in their listings instead.

## 0.11.0: Real voices, and updates

### The characters sound like themselves
- **Natural voices made on your computer.** The interview dragon and Mossworth now speak with
  natural-sounding voices instead of the browser's robotic ones: no graphics card needed, nothing sent
  anywhere. The voices (about 200 MB) download once, the first time a character speaks.
- **A voice for each character**: Mumblewick is *Master Aldric* (a kindly old British wizard), the
  dragon is *Vyrmathrax the Ancient*, Mossworth is *Spencer* (light and patient) and Bramble is *Micah*
  (bright and bouncy). Try others in **Settings → Voices**, each with a *Hear it* button.
- **Hear it** buttons on Bramble's replies and on Mumblewick's words after a hard day.
- The browser's voices still step in if the natural ones aren't downloaded yet, or are turned off.
- Voices come from Gradium's open Phonon model (Apache-2.0).

### Updates from inside the app
- JobQuest checks GitHub once a day for a newer version (or press **Check now** in Settings →
  Updates). A quiet banner says what's new; **Download** fetches the installer, checks it against
  GitHub's fingerprint for the file, and **Install and restart** updates in place and starts JobQuest
  again. *Not now* hides that version's banner.

## 0.10.0: The long game

### Your applications remember the dates for you
- **Apply, and the follow-up is scheduled.** A reminder to follow up arrives a week after you apply (and
  one more a week later, then it's up to them). Done, Later, or *Draft it* for a ready-to-edit email.
- **Interviews get a date.** Add one from a job's *Dates & notes* tab (or JobQuest asks when you move a
  job to Interviewing). You get a desktop reminder the day before and an hour before, a calendar file
  for Outlook, Google or your phone, and afterwards a quick *How did it go?* that saves your notes and
  queues a **thank-you note**, drafted from what you wrote down.
- **Coming up** on Home: interviews in the next two weeks, reminders that are due, people to check in
  with, and applications that have gone quiet for a month ("No word in 34 days. That's on them, not
  you.") with *Close it* or *Keep waiting*.
- **Got an email?** (Applications): paste a reply from an employer and JobQuest works out which
  application it's about and what changed: a rejection, an interview invite (with the date, if it
  says one), a next step, an offer, or a "we got your application". Nothing changes until you say so.

### Kinder on the hard days
- **Closing a job asks what happened**: they said no, never heard back, I withdrew, filled, I turned
  down an offer. A rejection earns XP for facing it, and a short, kind moment from Mumblewick instead
  of silence, with your own **plan for a day like this** ("When I get a no, I will...", written once),
  a private "what would you tell a friend?" note, and small things to do next (or take the rest of the
  day off). No confetti over bad news.
- **A private journal** (More → Journal): a five-day *write it out* series (based on a study where
  laid-off workers who wrote like this found jobs sooner), a gentle question each day, and prompts for
  the moment: after a rejection, before an interview, after good news. Never scored, never sent to an AI.
- **Gentler days on Home**: today's goals in plain words, each linking to where you do it. The streak
  line is now a week of days you showed up and rested (a quiet day is just a day). In the evening,
  Home recaps what you did, says the search is off duty, and lets you pick **tomorrow's first step**,
  which greets you in the morning. With nothing new to review, Home offers one tiny step on your best
  saved job.
- **Applying, one small step at a time**: saved jobs list four small steps (read the must-haves,
  tailor your resume, a cover letter if they ask, send it), saying which are optional.

### Smarter about the market
- **Ghost-job hints**: listings that are months old, keep getting reposted, read like a "talent pool",
  or come from a company that never replied to you before get a gentle *Maybe a ghost job* note with
  the reasons. Nothing is hidden.
- **Your numbers** (Applications): reply and interview rates, the typical wait for a reply, and what's
  getting replies by where the job came from, how well it fit, and whether you tailored your resume.
  Small numbers say they're too early to read much into.
- **Typical pay for jobs like yours**, from listings JobQuest has seen: shown under your minimum-salary
  preference, and on each job (below, about or above typical).

### People and offers
- **People you know** (Applications, and each job's *Dates & notes*): friends, former coworkers,
  recruiters. Jobs at a company where you know someone say so, with a one-click message: a gentle
  referral ask, "what's it like there?", a hello, or a thank-you, written from your notes. Sending it
  can set a check-in reminder.
- **Offers**: note what was offered, see it against typical pay, put the decision deadline on the
  calendar, line up offers side by side, and draft a polite *ask for more* email from your own figure
  and reasons.

### Smaller things
- The daily chest and interview boss cards are readable in the Calm look (the title was dark on dark).
- Date and time fields match the other fields; the Applications board fits a 1366-pixel-wide screen.
- New achievements: *Still Standing*, *Closure* and *Well Connected*.

## 0.9.0: Meet Bramble and Mossworth

### Tell your job scout what's off
- **Bramble**, a tracker hound, does the searching now (he's in the sidebar corner while he's out
  looking). When New jobs brings back the wrong kind of job, **tell him in plain words**: "some of
  these want too much experience, or COBOL. I don't want that." He turns it into a short list of
  changes and changes nothing until you say yes (untick any you don't want).
- **He remembers.** Skills, words in the title, companies or levels to skip, and "no more than N years
  of experience asked" are checked in code on every search. Matching jobs leave New jobs right away
  and show under Matches → Screened out with the reason, and the fit check is told too. Forget a rule
  and those jobs come back.
- He can change your preferences too (pay, places, work modes, roles) and your path: "I'd like to move
  toward data analytics" has Mumblewick map a new path.
- "Tell Bramble" is on New jobs and Matches, after you pass on a job, in every job's details, and in
  Profile → Job preferences. Without an AI he still understands simple requests ("no COBOL", "nothing
  over 5 years"), and you can add a rule by hand.

### Build or update your resume with Mossworth
- **No resume, or an old one?** Mossworth, a frog scribe, asks easy questions one at a time (your
  jobs, what you did, school, skills) and writes the resume as you talk, live on the page beside the
  chat. One follow-up question per job draws out a detail that makes it stronger.
- **Talk or type.** *Call Mossworth* turns it into a voice call: he asks out loud, with captions and a
  lip-synced frog, and listens (your browser's own speech service, as with the interview call).
- **Only your words.** A bullet with a number or a tool you never mentioned is held back (shown, off,
  with why). Skills he only guessed are offered, not ticked. Click any line to change it.
- **An old resume** is read in seconds: your jobs and bullets are copied exactly, then he asks what's
  changed (still there? a new job since?) and can tidy your bullet points without adding anything.
- Download a clean Word file, or make it your JobQuest resume (the Forge can then tailor it in place
  for each job). Find him on setup's resume step and in Profile.

### Smaller things
- Bramble's chat and the resume builder pause background AI work while they're open, so answers come
  quickly.
- Setup's progress bar uses plain words (no more "Oracle" or "Character").
- Reading a text or PDF resume: an email address on its own line under your name no longer gets joined
  to the line above.
- New achievements: *Fresh Ink* and *Good Dog*.

## 0.8.0: Calm and in control

### You decide how hard the AI works
- **A power meter for the local AI** (bottom of the sidebar, or More on a phone): pick **Low**
  (takes breaks and leaves most of your computer free; slower), **Balanced** (a steady pace with
  short breaks) or **Full** (as fast as it can go; best when you're away). It shows what the AI is
  doing right now, how long it's resting, and how much memory the model is holding.
- **Automatic switches**, each one optional: full power while you're away from the computer (no
  mouse or keyboard for 10 minutes), low power on battery, and background work pauses while a game,
  full-screen video or presentation is open.
- Low power uses fewer processor threads, rests between background jobs (three times as long as each
  job took), and lets go of the model's memory sooner. Things you're waiting on, like a cover
  letter or the interview call, never wait for a rest.
- Also in Settings → Your AI and in the tray menu (AI power). New and existing users get a short,
  friendly note about what local AI asks of a computer, once.

### A calmer, simpler look
- **New default look, Calm**: soft neutral colors, white cards, one quiet accent, a single clean
  typeface, and no glows, tilts or bouncing. **Auto** follows your computer's light or dark setting;
  Calm Day and Calm Night are there too. The playful looks (Tabletop, Cozy, Bouncy, Arcane and the
  palettes) are under Settings → Look and sound → More looks. If you were on Tabletop, you've been
  moved to Auto; switch back any time.
- **Plain words and fewer places**: Home, New jobs, Matches and Applications, with Auto-apply,
  Friends, Profile and Settings under More. Simple line icons instead of emoji.
- **One clear next step on Home**, a short "Today" list, and everything else (this week, job search
  status, bigger goals, achievements, how JobQuest works) folded under More.
- **New jobs**: a plain, readable card with two clear buttons, Pass and Keep. Details beside the card
  are one click away instead of always on.
- **Matches and Applications**: simpler cards (fit, title, company, one line of facts, why it fits),
  a search box and two quiet filters. Your numbers are folded away.
- **Job details**: fit and trustworthiness in plain words, a quiet four-step tracker (Saved, Applied,
  Interviewing, Offer), and one Overview tab with the essentials first and the full scoring under
  "Show all the details".
- **Profile**: the essentials up front, your full profile one click away. The top bar of numbers on
  every page is gone; your level lives in a small chip in the sidebar.

## 0.7.0: The interview call

### Take the interview as a video call
- **The boss calls you.** On a job's 🐉 Prep tab, press *Start the call*: the phone rings, you answer,
  and a dragon hiring manager in a tiny office lair asks the questions out loud, with lip-synced
  speech, live captions (the word being spoken lights up) and a transcript you can open any time.
- **Talk or type.** Answer with your microphone like a real call (your words appear as you speak, and
  it sends when you pause; a longer pause is allowed mid-sentence) or type. Typing is always there.
  Speech is turned into text by your browser's own speech service (Microsoft in Edge, Google in
  Chrome); the call screen says so.
- It listens: the dragon reacts to what you actually said, sometimes asks one follow-up, and ends with
  "what questions do you have for me?" (answered from the job posting only). Grading happens in the
  background, so the conversation never stops for it.
- **After the call**: your score per question, coaching, the boss's HP, XP (+60, twice a day), a
  transcript to download, and *Call again*. Optional camera self-view (never recorded), voice and
  speed settings, and coaching notes in the transcript.
- On a phone, the current question stays on screen while you answer. Hanging up early still counts
  the answers you gave.
- Background AI work pauses during a call and the model is loaded while the phone rings, so the
  dragon answers in seconds instead of half a minute. New achievements: *Face to Face* and *Speak Up*.

### The Forge keeps your resume
- **Upload your resume as a Word file and the Forge edits that file.** Only summary, bullet and skills
  lines are reworded. Your name, contact details, headings, job titles, companies, dates, fonts,
  colors, bullets and layout stay exactly as you made them.
- **PDF or text resumes** are tailored the same way, line by line: every heading, job, date and
  section stays yours, in your order, and the Word download lays your own lines out cleanly.
- **See every change** highlighted against the original wording, and switch any change off. The
  download follows your choices.
- **Stricter honesty.** Rewrites are checked line by line: no new numbers, tools or skills, no duties
  copied from the posting, no dropped figures or skills, about the same length so the page doesn't
  reflow. Then the AI double-checks each change for claims added or left out. Anything that fails is
  held back and shown with the reason.
- Fixed: a rebuilt resume could come out without your name. It now always has your name and contact
  details, and follows your own section order and headings.
- Fixed: PDF resumes came in with typographic ligatures ("staﬀ", "oﬃce"), which keyword matching
  can't read. They're now plain letters. If your resume is a PDF, upload it again to apply this to
  your character sheet and fit scores.

## 0.6.0: Table styles

- **Pick your look** (Character or Settings → Display): four new table styles, free for everyone.
  **Tabletop** (the new default: green felt, walnut panels, jobs as chunky cream playing cards),
  **Cozy Storybook** (warm parchment, gentle and light), **Bright & Bouncy** (white, saturated,
  springy 3D buttons) and **Arcane Glass** (sleek night glass with thin gold). The original Midnight
  look and its level-up palettes are still there.
- **Wide and ultrawide screens**: pages are centered and grow with the monitor instead of hugging the
  left edge. The Hunt gets a bigger card between two rails (how this run is going, and field notes
  for the current card: must-haves, why it fits, gaps, red flags). The Hub puts quests, bounties and
  the scout report in a right-hand rail.
- Fonts are bundled with the app (works offline, no requests to Google Fonts).
- Fixed: the Hunt card's one-line verdict could get squashed on phones.

## 0.5.0: Choose your path

- **Choose your path** (Character → Your path): tell the wizard where you want to go ("data
  analytics", "something with more programming") and he maps the road: jobs you can land now that
  lead there (stepping stones), the entry roles in the new field with an honest readiness score, what
  carries over, what to pick up, and a quest line (+30 XP a step). Pick how hard the Hunt leans in:
  stay the course, blend, or pivot. Searches, the quick filter and fit scoring follow it, and finds
  that move you along get a 🧭 "On your path" badge.
- **Mumblewick the Mostly Wise**, the wizard who does all the AI work: an animated sprite (idle,
  casting, thinking, happy, oops) in the sidebar showing what he's busy with, and in briefs, the
  Forge, boss battles, follow-ups, resume analysis and path planning. Click him for a quip. Chatter
  level in Settings → Display (chatty, some, quiet); Calm mode keeps him still.
- **Fixed: years of experience.** The AI was never told today's date, so a local model counted
  "Present" as whenever its training data ended and undercounted experience. JobQuest now measures
  the work timeline from the resume's dates in code, tells every date-sensitive prompt today's date,
  and shows years in your field alongside the total. Re-roll your analysis (Character page) to fix
  an existing sheet.
- The Squire closes any of its own browser windows left behind by a crash before it starts.

## 0.4.0: The Squire

### More places to find jobs
- **The big boards** (opt-in, Settings): Indeed, LinkedIn, Dice and ClearanceJobs, searched every few
  hours with your roles and locations. Light and polite: a few searches, pauses between requests, no
  sign-in, and an automatic 6-24 hour break whenever a site pushes back. Each board shows when it
  last ran, what it found, or why it's taking a break.
- **We Work Remotely** (remote jobs feed) and **Workable, Recruitee and SmartRecruiters** company
  boards for your watchlist.
- "Check a job" now reads LinkedIn, Dice and ClearanceJobs links directly once the big boards are on.

### The Squire
- Fills in job applications in its own browser window from your saved details, your resume file and
  your answer book; drafts "why us" answers for you to read; marks what needs you.
- Review mode (you press Submit) or auto mode (submits only when every answer is solid, within a daily
  limit). Autopilot can queue every new find above a fit score.
- Optional tailored resume (the Forge) and cover letter for each application.
- Learns the answers you type, keeps a screenshot of each confirmation, marks the job Applied.
- Never solves CAPTCHAs, never signs in to job boards, never invents facts.

## 0.3.0: The Adventure Update

The job hunt becomes a game you can actually enjoy, on any screen size, with friends if you like.

### Find jobs
- **The Hunt**: undecided finds arrive as face-down cards that flip to reveal their rarity. Swipe
  (or ← →) to claim or pass, ↑ to inspect, Z to undo. Combos, sound effects, a first-visit demo, and an
  end-of-trail summary that suggests preference tweaks based on why you pass.
- **Job briefs**: every posting boiled down to boxes (pay, where, schedule, level, must-haves checked
  against your skills, nice-to-haves, duties, tools, perks, deal-breakers). Instant rules-based
  version, upgraded by the AI; the full posting is cleanly formatted one tab away.
- **Check a job**: paste any posting or recruiter message (or a careers-page link) for the same fit,
  legitimacy and brief checks. Never fetches LinkedIn, Indeed and similar sites.
- Loot cards show pay, work mode, level and top requirements at a glance; new *Pay listed* filter.

### Apply and interview
- **The Forge**: a resume tailored to one job, built only from your real resume, with figure and
  skill truth checks, exported to Word.
- **Interview boss battles**: likely questions for that exact job, practice answers, AI grading with
  kind, specific feedback. Good answers damage the boss.
- **Send a raven**: follow-up email drafts after 7 quiet days.
- Quest progress stepper on every job (Claimed → Applied → Interview → Offer), and a journey map on
  the Quest Log.

### Play
- HUD on every page: avatar, level ring, XP bar, streak, quest progress, sound switch.
- Level-up celebrations, quest and achievement banners, floating XP, particle effects.
- **Energy check-in** sizes each day's quests; big asks only on "ready to go" days.
- **Weekly bounties**, a **daily treasure chest** with a job-search tip, a weekly chronicle.
- New achievements (Monster Hunter, Boss Slayer, Master Smith, Ravenmaster, Fellowship, Guild
  Treasure, Know Thyself).
- **Unlockable themes** (Emerald Grove, Crimson Keep, Frost Peak, Golden Age) and a chosen avatar.
- **Calm mode** for low-energy days.

### Together (optional)
- **The Tavern** and the new **Realm** server (`realm/`): accounts, friends, parties with shared weekly
  goals, guilds with roles and weekly chest quests, chat, cheers, leaderboards, profile cards,
  report and block. Party goals and guild chests pay XP in your own game; cheers and friend requests
  arrive as notifications. Only game stats and milestones are shared; job details only if you opt in.
- Deploy a realm with `run-realm.bat` (local/LAN) or `realm/docker-compose.yml` (HTTPS via Caddy).

### Everywhere
- Mobile-friendly layout: bottom tab bar, full-screen job sheet, swipeable cards, stacked Quest Log.
- Web app manifest (add to home screen), groundwork for a hosted website.
- Visible keyboard focus, reduced-motion support.
- Dev/test copies use their own keychain namespace and never run the JobBot migration.

## 0.2.0
- First-launch welcome tour with an on-screen arrow pointing at the tray icon, bookmark prompt, and
  optional desktop shortcut.

## 0.1.0
- First release as JobQuest (formerly JobBot): tray app, resume character sheet, scanning, fit and
  legitimacy checks, cover letters, AI setup wizard, installer.
