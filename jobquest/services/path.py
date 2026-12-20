"""Choose your path: help someone move toward the career they want, not just the one they have.

The user names a goal ("data analytics", "something with programming"). The wizard (AI) works out
which jobs they could land *now* that lead there (bridge roles), how ready they are for the goal
itself, what carries over, what's missing, and a short quest line. The scanner then searches for
bridge and goal roles, and fit scoring credits jobs that move them along, as much as they ask
(focus: stay on the current road, blend both, or pivot).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from .. import prompts
from ..db import session_scope
from ..llm import LLMProvider
from ..models import Profile
from ..schemas import Score100, StrList, Text
from . import game, timeline

Focus = Literal["stay", "blend", "pivot"]


class PathRole(BaseModel):
    title: Text = Field(default="", description="Plain job title as employers post it")
    why: Text = Field(default="", description="One sentence: which of their real experience makes this reachable")
    readiness: Score100 = Field(default=50, description="0-100: how ready they are to be hired for it today")
    search_terms: StrList = Field(default_factory=list, description="2-3 job-board search phrases")
    salary_range: Text = Field(default="", description="Typical US base pay at the level they'd enter, e.g. '$55k-$70k'")


class PathStep(BaseModel):
    title: Text = Field(default="", description="A concrete step, e.g. 'Learn SQL joins and GROUP BY'")
    detail: Text = Field(default="", description="One or two sentences: what to do and why it matters for the goal")
    kind: Literal["learn", "build", "certify", "apply", "network", "resume"] = "learn"
    effort: Text = Field(default="", description="Rough effort, e.g. 'a few evenings', '2-3 weeks'")
    resource: Text = Field(default="", description="Optional: a well-known free or low-cost resource by name (no URLs)")


class PathPlan(BaseModel):
    goal: Text = Field(default="", description="The goal as a short field or role name, e.g. 'Data Analyst'")
    goal_class: Text = Field(default="", description="An RPG class name for who they're becoming, e.g. 'Data Alchemist'")
    readiness: Score100 = Field(default=40, description="0-100 readiness for the goal roles today")
    transferable: StrList = Field(default_factory=list, description="3-6 things from their background that carry over (cite evidence)")
    gaps: StrList = Field(default_factory=list, description="3-6 most important missing skills or proof, most important first")
    bridge_roles: list[PathRole] = Field(default_factory=list, description="4-6 roles they could land now that move toward the goal")
    goal_roles: list[PathRole] = Field(default_factory=list, description="2-4 entry-level roles in the goal field itself")
    quests: list[PathStep] = Field(default_factory=list, description="5-8 ordered steps, smallest first")
    keywords: StrList = Field(default_factory=list, description="8-15 skills/keywords for the goal field, for matching jobs")
    summary: Text = Field(default="", description="Two short sentences (under 45 words), warm and honest, in the voice of a kindly, slightly quirky wizard mentor")


async def plan(provider: LLMProvider, goal: str, focus: Focus) -> dict:
    with session_scope() as s:
        profile = s.get(Profile, 1)
        if profile is None or not profile.analysis:
            raise LookupError("Build your character sheet first.")
        sheet = (profile.analysis or {}).get("sheet") or {}
        resume = profile.resume_text or ""
    from .matching import compact_profile

    result = await provider.complete_json(
        prompts.system("career_path"),
        prompts.render("career_path", goal=goal.strip()[:300], profile=compact_profile({"sheet": sheet}),
                       timeline=timeline.describe(resume)[0], focus=focus),  # fmt: skip
        PathPlan,
        max_tokens=5000,
    )
    first = get() is None
    data = result.model_dump() | {
        "wish": goal.strip()[:300],
        "focus": focus,
        "done": [],
        "rewarded": [],
        "made_at": datetime.now(timezone.utc).isoformat(),
        "model": provider.model,
    }
    _save(data)
    if first:
        game.award("path_chosen", note=data.get("goal") or goal[:80])
    return data


def get() -> dict | None:
    with session_scope() as s:
        profile = s.get(Profile, 1)
        return ((profile.analysis or {}).get("path") if profile else None) or None


def _save(path: dict | None) -> None:
    with session_scope() as s:
        profile = s.get(Profile, 1)
        if profile is None:
            return
        analysis = dict(profile.analysis or {})
        if path is None:
            analysis.pop("path", None)
        else:
            analysis["path"] = path
        profile.analysis = analysis  # reassign so SQLAlchemy sees the JSON change


def set_focus(focus: Focus) -> dict | None:
    path = get()
    if path is None:
        return None
    path["focus"] = focus
    _save(path)
    return path


def clear() -> None:
    _save(None)


def toggle_step(index: int, done: bool) -> tuple[dict | None, dict]:
    path = get()
    if path is None or not 0 <= index < len(path.get("quests") or []):
        return path, {}
    finished = set(path.get("done") or [])
    rewarded = set(path.get("rewarded") or [])
    newly = done and index not in rewarded  # unticking and re-ticking can't farm XP
    if done:
        finished.add(index)
        rewarded.add(index)
    else:
        finished.discard(index)
    path["done"], path["rewarded"] = sorted(finished), sorted(rewarded)
    _save(path)
    reward = game.award("path_step", note=(path["quests"][index] or {}).get("title", "")[:120]) if newly else {}
    return path, reward


def roles_for_search(path: dict | None) -> tuple[list[str], list[str]]:
    """(titles, search phrases) to add to the scanner's searches for this focus, best first."""
    if not path or path.get("focus", "stay") == "stay":
        return [], []
    bridge = sorted(path.get("bridge_roles") or [], key=lambda r: r.get("readiness", 0), reverse=True)
    goal = sorted(path.get("goal_roles") or [], key=lambda r: r.get("readiness", 0), reverse=True)
    picked = bridge[:3] + goal[:2] if path["focus"] == "pivot" else bridge[:2] + goal[:1]
    titles = [r["title"] for r in picked if r.get("title")]
    phrases = [t for r in picked for t in (r.get("search_terms") or [])[:2]]
    return titles, phrases


def prompt_block(path: dict | None) -> str:
    """What fit scoring needs to know about the user's goal."""
    if not path or path.get("focus", "stay") == "stay":
        return "None set: score fit for their current career."
    roles = ", ".join(r["title"] for r in (path.get("bridge_roles") or []) + (path.get("goal_roles") or []) if r.get("title"))
    weight = {"blend": "Weigh progress toward the goal about equally with fit for their current career.",
              "pivot": "They are actively changing careers: a job that builds toward the goal and that they can realistically land is worth more than a perfect match for their old path."}[path["focus"]]  # fmt: skip
    return (
        f"They want to move toward: {path.get('goal') or path.get('wish')} (their words: \"{path.get('wish', '')}\").\n"
        f"Stepping-stone and goal roles: {roles}.\nGoal-field skills: {', '.join(path.get('keywords') or [])}.\n{weight}"
    )
