"""The job brief: a posting boiled down to the handful of facts people actually decide on.

Two ways to make one:
  rule_brief(job)        instant, no AI: pay, work mode, years, degree, plus requirement/duty/benefit
                         lists pulled from the posting's own section headings
  ai_brief(provider, …)  the AI reads the whole posting and fills the same boxes, more cleanly

Either way the result has the same shape, so the UI shows boxes right away and quietly upgrades
them when the AI version lands.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .. import prompts
from ..llm import LLMProvider
from ..models import Job
from ..schemas import JobBrief

MAX_DESCRIPTION_CHARS = 9000
MAX_ITEMS = 8

# ---------- section headings ----------

def _heading(core: str) -> re.Pattern[str]:
    # Anchored at the start of the line, so list items that merely mention "experience" aren't headings.
    prefix = r"^(?:our |the |key |primary |essential |core |main |basic |minimum |required |job |role )*"
    return re.compile(prefix + "(?:" + core + ")", re.I)


_SECTIONS: list[tuple[str, re.Pattern[str]]] = [
    ("nice_to_have", _heading(r"nice[- ]to[- ]haves?|preferred|bonus|desired|pluses|extra credit|it would be (great|nice)|ideally")),
    ("must_have", _heading(
        r"requirements?|qualifications?|what you('|’)?ll need|what we('|’)?re looking for|what you bring|must[- ]haves?|"
        r"about you|who you are|you have|you('|’)?ll thrive|you should have|the ideal candidate|skills( and \w+)?$|"
        r"experience$|competencies|your (skills|experience|background)")),
    ("responsibilities", _heading(
        r"responsibilit|duties|what you('|’)?ll (be )?do|what you will do|day[- ]to[- ]day|your (impact|role|mission)|"
        r"in this role|role$|job$|overview of the role|key tasks|you will$")),
    ("benefits", _heading(r"benefits|perks|what we offer|why (join|work)|we offer|what('|’)?s in it for you|compensation|rewards")),
]
_STOP_SECTION = _heading(r"about (us|the company|[A-Z])|who we are|our (story|company|mission)|equal (opportunity|employment)|EEO|how to apply|application process|disclaimer")

_TOOLS = [
    "Python", "Java", "JavaScript", "TypeScript", "C#", "C++", "Go", "Rust", "Ruby", "PHP", "Kotlin", "Swift", "Scala", "R",
    "SQL", "PostgreSQL", "MySQL", "SQL Server", "Oracle", "MongoDB", "Redis", "Snowflake", "BigQuery", "Databricks",
    "AWS", "Azure", "GCP", "Google Cloud", "Kubernetes", "Docker", "Terraform", "Ansible", "Puppet", "Chef", "Jenkins",
    "GitHub", "GitLab", "Git", "CI/CD", "Linux", "Windows Server", "Active Directory", "Entra ID", "Intune", "SCCM",
    "Microsoft 365", "Office 365", "Exchange", "PowerShell", "Bash", "VMware", "Hyper-V", "Citrix", "ServiceNow", "Jira",
    "Confluence", "Salesforce", "SAP", "Workday", "Tableau", "Power BI", "Excel", "Looker", "dbt", "Airflow", "Spark",
    "Kafka", "React", "Angular", "Vue", "Node.js", "Django", "Flask", "FastAPI", ".NET", "Spring", "GraphQL", "REST",
    "Splunk", "SIEM", "CrowdStrike", "Okta", "Palo Alto", "Cisco", "Fortinet", "TCP/IP", "DNS", "DHCP", "SOC 2",
    "ISO 27001", "NIST", "HIPAA", "PCI", "Figma", "Adobe", "Photoshop", "HubSpot", "Zendesk", "QuickBooks", "Epic",
    "Machine Learning", "PyTorch", "TensorFlow", "LLM", "OpenAI", "Pandas", "NumPy", "Agile", "Scrum",
]
_TOOL_RES = [(t, re.compile(r"(?<![\w.+#])" + re.escape(t) + r"(?![\w+#])", re.I if len(t) > 3 else 0)) for t in _TOOLS]

_PAY_RE = re.compile(
    r"(?P<cur>[$£€])\s?(?P<a>\d[\d,]*(?:\.\d+)?)\s?(?P<ak>[kK])?"
    r"(?:\s?(?:-|–|—|to)\s?[$£€]?\s?(?P<b>\d[\d,]*(?:\.\d+)?)\s?(?P<bk>[kK])?)?"
    r"(?P<tail>[^\n.;]{0,30})"
)
_YEARS_RE = re.compile(r"(\d{1,2})\s?(?:\+|plus)?\s?(?:(?:-|–|to)\s?(\d{1,2})\s?)?\+?\s?years?", re.I)
_DEGREES = [("Bachelor's degree", r"bachelor'?s|\bB\.?S\.?\b|\bB\.?A\.?\b"), ("Master's degree", r"master'?s"),
            ("Associate's degree", r"associate'?s degree"), ("PhD", r"ph\.?d|doctorate"),
            ("High school diploma", r"high school|\bGED\b"), ("Degree", r"\bdegree\b")]
_CLEARANCE_RE = re.compile(r"(TS/SCI|top secret|secret clearance|public trust|security clearance|active clearance)", re.I)


_BOILERPLATE = re.compile(r"originally posted|posted on \w+|apply (now|here|today)|click here|see (more|all) jobs|view (this|the) job", re.I)


def _clean_item(text: str) -> str:
    text = re.sub(r"^[\s•\-–*·●▪◦>]+|\s+$", "", text)
    head = re.split(r"(?<=\w):\s", text, maxsplit=1)[0]  # "Own security reviews: lead our…" → "Own security reviews"
    if len(head) >= 12 and head != text:
        text = head
    else:
        text = re.split(r"(?<=[a-z0-9)])\.\s", text, maxsplit=1)[0]  # first sentence
    text = text.rstrip(".;,")
    return text if len(text) <= 120 else text[:117].rsplit(" ", 1)[0] + "…"


def _sections(description: str) -> dict[str, list[str]]:
    # Inline ALL-CAPS headings ("… end-to-end. ESSENTIAL DUTIES AND RESPONSIBILITIES Serve as …") get their own line.
    text = re.sub(r"(?<=[.!?])\s+([A-Z][A-Z &/,'-]{8,60}[A-Z])\s+(?=[A-Z])", r"\n\1\n", description)
    found: dict[str, list[str]] = {}
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        words = len(line.split())
        if words <= 8 and len(line) <= 70 and not re.search(r"[.!?]$", line):
            label = line.rstrip(":").strip()
            if _STOP_SECTION.search(label):
                current = None
                continue
            kind = next((key for key, pattern in _SECTIONS if pattern.search(label)), None)
            if kind:
                current = kind
                continue
            if line.endswith(":"):  # some other heading ("Location:"): leave the section
                current = None
                continue
        if current and 3 <= words <= 60 and not _BOILERPLATE.search(line):
            items = found.setdefault(current, [])
            if len(items) < MAX_ITEMS:
                item = _clean_item(line)
                if item and item not in items:
                    items.append(item)
    return found


def _pay(job: Job, text: str) -> dict:
    if (job.salary_min or job.salary_max) and job.source != "manual":
        return {"min": job.salary_min, "max": job.salary_max, "currency": "USD", "period": "year", "text": job.salary_text or ""}
    for m in _PAY_RE.finditer(text):
        a = float(m["a"].replace(",", "")) * (1000 if m["ak"] else 1)
        b = float(m["b"].replace(",", "")) * (1000 if m["bk"] else 1) if m["b"] else None
        tail = m["tail"].lower()
        hourly = bool(re.search(r"/\s?h(ou)?r|hour|hourly", tail))
        if hourly and a < 500 or a >= 15000:
            currency = {"$": "USD", "£": "GBP", "€": "EUR"}[m["cur"]]
            return {"min": a, "max": b if b and b >= a else None, "currency": currency,
                    "period": "hour" if hourly else "year", "text": m.group(0).strip()}  # fmt: skip
    return {"min": None, "max": None, "currency": "USD", "period": "year", "text": job.salary_text or ""}


def _work_mode(job: Job, text: str) -> str:
    lowered = f"{job.location or ''} {text[:4000]}".lower()
    if re.search(r"\bhybrid\b", lowered):
        return "hybrid"
    if job.remote:
        return "remote"
    if re.search(r"\b(on-?site|in[- ]office|in person)\b", lowered):
        return "onsite"
    if job.remote is False:
        return "onsite"
    return "remote" if re.search(r"\bremote\b", lowered) else "unclear"


def _schedule(job: Job, text: str) -> str:
    parts = []
    kind = job.employment_type or ""
    if not kind:
        m = re.search(r"\b(full[- ]time|part[- ]time|contract(?:-to-hire)?|temporary|internship|freelance|seasonal)\b", text, re.I)
        kind = m.group(1) if m else ""
    if kind:
        parts.append(kind.replace("_", " ").replace("-", " ").title().replace("Full Time", "Full-time").replace("Part Time", "Part-time"))
    shift = re.search(r"\b(night shift|day shift|weekends?|on[- ]call|rotating shifts?|monday\s?(?:-|–|to|through)\s?friday|\d{1,2}(?::\d{2})?\s?(?:am|pm)\s?(?:-|–|to)\s?\d{1,2}(?::\d{2})?\s?(?:am|pm))", text, re.I)
    if shift:
        parts.append(shift.group(1)[0].upper() + shift.group(1)[1:])
    return " · ".join(parts)


def _seniority(job: Job, years: int | None) -> str:
    title = job.title.lower()
    for word, level in (("intern", "entry"), ("principal", "principal"), ("staff", "lead"), ("lead", "lead"), ("head of", "lead"),
                        ("senior", "senior"), ("sr", "senior"), ("iii", "senior"), ("junior", "junior"), ("jr", "junior"),
                        ("entry", "entry"), ("associate", "junior"), ("ii", "mid")):  # fmt: skip
        if re.search(rf"\b{re.escape(word)}\b", title):
            return level
    if years is None:
        return ""
    return "entry" if years <= 1 else "junior" if years <= 2 else "mid" if years <= 5 else "senior"


def rule_brief(job: Job) -> dict:
    text = job.description or ""
    sections = _sections(text)
    years_match = next(
        (m for m in _YEARS_RE.finditer(text)
         if not re.match(r"\s*(of age|old)", text[m.end() : m.end() + 10], re.I)
         and re.search(r"experience|background|working", text[max(0, m.start() - 40) : m.end() + 100], re.I)),
        None,
    )  # fmt: skip
    years = int(years_match.group(1)) if years_match else None
    education = ""
    for label, pattern in _DEGREES:
        degree = re.search(pattern, text, re.I)
        if degree:
            education = label
            snippet = text[degree.start() : degree.end() + 140].split("\n")[0]
            if re.search(r"equivalent|in lieu|or related experience", snippet, re.I):
                education += " (or equivalent experience)"
            break
    extras = []
    clearance = _CLEARANCE_RE.search(text)
    if clearance:
        extras.append(f"Clearance: {clearance.group(1)}")
    if re.search(r"U\.?S\.? citizen", text):
        extras.append("U.S. citizenship required")
    if re.search(r"(no|not|unable to) (offer |provide )?(visa )?sponsor", text, re.I):
        extras.append("No visa sponsorship")
    travel = re.search(r"(\d{1,2})\s?%\s?travel|travel (up to )?(\d{1,2})\s?%", text, re.I)
    if travel:
        extras.append(f"Travel up to {travel.group(1) or travel.group(3)}%")
    tools = [name for name, pattern in _TOOL_RES if pattern.search(text)][:12]
    first_sentence = re.split(r"(?<=[.!?])\s", re.sub(r"\s+", " ", text).strip(), maxsplit=1)[0] if text else ""
    first_sentence = re.sub(r"^(?:[A-Z]{3,}\s)+(?=[A-Z][a-z])", "", first_sentence)  # "SUMMARY Responsible…" → "Responsible…"
    return JobBrief(
        summary=first_sentence if 30 <= len(first_sentence) <= 220 and len(first_sentence.split()) >= 8 else "",
        pay=_pay(job, text),  # type: ignore[arg-type]
        work_mode=_work_mode(job, text),
        location=job.location or "",
        schedule=_schedule(job, text),
        seniority=_seniority(job, years),
        experience=f"{years_match.group(0).strip()} experience" if years_match and years and years < 25 else "",
        education=education,
        must_have=sections.get("must_have", []),
        nice_to_have=sections.get("nice_to_have", []),
        responsibilities=sections.get("responsibilities", [])[:5],
        tools=tools,
        benefits=sections.get("benefits", [])[:6],
        extras=extras,
    ).model_dump() | {"source": "rules"}


async def ai_brief(provider: LLMProvider, job: Job) -> dict:
    prompt = prompts.render(
        "job_brief",
        title=job.title,
        company=job.company,
        location=job.location or "unspecified",
        remote={True: "yes", False: "no"}.get(job.remote, "unclear"),  # type: ignore[arg-type]
        salary=job.salary_text or (f"{job.salary_min}–{job.salary_max} per year" if job.salary_min else "not given separately"),
        employment_type=job.employment_type or "unspecified",
        description=(job.description or "")[:MAX_DESCRIPTION_CHARS],
    )
    result = await provider.complete_json(prompts.system("job_brief"), prompt, JobBrief, max_tokens=1800)
    data = result.model_dump()
    # Structured pay from the job board beats anything read out of prose.
    if (job.salary_min or job.salary_max) and job.source != "manual":  # pasted jobs: trust the wording (e.g. hourly)
        data["pay"] = {**data["pay"], "min": job.salary_min, "max": job.salary_max, "period": "year"}
    data["must_have"] = data["must_have"][:MAX_ITEMS]
    data["nice_to_have"] = data["nice_to_have"][:MAX_ITEMS]
    return data | {"source": "ai", "model": provider.model, "generated_at": datetime.now(timezone.utc).isoformat()}


RULES_VERSION = 2  # bump when rule_brief improves, so stored rule briefs get redone


def brief_for(job: Job) -> dict:
    """The stored brief, making (and storing) a rules-based one first if needed.

    Call inside a session: the rules brief is cached on the row, since it takes a few ms per job and
    the feed lists hundreds."""
    current = job.brief or {}
    if current.get("source") == "ai" or current.get("rules_v") == RULES_VERSION:
        return current
    fresh = rule_brief(job) | {"rules_v": RULES_VERSION}
    if current.get("ai_failed"):
        fresh["ai_failed"] = True
    job.brief = fresh
    return fresh


def glance(brief: dict) -> dict:
    """The few facts a job card shows."""
    return {
        "pay": brief.get("pay"),
        "work_mode": brief.get("work_mode"),
        "seniority": brief.get("seniority"),
        "schedule": brief.get("schedule"),
        "must_have": (brief.get("must_have") or [])[:3],
        "tools": (brief.get("tools") or [])[:5],
        "summary": brief.get("summary") or "",
        "source": brief.get("source"),
    }


# ---------- requirement checks against the character sheet ----------

_ALIASES = {
    "microsoft 365": ["m365", "office 365", "o365"], "active directory": ["ad ", "entra"], "javascript": ["js"],
    "kubernetes": ["k8s"], "google cloud": ["gcp"], "amazon web services": ["aws"], "powershell": ["ps1"],
}


def check_requirements(items: list[str], analysis: dict, gaps: list[str] | None = None) -> list[dict]:
    """Mark each requirement 'have' when a skill or credential from the character sheet is named in it,
    'gap' when the fit review listed it as missing, else 'unknown' (we don't guess)."""
    sheet = analysis.get("sheet") or {}
    names = [s.get("name", "") for s in sheet.get("skills", [])] + [p.get("name", "") for p in sheet.get("perks", [])]
    terms: list[tuple[str, str]] = []
    for name in names:
        clean = name.strip()
        if len(clean) < 2:
            continue
        terms.append((clean, clean.lower()))
        for alias in _ALIASES.get(clean.lower(), []):
            terms.append((clean, alias))
    gap_words = [g.lower() for g in (gaps or [])]
    checks = []
    for item in items:
        lowered = f" {item.lower()} "
        hit = next((label for label, term in terms if re.search(r"(?<![\w+#])" + re.escape(term.strip()) + r"(?![\w+#])", lowered)), None)
        if hit:
            checks.append({"text": item, "status": "have", "skill": hit})
            continue
        gap = any(_overlap(item.lower(), g) for g in gap_words)
        checks.append({"text": item, "status": "gap" if gap else "unknown", "skill": None})
    return checks


def _overlap(a: str, b: str) -> bool:
    words_a = {w for w in re.findall(r"[a-z0-9+#.]{3,}", a)} - _STOPWORDS
    words_b = {w for w in re.findall(r"[a-z0-9+#.]{3,}", b)} - _STOPWORDS
    return len(words_a & words_b) >= 2 or (len(words_b) == 1 and bool(words_a & words_b))


_STOPWORDS = {"and", "the", "with", "for", "experience", "years", "year", "strong", "knowledge", "skills", "ability",
              "working", "work", "plus", "using", "understanding", "familiarity", "proficiency", "required", "preferred"}  # fmt: skip
