"""Spotting one job listed several times: on different boards, reposted, or under a slightly different title.

Boards copy each other, so the same opening often turns up two or three times in one scan. JobQuest keeps one
card per job, remembers the other places it's listed (so the best apply link wins), and counts the repeats for
the ghost-job hints.

  key        company + title + place, each tidied up: "Acme, Inc." = "ACME"; "Sr. Help Desk Tech (Remote)" =
             "senior help desk tech"; "Columbus, Ohio" = "columbus,oh". Different on-site cities are different jobs
             (companies post one opening per office), but a listing with no place matches any place.
  near-dup   the same company within 30 days, nearly the same title, and a nearly word-for-word description (a
             64-bit simhash with company boilerplate left out), which catches retitled reposts.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Job
from ..sources.polite import US_STATES

# Company boards: their apply link goes straight to the employer, so it beats a job board's.
ATS_SOURCES = {"greenhouse", "lever", "ashby", "workable", "recruitee", "smartrecruiters", "workday"}
NEAR_DUP_DAYS = 30
NEAR_DUP_BITS = 3  # simhash distance: 0-3 of 64 bits is the same text give or take a sentence
NEAR_DUP_TITLE = 0.9
MAX_ALSO_AT = 8

_STATE_NAMES = {name.lower(): abbr.lower() for abbr, name in US_STATES.items()}
_STATE_ABBRS = {abbr.lower() for abbr in US_STATES}

# ---------------------------------------------------------------- tidying names


def _ascii(text: str | None) -> str:
    """Lowercase ASCII: 'Société Générale' -> 'societe generale'."""
    if not text:
        return ""
    folded = unicodedata.normalize("NFKD", text)
    return folded.encode("ascii", "ignore").decode().lower()


_COMPANY_SUFFIXES = {"inc", "incorporated", "llc", "l", "lc", "ltd", "limited", "corp", "corporation", "co", "company",
                     "gmbh", "plc", "lp", "llp", "pllc", "sa", "ag", "bv", "nv", "pty", "careers", "jobs", "hiring"}  # fmt: skip


def company_key(name: str | None) -> str:
    """'The Acme Company, Inc.' -> 'acme'. Falls back to every word when stripping would leave nothing."""
    words = re.findall(r"[a-z0-9]+", _ascii(name).replace("&", " and "))
    core = list(words)
    if core and core[0] == "the":
        core = core[1:]
    while core and core[-1] in _COMPANY_SUFFIXES:
        core.pop()
    return " ".join(core or words)


_ABBREVIATIONS = {
    "sr": "senior", "snr": "senior", "jr": "junior", "mgr": "manager", "eng": "engineer", "engr": "engineer",
    "dev": "developer", "admin": "administrator", "asst": "assistant", "assoc": "associate", "mgmt": "management",
    "coord": "coordinator", "rep": "representative", "spec": "specialist", "sys": "systems", "svc": "service",
    "svcs": "services", "sw": "software", "swe": "software engineer", "sde": "software development engineer",
    "ops": "operations", "techn": "technician", "tech": "technician",
}  # fmt: skip
# Words that say how or where, not what: two listings differing only in these are the same job.
_NOISE_WORDS = {"remote", "hybrid", "onsite", "wfh", "fulltime", "parttime", "contract", "temporary", "temp", "permanent",
                "w2", "1099", "c2c", "urgent", "urgently", "usa", "us"}  # fmt: skip
# Words that can also be part of a job's name ("Contract Manager", "US Tax Manager", "Temporary Housing Coordinator"):
# dropped from a title's tail ("- Contract"), never from the name itself.
_NAME_WORDS = {"contract", "temporary", "temp", "us", "usa", "permanent"}
_NOISE_PHRASES = re.compile(
    r"\b(work from home|full[ -]time|part[ -]time|on[ -]site|in[ -]office|apply now|hiring now|now hiring|immediate start|"
    r"start immediately|immediately|sign[ -]on bonus|relocation (assistance|available|provided)|m/f/d|f/m/d|m/w/d|f/m/x|w/m/d)\b"
)
_LEVEL_WORDS = re.compile(r"\b(senior|sr|junior|jr|lead|principal|staff|intern|entry|associate|i{1,3}|iv|[1-4])\b")
_REQ_ID = re.compile(r"\b(req(uisition)?|job|id|ref)\s*(#|no\.?|number)?\s*[:#]?\s*[a-z]*\d[\w-]*|#\s*\w*\d\w*")


def _looks_like_place_or_noise(segment: str) -> bool:
    """A title tail like 'Remote', 'Columbus, OH', 'United States' or 'R-10442' rather than part of the job's name."""
    seg = segment.strip(" .")
    if not seg:
        return True
    if _NOISE_PHRASES.search(seg) or any(w in _NOISE_WORDS for w in re.findall(r"[a-z0-9]+", seg)):
        return True
    if re.search(r"\d{4,}|\b[a-z]{0,3}-?\d{3,}\b|\$", seg):  # requisition numbers, pay
        return True
    if re.search(r",\s*([a-z]{2})\b", seg) and re.search(r",\s*([a-z]{2})\b", seg).group(1) in _STATE_ABBRS:  # type: ignore[union-attr]
        return True
    if any(re.search(rf"\b{re.escape(name)}\b", seg) for name in _STATE_NAMES):
        return True
    return bool(re.fullmatch(r"(united states|united kingdom|canada|anywhere|worldwide|nationwide|multiple locations|various locations)", seg))


