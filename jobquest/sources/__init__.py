"""Registry of job sources. Add a new source by implementing JobSource and listing it here.

Most sources are official or public APIs. The big boards (Indeed, LinkedIn, Dice, ClearanceJobs)
have no API and forbid automated access in their terms; they're marked `unofficial` and only run
after the user opts in (setting `scrapers_ok`). See big_boards.py and polite.py.
"""

from __future__ import annotations

from .base import JobPosting, JobSource, SearchQuery, SourceError
from .big_boards import BuiltIn, ClearanceJobs, Dice, Indeed, LinkedIn
from .google_jobs import GoogleJobs
from .company_boards import Ashby, Greenhouse, Lever, Recruitee, SmartRecruiters, Workable, Workday
from .keyed_apis import Adzuna, Jooble, USAJobs
from .remote_boards import Arbeitnow, Himalayas, Jobicy, RemoteOK, Remotive, WeWorkRemotely

ALL_SOURCES: dict[str, JobSource] = {
    s.key: s
    for s in [
        Indeed(),
        LinkedIn(),
        Dice(),
        ClearanceJobs(),
        GoogleJobs(),
        BuiltIn(),
        Himalayas(),
        Remotive(),
        RemoteOK(),
        Jobicy(),
        Arbeitnow(),
        WeWorkRemotely(),
        Greenhouse(),
        Lever(),
        Ashby(),
        Workable(),
        Recruitee(),
        SmartRecruiters(),
        Workday(),
        USAJobs(),
        Adzuna(),
        Jooble(),
    ]
}

__all__ = ["ALL_SOURCES", "JobPosting", "JobSource", "SearchQuery", "SourceError"]
