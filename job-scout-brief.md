# JobScout: Project Brief for Claude Code

## What we're building
**JobScout** is a self-hosted web app that finds jobs, scores how well each one fits the user, scores how legitimate each posting is (0–100), drafts tailored cover letters, and tracks applications. It's multi-user: it runs locally first, and can later be deployed to a server where anyone can make an account.

**The goal:** make job searching fast, organized, and a little fun. Open the app, see a ranked feed of real, well-matched jobs, generate a cover letter in one click, and drag the job across a tracker board.

---

## How to work on this
- **Build it.** This is not a learning exercise. Write complete, working code and explain key decisions briefly.
- **Keep code clean, modular, and organized.** One responsibility per module, clear names, type hints, and no giant files. Don't let the project get messy.
- **Work in milestones** (below). Get each one running end to end before starting the next.
- **Ask before any decision that's hard to reverse**, such as database schema shape, auth approach, or adding a paid service.
- **Never hardcode secrets.** Use `.env` and provide a `.env.example`.

---

## Tech stack
| Layer | Choice |
|---|---|
| Backend | **Python 3.12 + FastAPI**, SQLAlchemy 2.0, Alembic migrations, Pydantic v2 |
| Database | **SQLite** for local development; **PostgreSQL** in Docker and production (same models) |
| Background jobs | APScheduler (in-process) to start; keep it swappable for a real queue later |
| Frontend | **React + Vite + TypeScript**, Tailwind CSS, TanStack Query, React Router |
| AI | Provider abstraction: **Ollama by default**, with optional **Anthropic (Claude)** or **OpenAI** API keys per user |
| Embeddings | Ollama `nomic-embed-text` (or the provider's embedding model) |
| Packaging | **Docker Compose** (api, web, db, ollama) so friends can run it with one command |
| Quality | pytest, ruff, mypy (backend); ESLint + Prettier (frontend) |

---

## Core features (version 1)

### 1. Accounts and profiles
- Sign up and log in with email and password (argon2 hashing), using secure HTTP-only session cookies or JWT. Pick one and explain why.
- Each user's data is fully isolated. No user can ever see another user's jobs, resumes, or keys.
- **Profile settings:**
  - Target job titles and keywords, plus excluded keywords
  - Remote, hybrid, or onsite preference, and preferred locations or states
  - Minimum salary
  - Employment types: full-time, W2 contract, 1099, C2C
  - Security clearance held (None / Public Trust / Secret / TS / TS/SCI), and whether to boost jobs that require it
  - Certifications (for example Security+), years of experience, education status
- **Multiple resume variants** per user (for example Systems Admin, Oracle Developer, Data/BI), uploaded as PDF or DOCX and parsed to text and structured skills.

### 2. Job ingestion (sources are plug-ins)
Build a `JobSource` interface. Each source is its own module that returns normalized `JobPosting` objects.

**Use official and public APIs first** (verify current terms, rate limits, and key requirements before building each one):
- **USAJOBS API** (federal jobs, free key)
- **Adzuna API** (aggregator, free tier)
- **Jooble API** (aggregator, free key)
- **Remotive API** (remote jobs)
- **Greenhouse, Lever, and Ashby public job board APIs.** Many companies host jobs on these, and the endpoints are public. Let users add company board slugs they want to watch, such as CACI or SpaceX.
- **Manual import:** paste any job URL or the raw description text and the app parses it. This covers Dice, ClearanceJobs, LinkedIn, Indeed, and anything else.

**About scraping Dice, Indeed, ClearanceJobs, and LinkedIn:**
- Their terms of service generally prohibit scraping, and they actively block bots. **Do not build scrapers for these into the default app.**
- If a scraper module is ever added, it must be **off by default**, clearly labeled, rate-limited, respect robots.txt, and be enabled only by the self-hosting admin. It must never run for users of a public deployment.
- Prefer manual URL or paste import, plus optional parsing of job-alert emails the user forwards or pastes in.

**Normalization and deduplication:**
- Normalize each posting to: title, company, location, remote type, salary range, employment type, clearance required, posted date, URL, source, and the full description.
- **Detect duplicate postings across sources and staffing firms.** Several recruiting firms often post the same end-client job word for word. Group near-identical descriptions (text similarity or embeddings) and show "Posted by 3 firms" on one card. This prevents duplicate submissions to the same client.

### 3. Match score (0–100)
Score each job against the user's profile and best-matching resume variant:
- **Skills overlap:** required vs. preferred skills found in the resume
- **Experience:** required years vs. the user's years
- **Hard blockers:** a degree required with no "or equivalent experience" clause, a clearance the user lacks, location or onsite conflicts, pay below the user's minimum
- **Semantic similarity:** embeddings of the resume vs. the job description
- **LLM rubric pass:** a short structured judgment

**Output:** a score plus **"Why it fits"**, **"Gaps"**, and **"Blockers"** bullets, and the **recommended resume variant** to send.

### 4. Legitimacy score (0–100)
A transparent, signal-based score. **Always show the breakdown, never just the number.** Each signal has a weight, and a short LLM review summarizes the findings.

**Positive signals:**
- The company domain exists and is older than about 1 year (RDAP/WHOIS)
- The company website has a careers page that lists this job, or the job is on the company's own ATS (Greenhouse, Lever, Workday, iCIMS)
- For government contractors, the company is registered in **SAM.gov** (Entity API, free key)
- A salary range is listed, and the description is specific (named tools, team, client, or program)
- Recruiter contact details use the company's email domain

**Red flags:**
- Requests for payment, equipment purchases, bank details, or SSN early in the process
- Contact only through Telegram, WhatsApp, or a personal Gmail
- Pay far above market for the stated experience
- A vague or generic, AI-template description
- The same job reposted constantly (a possible ghost job)
- A posting older than 30–45 days
- A company with no web presence

**Display labels:** 80–100 **Likely legit**, 50–79 **Verify first**, and under 50 **Caution**.

Label the result as a heuristic estimate, not a guarantee.

### 5. AI cover letter drafts
- Generate a cover letter from the job description, the chosen resume variant, and the user's profile.
- **Never invent experience.** Use only facts in the resume or profile. List any gaps separately for the user instead of glossing over them in the letter.
- Default to about 250–350 words, in a warm, direct tone the user can adjust. Mention relocation or remote preference only if relevant.
- Editable in the browser, with export to **DOCX** (python-docx). Use **left-aligned text, not justified**, and a clean header with the user's name and contact line.
- Save each version with the job.

### 6. Application tracker
- A Kanban board with columns **Saved → Applied → Recruiter Contact → Interviewing → Offer → Rejected/Closed**.
- Each card shows the match score, legitimacy score, source, salary, the last-updated date, notes, contacts (recruiter name and email), and attached cover letters.
- **Follow-up reminders:** flag cards with no update in 7 days.

### 7. Feed and search
- A home feed of new jobs ranked by match score, filterable by legitimacy, remote, salary, clearance, source, and date posted.
- **Saved searches** that run on a schedule (for example every 6 hours), with a badge for new results.
- One-click actions: **Save**, **Hide**, **Generate cover letter**, **Mark applied**.

---

## AI provider abstraction
- An `LLMProvider` interface with implementations `OllamaProvider`, `AnthropicProvider`, and `OpenAIProvider`, each offering `complete()`, `complete_json()`, and `embed()`.
- **Ollama is the default.** Suggest small models that run on a normal PC (for example a 7–8B instruct model) and pick one in config.
- Users can add their own Claude or OpenAI API key in settings. **Encrypt the keys at rest** (Fernet, with the key in `.env`), and never log them.
- Every LLM prompt lives in its own file under `prompts/`, and every structured output is validated with Pydantic.
- Degrade gracefully: if the LLM is down, rule-based scoring still works.

---

## Security and multi-user requirements
- Password hashing with argon2, plus rate limiting on login.
- A per-user ownership check on every query; add tests that prove isolation.
- Encrypted API keys, and no secrets in the repo.
- CORS locked to the frontend origin, and CSRF protection if using cookie sessions.
- An admin role for whoever hosts the app: manage users and toggle sources.
- Never send user data to a third-party AI provider unless that user configured their own key.

---

## Project structure
```
job-scout/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI routers (auth, jobs, profiles, resumes, tracker, letters)
│   │   ├── core/           # config, security, db session
│   │   ├── models/         # SQLAlchemy models
│   │   ├── schemas/        # Pydantic schemas
│   │   ├── services/       # matching, legitimacy, cover letters, dedupe
│   │   ├── sources/        # one module per job source + base interface
│   │   ├── llm/            # provider interface + implementations
│   │   ├── prompts/        # prompt templates
│   │   └── scheduler/      # saved-search jobs
│   ├── alembic/
│   └── tests/
├── frontend/
│   └── src/ (pages, components, api client, hooks)
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## Milestones
1. **Skeleton:** repo, Docker Compose, FastAPI health check, React app, database and migrations, linting, and a README with run steps.
2. **Accounts and profiles:** sign up and log in, profile settings, and resume upload and parsing.
3. **Ingestion:** the `JobSource` interface, manual URL/paste import, and the first two APIs (USAJOBS and Adzuna), plus normalization and dedupe.
4. **Match scoring:** rules plus embeddings plus an LLM rubric, with an explanations UI.
5. **Legitimacy scoring:** signal checks (RDAP, careers page, SAM.gov, red-flag detection) and a breakdown UI.
6. **Feed:** ranked feed, filters, saved searches, and the scheduler.
7. **Cover letters:** generation, editor, and DOCX export.
8. **Tracker:** Kanban board, notes, contacts, and reminders.
9. **More sources:** Jooble, Remotive, and Greenhouse/Lever/Ashby company watchlists.
10. **Packaging and polish:** one-command `docker compose up`, a first-run setup wizard, an admin panel, and deployment notes (reverse proxy with HTTPS, for example Caddy).

---

## Definition of done (version 1)
- [ ] A friend can clone the repo, copy `.env.example`, run `docker compose up`, create an account, and use every feature
- [ ] Jobs from at least 3 sources plus manual import show up deduplicated, with match and legitimacy scores and explanations
- [ ] Cover letters generate without inventing experience, are editable, and export to DOCX
- [ ] The tracker board works with drag and drop and follow-up flags
- [ ] Works fully offline-capable with Ollama, with Claude or OpenAI optional per user
- [ ] Tests cover scoring logic, dedupe, and per-user data isolation
- [ ] No secrets in the repo; the README covers setup, sources, terms-of-service notes, and deployment

---

## First user's profile (seed or test data)
Use this as a realistic test profile:
- **Target titles:** Systems Administrator, Intune/Endpoint Engineer, SCCM/MECM Engineer, Oracle PL/SQL Developer, Oracle APEX Developer, Oracle DBA (junior), BI/Dashboard Developer, Power BI Developer, Tier 2 IT Support
- **Clearance:** active Secret. **Certification:** CompTIA Security+ (IAT Level II)
- **Experience:** about 5 years in IT (systems administration, endpoint, VMware, Veeam) and about 2.5 years in Oracle APEX and PL/SQL development; Power BI and PowerShell automation
- **Education:** B.S. in progress (75+ credits), so flag jobs that require a degree with no equivalency clause
- **Preferences:** remote preferred, or relocation to TX, NC, TN, or GA; high pay; full-time or W2 contract
- **Resume variants:** Systems Administrator, IT Support, Oracle Developer/DBA, Data/BI Analyst, General

---

## Start here
Begin with **Milestone 1**. Propose the final folder layout and Docker Compose services, confirm the auth approach (session cookies vs. JWT) with me, then build the skeleton so `docker compose up` shows a working login page and API health check.
