"""Where a job is applied to, and how well the Squire can handle it there."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from ...models import Job


@dataclass
class Target:
    url: str
    ats: str  # greenhouse | lever | ashby | workable | recruitee | smartrecruiters | workday | icims | other | board_only
    support: str  # full: fill + (optionally) submit · assist: fill what it can, the user drives · none
    note: str = ""


# host suffix → system
_HOSTS = [
    ("greenhouse.io", "greenhouse"), ("grnh.se", "greenhouse"), ("lever.co", "lever"), ("ashbyhq.com", "ashby"),
    ("workable.com", "workable"), ("recruitee.com", "recruitee"), ("smartrecruiters.com", "smartrecruiters"),
    ("myworkdayjobs.com", "workday"), ("myworkdaysite.com", "workday"), ("icims.com", "icims"),
    ("taleo.net", "taleo"), ("successfactors.com", "successfactors"), ("jobvite.com", "jobvite"),
    ("bamboohr.com", "bamboohr"), ("jazzhr.com", "jazzhr"), ("applytojob.com", "jazzhr"), ("breezy.hr", "breezy"),
    ("paylocity.com", "paylocity"), ("adp.com", "adp"), ("ultipro.com", "ukg"), ("rippling.com", "rippling"),
]  # fmt: skip
FULL = {"greenhouse", "lever", "ashby", "workable", "recruitee", "smartrecruiters", "bamboohr", "jazzhr", "breezy"}
# Their own "easy apply" needs a signed-in account; automating that risks the user's account.
BOARD_ONLY = ("linkedin.com", "indeed.com", "dice.com", "clearancejobs.com", "ziprecruiter.com", "glassdoor.com", "monster.com")


def system_for(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    for suffix, name in _HOSTS:
        if host == suffix or host.endswith("." + suffix):
            return name
    if re.search(r"[?&]gh_jid=", url):
        return "greenhouse"  # a company careers page embedding a Greenhouse form
    return "other"


def form_url(url: str, ats: str) -> str:
    """Jump straight to the application form where the system has a predictable address."""
    parsed = urlparse(url)
    path = parsed.path.rstrip("/")
    if ats == "lever" and re.fullmatch(r"/[^/]+/[0-9a-f-]{36}", path):
        return f"{parsed.scheme}://{parsed.netloc}{path}/apply"
    if ats == "ashby" and re.fullmatch(r"/[^/]+/[0-9a-f-]{36}", path):
        return f"{parsed.scheme}://{parsed.netloc}{path}/application"
    if ats == "workable" and re.fullmatch(r"/j/[A-Z0-9]+", path):
        return f"{parsed.scheme}://{parsed.netloc}{path}/apply"
    return url


def target_for(job: Job) -> Target:
    candidates = [u for u in (job.apply_url, job.url) if u and u.startswith("http")]
    for url in candidates:
        host = (urlparse(url).hostname or "").lower()
        if any(host == d or host.endswith("." + d) for d in BOARD_ONLY):
            continue
        ats = system_for(url)
        if ats in FULL:
            return Target(form_url(url, ats), ats, "full")
        return Target(url, ats, "assist", _ASSIST_NOTE.get(ats, "An application site the Squire doesn't know well: it fills what it recognizes and you finish."))
    board = (urlparse(job.url).hostname or "this site").removeprefix("www.") if job.url else "this site"
    return Target(
        job.url or "",
        "board_only",
        "none",
        f"This job only takes applications through {board}'s own apply button, which needs your account there. "
        "The Squire won't drive job-board accounts (they suspend accounts that use bots), so apply there yourself.",
    )


_ASSIST_NOTE = {
    "workday": "Workday asks you to make an account with each employer. Sign in or create it, and the Squire fills each page as you go.",
    "icims": "iCIMS usually needs an account. Sign in and the Squire fills each page as you go.",
    "taleo": "Taleo needs an account and has many pages. Sign in and the Squire fills each page as you go.",
}