def title_key(title: str | None, company: str | None = None) -> str:
    """'Sr. Help Desk Tech II (Remote) - Columbus, OH - R12345' -> 'senior help desk technician ii'.

    Keeps level words (II vs III, Senior vs Junior are different jobs) and specialisms ('- Backend')."""
    text = _ascii(title)
    # Brackets: keep them only when they hold a level ("(Senior)"); otherwise they're place, mode, IDs or "(m/f/d)".
    text = re.sub(r"[(\[{]([^)\]}]*)[)\]}]", lambda m: f" {m.group(1)} " if _LEVEL_WORDS.search(m.group(1)) and not _looks_like_place_or_noise(m.group(1)) else " ", text)
    segments = [s for s in re.split(r"\s+[-–—|/@]\s+|\s+at\s+|:\s+", text) if s.strip()]
    if segments:
        text = " ".join([segments[0]] + [s for s in segments[1:] if not _looks_like_place_or_noise(s)])
    text = _REQ_ID.sub(" ", _NOISE_PHRASES.sub(" ", text))
    words = []
    for word in re.findall(r"[a-z0-9][a-z0-9+#]*", text):
        if re.fullmatch(r"\d{4,}|[a-z]{0,3}\d{3,}[a-z0-9]*", word):  # leftover requisition codes
            continue
        word = _ABBREVIATIONS.get(word, word)
        if word in _NOISE_WORDS and word not in _NAME_WORDS:
            continue
        words.extend(word.split())
    company_words = company_key(company).split()
    if company_words and len(words) > len(company_words):  # "Acme Software Engineer" -> "software engineer"
        n = len(company_words)
        for i in range(len(words) - n + 1):
            if words[i : i + n] == company_words:
                del words[i : i + n]
                break
    return " ".join(words) or " ".join(re.findall(r"[a-z0-9]+", _ascii(title)))


def place_key(location: str | None, remote: bool | None) -> str:
    """'remote', 'columbus,oh', 'oh', or '' when the listing doesn't say."""
    loc = _ascii(location)
    if remote is True or re.search(r"\b(remote|anywhere|worldwide|work from home|wfh)\b", loc):
        return "remote"
    parts = [p.strip(" .") for p in re.split(r"[,;|/]|\s+-\s+", loc) if p.strip(" .")]
    state = city = None
    for part in parts:
        bare = re.sub(r"\s*\d{5}(-\d{4})?$", "", part).strip()  # "TX 78701"
        if bare in _STATE_ABBRS:
            state = state or bare
        elif bare in _STATE_NAMES:
            state = state or _STATE_NAMES[bare]
        elif bare in ("united states", "usa", "us", "u.s", "united states of america"):
            continue
        elif city is None and bare and not re.search(r"\d", bare):
            city = re.sub(r"\s+", " ", bare)
    if city and state:
        return f"{city},{state}"
    return state or city or ""


def key(company: str | None, title: str | None, location: str | None, remote: bool | None) -> str:
    return f"{company_key(company)}|{title_key(title, company)}|{place_key(location, remote)}"[:500]


def _prefix_range(prefix: str) -> tuple[str, str]:
    """Rows whose key starts with `prefix`, as an index-friendly range (prefix ends in '|', and '}' sorts right after it)."""
    return prefix, prefix[:-1] + chr(ord(prefix[-1]) + 1)


def places_match(a: str, b: str) -> bool:
    return a == b or not a or not b


def _split(k: str) -> tuple[str, str, str]:
    parts = (k or "").split("|")
    return (parts + ["", "", ""])[0], (parts + ["", "", ""])[1], (parts + ["", "", ""])[2]


# ---------------------------------------------------------------- near-identical descriptions

