"""Learning from what someone does with jobs: what they save and apply to rises, what they pass on sinks.

LinkedIn found per-term feedback counts (skills, titles, companies) were 7 of its 10 most useful ranking features,
from very little data per person. JobQuest does the same with the person's own actions and nothing else:

  positive   saved (1), applied (2), interviewing or an offer (3). A rejection after applying still counts as applied:
             it says nothing about whether the job was the right kind.
  negative   passed on (1.5), aimed by the reason they gave: "pay" and "sketchy" teach nothing about the kind of job,
             "location" only about remote vs on-site, "company" only about that company, "seniority" only the level.
  decay      a 30-day half-life, so changing tastes win out.

Per term, affinity = log((pos + 1) / (neg + 1)); per job, a weighted mean over its terms that have any history.
The score moves by at most 10 points, and a note explains the biggest reason when it moves a lot. Each person's
own database (session_scope), so on a shared JobQuest nobody's choices steer anyone else's results.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select

from ..db import session_scope
from ..models import Job
from ..sources.textmatch import contains_phrase
from . import dedupe
from .experience import LEVEL_NAMES, job_level

HALF_LIFE_DAYS = 30
MAX_POINTS = 10
HISTORY = 500  # most recent decisions considered: plenty, and keeps a scan quick
WEIGHTS = {"title": 0.45, "company": 0.2, "skill": 0.15, "level": 0.1, "mode": 0.1}
POSITIVE = {"saved": 1.0, "applied": 2.0, "interviewing": 3.0, "offer": 3.0}
PASS_WEIGHT = 1.5
ALL_KINDS = frozenset(WEIGHTS)
PASS_TEACHES = {"vibe": {"title", "company", "skill"}, "skills": {"title", "skill"}, "seniority": {"level"}, "location": {"mode"},
                "company": {"company"}, "pay": set(), "sketchy": set()}  # fmt: skip
_SKIP_WORDS = {"senior", "junior", "lead", "principal", "staff", "intern", "entry", "level", "mid", "associate", "i", "ii", "iii", "iv",
               "1", "2", "3", "4", "and", "of", "the", "for", "to", "in", "with", "a", "an", "or", "on", "at"}  # fmt: skip


def _skill_names(skill: str) -> list[str]:
    return [a.strip() for a in re.split(r"[/,()]| or ", skill) if len(a.strip()) >= 2] or [skill]


def terms(job: Job, skills: list[str]) -> dict[str, list[str]]:
    """The things about a job someone might like or not: words of its title (two-word phrases first, as they read
    best in a note), the company, their skills it asks for, its level, remote or on-site."""
    words = [w for w in dedupe.title_key(job.title, job.company).split() if w not in _SKIP_WORDS]
    title = list(dict.fromkeys([f"{a} {b}" for a, b in zip(words, words[1:])] + words))
    text = f"{job.title}\n{(job.description or '')[:4000]}"
    found_skills = [s for s in skills if any(contains_phrase(text, alt) for alt in _skill_names(s))]
    level, _ = job_level(job.title or "")
    company = dedupe.company_key(job.company)
    return {
        "title": title,
        "company": [company] if company else [],
        "skill": found_skills,
        "level": [str(level)] if level is not None else [],
        "mode": ["remote"] if job.remote else ["onsite"] if job.remote is False else [],
    }


def _aware(when: datetime | None) -> datetime | None:
    if when is None:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


@dataclass
class Affinity:
    pos: dict[tuple[str, str], float] = field(default_factory=lambda: defaultdict(float))
    neg: dict[tuple[str, str], float] = field(default_factory=lambda: defaultdict(float))
    n_pos: dict[tuple[str, str], int] = field(default_factory=lambda: defaultdict(int))
    n_neg: dict[tuple[str, str], int] = field(default_factory=lambda: defaultdict(int))
    company_names: dict[str, str] = field(default_factory=dict)  # key -> how the company writes its name
    skills: list[str] = field(default_factory=list)
    decisions: int = 0

    def add(self, job: Job, weight: float, kinds: set[str] | frozenset[str]) -> None:
        if not kinds or not weight:
            return
        self.decisions += 1
        for kind, values in terms(job, self.skills).items():
            if kind not in kinds:
                continue
            for value in values:
                key = (kind, value)
                if weight > 0:
                    self.pos[key] += weight
                    self.n_pos[key] += 1
                else:
                    self.neg[key] -= weight
                    self.n_neg[key] += 1
                if kind == "company":
                    self.company_names.setdefault(value, job.company)

    def value(self, key: tuple[str, str]) -> float | None:
        pos, neg = self.pos.get(key, 0.0), self.neg.get(key, 0.0)
        if pos + neg < 0.5:
            return None  # no history worth the name
        return math.log((pos + 1) / (neg + 1))

    def score(self, job: Job) -> tuple[int, str | None]:
        """(points to add to the rule score, a note saying why when it's a big move)."""
        if not self.decisions:
            return 0, None
        combined = 0.0
        best: tuple[float, tuple[str, str]] | None = None
        for kind, values in terms(job, self.skills).items():
            seen = [(self.value((kind, v)), (kind, v)) for v in values]
            seen = [(a, key) for a, key in seen if a is not None]
            if not seen:
                continue
            combined += WEIGHTS[kind] * sum(a for a, _ in seen) / len(seen)
            for a, key in seen:
                if best is None or abs(a) > abs(best[0]) + 1e-9:  # ties: the first (title phrases come first)
                    best = (a, key)
        points = max(-MAX_POINTS, min(MAX_POINTS, round(MAX_POINTS * math.tanh(combined))))
        note = self._why(best, points) if best and abs(points) >= 3 else None
        return points, note

    def _why(self, best: tuple[float, tuple[str, str]], points: int) -> str | None:
        a, (kind, value) = best
        if (a < 0) != (points < 0):
            return None
        n = self.n_neg[(kind, value)] if a < 0 else self.n_pos[(kind, value)]
        if n < 2:
            return None
        what = {
            "title": f"{value} roles",
            "company": f"jobs at {self.company_names.get(value, value)}",
            "skill": f"jobs asking for {value}",
            "level": f"{LEVEL_NAMES[int(value)]} roles" if value.isdigit() and int(value) < len(LEVEL_NAMES) else "roles at this level",
            "mode": "remote roles" if value == "remote" else "on-site roles",
        }[kind]
        return f"You've passed on {n} {what}" if a < 0 else f"Like {n} {what} you saved or applied to"


def build(skills: list[str]) -> Affinity:
    """Everything this person's own decisions say, newest first (decayed by age)."""
    model = Affinity(skills=list(skills))
    now = datetime.now(timezone.utc)
    with session_scope() as s:
        rows = s.scalars(select(Job).where(Job.user_status.isnot(None)).order_by(Job.status_updated_at.desc()).limit(HISTORY)).all()
        for job in rows:
            when = _aware(job.status_updated_at) or _aware(job.found_at) or now
            decay = 0.5 ** (max(0.0, (now - when).total_seconds() / 86400) / HALF_LIFE_DAYS)
            status = job.user_status
            if status in POSITIVE:
                model.add(job, POSITIVE[status] * decay, ALL_KINDS)
            elif status == "closed" and job.applied_at is not None:
                model.add(job, POSITIVE["applied"] * decay, ALL_KINDS)  # turned down after applying: still the right kind of job
            elif status == "hidden":
                model.add(job, -PASS_WEIGHT * decay, PASS_TEACHES.get(job.pass_reason or "", ALL_KINDS))
    return model