# Sentences every posting from a company shares (equal opportunity, benefits, "about us"): they'd make two different
# jobs at one company look alike, so the fingerprint leaves them out.
_BOILERPLATE = re.compile(
    r"equal (employment )?opportunity|\beeo\b|affirmative action|without regard to|reasonable accommodation|disabilit|"
    r"veteran|e-verify|drug[- ]free|background (check|screen)|401\(?k\)?|paid time off|\bpto\b|dental|vision insurance|"
    r"medical|health insurance|benefits|about (us|the company)|who we are|our mission|privacy (policy|notice)|recruit(ing|ment) fraud|"
    r"employer\b|pay range|salary range|compensation",
    re.I,
)


def simhash(text: str | None) -> str | None:
    """A 64-bit fingerprint of the posting's own words (16 hex digits), or None when it's too short to tell."""
    if not text:
        return None
    sentences = re.split(r"(?<=[.!?])\s+|\n+", text[:20000])
    kept = " ".join(s for s in sentences if not _BOILERPLATE.search(s))
    words = re.findall(r"[a-z0-9]+", _ascii(kept))[:1500]
    if len(words) < 40:
        return None
    shingles = {" ".join(words[i : i + 3]) for i in range(len(words) - 2)}
    hashes = [format(int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(), "big"), "064b") for s in shingles]
    half = len(hashes) / 2
    bits = "".join("1" if column.count("1") > half else "0" for column in zip(*hashes))
    return f"{int(bits, 2):016x}"


def distance(a: str | None, b: str | None) -> int:
    if not a or not b:
        return 64
    return (int(a, 16) ^ int(b, 16)).bit_count()


def title_similarity(a: str, b: str) -> float:
    """How alike two tidied titles are (0-1). One that only adds a word or two to the other ("Help Desk Technician"
    vs "Help Desk Technician Tier 1") counts as nearly the same: with a word-for-word description, it's a repost."""
    if not a or not b:
        return 0.0
    ratio = SequenceMatcher(None, a, b).ratio()
    short, long = sorted((a.split(), b.split()), key=len)
    if set(short) <= set(long) and len(long) - len(short) <= 2 and len(short) >= 2:
        ratio = max(ratio, 0.92)
    return ratio


# ---------------------------------------------------------------- finding the original


def _aware(when: datetime | None) -> datetime | None:
    if when is None:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def find_original(s: Session, job: Job) -> Job | None:
    """The card this posting duplicates, if JobQuest already has one. `job` needs dedupe_key and simhash set."""
    company, title, place = _split(job.dedupe_key)
    low, high = _prefix_range(f"{company}|{title}|")
    for row in s.scalars(select(Job).where(Job.dedupe_key >= low, Job.dedupe_key < high, Job.stage != "duplicate").order_by(Job.id)):
        if row is not job and places_match(_split(row.dedupe_key)[2], place):
            return row
    if not job.simhash or not company:
        return None
    since = datetime.now(timezone.utc) - timedelta(days=NEAR_DUP_DAYS)
    low, high = _prefix_range(f"{company}|")
    rows = s.scalars(select(Job).where(Job.dedupe_key >= low, Job.dedupe_key < high, Job.stage != "duplicate", Job.simhash.isnot(None),
                                       Job.found_at >= since).order_by(Job.id).limit(500))  # fmt: skip
    for row in rows:
        if row is job:
            continue
        _, row_title, row_place = _split(row.dedupe_key)
        if places_match(row_place, place) and distance(row.simhash, job.simhash) <= NEAR_DUP_BITS and title_similarity(row_title, title) >= NEAR_DUP_TITLE:
            return row
    return None


def merge_into(original: Job, dup: Job) -> None:
    """Fold a duplicate listing into the card JobQuest keeps: count it, remember where else it's listed, and take
    whatever it has that the card lacks (the employer's own apply link, the pay, an earlier post date)."""
    original.duplicate_count = (original.duplicate_count or 0) + 1
    links = list(original.also_at or [])
    url = dup.apply_url or dup.url
    if url and url not in {original.url, original.apply_url} and all(link.get("url") != url for link in links):
        links.append({"source": dup.source, "url": url})
        original.also_at = links[-MAX_ALSO_AT:]
    if dup.source in ATS_SOURCES and original.source not in ATS_SOURCES and url:
        original.apply_url = url  # straight to the employer beats a board's redirect
    if not (original.salary_min or original.salary_max) and (dup.salary_min or dup.salary_max):
        original.salary_min, original.salary_max = dup.salary_min, dup.salary_max
        original.salary_text = original.salary_text or dup.salary_text
    first, other = _aware(original.posted_at), _aware(dup.posted_at)
    if other and (first is None or other < first):
        original.posted_at = other  # it's been up since the earliest listing: the ghost hints and "apply early" should know
    if len(original.description or "") < 200 and len(dup.description or "") > len(original.description or ""):
        original.description = dup.description
