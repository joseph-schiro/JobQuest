"""RPG layer: XP, levels, streaks (with rest days), daily quests and achievements.

Design goal: reward *small* steps. Someone burned out should be able to open the app,
read one job, and still feel progress. Rest is explicitly rewarded, never punished.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select

from ..db import session_scope
from ..events import bus
from ..models import Achievement, GameState, Job, XPEvent

XP_TABLE: dict[str, int] = {
    "profile_created": 100,
    "preferences_set": 50,
    "daily_checkin": 10,
    "rest_day": 15,
    "job_viewed": 2,
    "job_saved": 10,
    "job_applied": 50,
    "note_added": 5,
    "letter_written": 15,
    "hunt_decision": 2,
    "boss_hit": 8,
    "party_goal": 100,
    "followup_sent": 15,
    "resume_forged": 20,
    "manual_added": 5,
    "bounty_complete": 0,  # amount varies per bounty
    "guild_chest": 40,
    "boss_defeated": 120,
    "path_chosen": 40,
    "boss_call": 60,
    "boss_call_voice": 0,  # marker for the "Speak Up" achievement
    "path_step": 30,
    "resume_built": 40,
    "scout_taught": 0,  # marker for the "Good Dog" achievement
    "energy_checkin": 5,
    "rejection_logged": 25,  # a real answer: facing it counts
    "loop_closed": 10,  # closed a quiet or finished application
    "interview_logged": 10,  # wrote down how an interview went
    "reached_out": 15,  # messaged someone you know
    "status_interviewing": 150,
    "status_offer": 500,
    "quest_complete": 0,  # amount varies per quest
}
# Caps per day so XP reflects effort, not clicking.
DAILY_CAPS: dict[str, int] = {
    "job_viewed": 10,
    "note_added": 5,
    "letter_written": 5,
    "daily_checkin": 1,
    "rest_day": 1,
    "hunt_decision": 25,
    "boss_hit": 12,
    "energy_checkin": 1,
    "daily_chest": 1,
    "path_chosen": 1,
    "path_step": 5,
    "boss_call": 2,
    "resume_built": 1,
    "scout_taught": 1,
    "reached_out": 3,
}
# Rewarded once per job, ever: un-saving and re-saving (or undo in the Hunt) can't farm XP.
ONCE_PER_JOB = {"job_saved", "job_applied", "status_interviewing", "status_offer", "hunt_decision", "boss_defeated", "followup_sent", "resume_forged",
                "rejection_logged", "loop_closed"}

# Early levels come quickly and each brings a new title: early wins matter most when you're burned out.
LEVEL_TITLES = [
    (1, "Wanderer"),
    (2, "Seeker"),
    (3, "Apprentice Scout"),
    (5, "Pathfinder"),
    (8, "Journeyman"),
    (12, "Veteran Scout"),
    (16, "Champion of the Hunt"),
    (20, "Legend"),
]


@dataclass(frozen=True)
class QuestDef:
    key: str
    title: str
    description: str
    kind: str  # XP event kind that progresses it
    target: int
    reward: int


QUEST_POOL = [
    QuestDef("scout", "Scout the Loot", "Look over 3 job finds", "job_viewed", 3, 20),
    QuestDef("mark", "Mark a Target", "Save a job you like", "job_saved", 1, 20),
    QuestDef("strike", "Strike!", "Apply to one job", "job_applied", 1, 60),
    QuestDef("journal", "Keep a Journal", "Add a note to a tracked job", "note_added", 1, 15),
    QuestDef("double", "Double Strike", "Apply to two jobs", "job_applied", 2, 100),
    QuestDef("survey", "Survey the Land", "Look over 6 job finds", "job_viewed", 6, 30),
    QuestDef("scribe", "Scribe", "Draft a cover letter", "letter_written", 1, 25),
    QuestDef("hunt", "Go Hunting", "Decide on 5 finds in the Hunt", "hunt_decision", 5, 25),
    QuestDef("spar", "Sparring Practice", "Practice 2 interview answers", "boss_hit", 2, 30),
]
GENTLE_POOL = [  # low-energy days: one tiny step is plenty
    QuestDef("patrol", "A Short Patrol", "Decide on 3 finds in the Hunt", "hunt_decision", 3, 20),
    QuestDef("glance", "Just a Glance", "Look over 2 job finds", "job_viewed", 2, 15),
    QuestDef("journal", "Keep a Journal", "Add a note to a tracked job", "note_added", 1, 15),
]
BOLD_POOL = [  # high-energy days
    QuestDef("double", "Double Strike", "Apply to two jobs", "job_applied", 2, 100),
    QuestDef("hunt_big", "Grand Hunt", "Decide on 12 finds in the Hunt", "hunt_decision", 12, 45),
    QuestDef("scribe", "Scribe", "Draft a cover letter", "letter_written", 1, 25),
]
ENERGY_LEVELS = ("low", "okay", "high")

# Weekly bounties: bigger, optional challenges that rotate every Monday (and show off what JobQuest can do).
BOUNTY_POOL = [
    QuestDef("smith", "Smith's Commission", "Forge a tailored resume for a job", "resume_forged", 1, 80),
    QuestDef("sparring", "Sparring Partner", "Practice 3 interview answers", "boss_hit", 3, 90),
    QuestDef("raven", "Ravenkeeper", "Send a follow-up email", "followup_sent", 1, 60),
    QuestDef("big_game", "Big Game", "Decide on 25 finds in the Hunt", "hunt_decision", 25, 100),
    QuestDef("far_scout", "Far Scout", "Check a job you found somewhere else", "manual_added", 1, 60),
    QuestDef("three_strikes", "Three Strikes", "Apply to 3 jobs", "job_applied", 3, 150),
    QuestDef("wordsmith", "Wordsmith's Week", "Draft 2 cover letters", "letter_written", 2, 80),
    QuestDef("treasure", "Treasure Seeker", "Open 4 daily chests", "daily_chest", 4, 70),
    QuestDef("self_check", "Know Your Strength", "Check in on your energy on 4 days", "energy_checkin", 4, 60),
]
CHECKIN_QUEST = QuestDef("show_up", "Show Up", "Open JobQuest today. That counts.", "daily_checkin", 1, 10)


@dataclass(frozen=True)
class AchievementDef:
    key: str
    title: str
    description: str
    icon: str


ACHIEVEMENTS = [
    AchievementDef("awakening", "Awakening", "Create your character from a resume", "✨"),
    AchievementDef("cartographer", "Cartographer", "Set your search preferences", "🗺️"),
    AchievementDef("first_loot", "First Loot", "JobQuest found your first match", "💰"),
    AchievementDef("legendary", "Legendary Drop", "Find a 90%+ match", "🌟"),
    AchievementDef("collector", "Collector", "Save 10 jobs", "🎒"),
    AchievementDef("wordsmith", "Wordsmith", "Write your first cover letter", "🪶"),
    AchievementDef("first_strike", "First Strike", "Apply to your first job", "⚔️"),
    AchievementDef("bounty_hunter", "Bounty Hunter", "Apply to 10 jobs", "🏹"),
    AchievementDef("parley", "Parley", "Reach the interview stage", "🗣️"),
    AchievementDef("treasure", "Treasure Claimed", "Receive an offer", "👑"),
    AchievementDef("kindled", "Kindled", "3-day streak", "🔥"),
    AchievementDef("unbroken", "Unbroken", "7-day streak", "🛡️"),
    AchievementDef("self_care", "Self-Care", "Take a rest day. Rest is part of the journey.", "🌙"),
    AchievementDef("weekly_goal", "Steady Hands", "Hit your weekly application goal", "🎯"),
    AchievementDef("hunter", "Monster Hunter", "Decide on 50 finds in the Hunt", "🐉"),
    AchievementDef("smith", "Master Smith", "Forge a tailored resume", "⚒️"),
    AchievementDef("ravenmaster", "Ravenmaster", "Send 3 follow-up emails", "🐦‍⬛"),
    AchievementDef("fellowship", "Fellowship", "Reach a weekly party goal with friends", "🤝"),
    AchievementDef("treasure_hunter", "Guild Treasure", "Help your guild open 3 weekly chests", "🧰"),
    AchievementDef("boss_slayer", "Boss Slayer", "Defeat an interview boss in practice", "🗡️"),
    AchievementDef("self_aware", "Know Thyself", "Check in on your energy 5 times", "🔋"),
    AchievementDef("pathfinder", "Pathfinder", "Choose the path you want to walk", "🧭"),
    AchievementDef("trailblazer", "Trailblazer", "Complete 3 steps on your path", "🥾"),
    AchievementDef("face_to_face", "Face to Face", "Finish a practice interview call with the dragon", "📞"),
    AchievementDef("speak_up", "Speak Up", "Answer an interview call out loud", "🎙️"),
    AchievementDef("fresh_ink", "Fresh Ink", "Build or update your resume with Mossworth", "🐸"),
    AchievementDef("good_dog", "Good Dog", "Teach Bramble what to skip", "🐕"),
    AchievementDef("still_standing", "Still Standing", "Log a rejection, and keep going", "🌱"),
    AchievementDef("well_connected", "Well Connected", "Reach out to 3 people you know", "📇"),
    AchievementDef("closure", "Closure", "Close 5 applications that ran their course", "📪"),
]


def level_for_xp(xp: int) -> int:
    # Total XP to reach level n = 50 * n * (n - 1): L2=100, L3=300, L4=600, L5=1000 …
    return int((1 + math.sqrt(1 + 8 * xp / 100)) / 2)


def xp_for_level(level: int) -> int:
    return 50 * level * (level - 1)


def title_for_level(level: int) -> str:
    return [t for lvl, t in LEVEL_TITLES if level >= lvl][-1]


def today() -> date:
    return date.today()  # local day — streaks follow the user's clock


def _state(s) -> GameState:  # type: ignore[no-untyped-def]
    state = s.get(GameState, 1)
    if state is None:
        state = GameState(id=1, xp=0, streak=0, best_streak=0)
        s.add(state)
        s.flush()
    return state


def _iso_week(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def energy_today(d: date | None = None) -> str | None:
    d = d or today()
    with session_scope() as s:
        note = s.scalar(
            select(XPEvent.note).where(XPEvent.kind == "energy_checkin", XPEvent.day == d.isoformat()).order_by(XPEvent.id.desc()).limit(1)
        )
    return note if note in ENERGY_LEVELS else None


def daily_quests(d: date | None = None, energy: str | None = None) -> list[QuestDef]:
    """Today's quests: the check-in plus picks sized to how the user says they feel."""
    d = d or today()
    energy = energy if energy is not None else energy_today(d)
    seed = int(hashlib.sha256(d.isoformat().encode()).hexdigest(), 16)
    if energy == "low":
        return [CHECKIN_QUEST, GENTLE_POOL[seed % len(GENTLE_POOL)]]
    pool = list(QUEST_POOL) if energy == "high" else [q for q in QUEST_POOL if q.key != "double"]  # big asks only on bold days
    picks = []
    if energy == "high":
        picks.append(BOLD_POOL[seed % len(BOLD_POOL)])
        pool = [q for q in pool if q.key != picks[0].key and q.kind != picks[0].kind]
    for _ in range(2 if energy != "high" else 1):
        picks.append(pool.pop(seed % len(pool)))
        seed //= 7
    return [CHECKIN_QUEST, *picks]


def weekly_bounties(d: date | None = None) -> list[QuestDef]:
    """Three bounties per ISO week, the same all week."""
    d = d or today()
    seed = int(hashlib.sha256(("bounty" + _iso_week(d)).encode()).hexdigest(), 16)
    pool = list(BOUNTY_POOL)
    picks = []
    for _ in range(3):
        picks.append(pool.pop(seed % len(pool)))
        seed //= 11
    return picks


def bounty_status(d: date | None = None) -> list[dict]:
    d = d or today()
    week, week_start = _iso_week(d), (d - timedelta(days=d.weekday())).isoformat()
    out = []
    with session_scope() as s:
        for b in weekly_bounties(d):
            progress = s.scalar(select(func.count()).select_from(XPEvent).where(XPEvent.kind == b.kind, XPEvent.day >= week_start)) or 0
            done = bool(s.scalar(select(func.count()).select_from(XPEvent).where(XPEvent.kind == "bounty_complete", XPEvent.note == f"{week}:{b.key}")))
            out.append({"key": b.key, "title": b.title, "description": b.description, "progress": min(progress, b.target),
                        "target": b.target, "reward": b.reward, "done": done})  # fmt: skip
    return out


def set_energy(level: str) -> dict:
    if level not in ENERGY_LEVELS:
        raise ValueError(f"energy must be one of {ENERGY_LEVELS}")
    result = award("energy_checkin", note=level)
    if not result.get("xp_gained"):  # already checked in today: just update the note
        with session_scope() as s:
            event = s.scalar(
                select(XPEvent).where(XPEvent.kind == "energy_checkin", XPEvent.day == today().isoformat()).order_by(XPEvent.id.desc()).limit(1)
            )
            if event is not None:
                event.note = level
    bus.publish("xp", {"kind": "energy", "xp_gained": 0, "quests": [], "achievements": []})
    return result


def award(kind: str, job_id: int | None = None, xp: int | None = None, note: str | None = None) -> dict:
    """Record an action, update XP/streak, complete quests, unlock achievements. Returns what happened."""
    amount = XP_TABLE.get(kind, 0) if xp is None else xp
    d = today()
    day = d.isoformat()
    result: dict = {"xp_gained": 0, "level_up": None, "quests": [], "achievements": []}
    with session_scope() as s:
        state = _state(s)
        cap = DAILY_CAPS.get(kind)
        if cap is not None:
            done_today = s.scalar(
                select(func.count()).select_from(XPEvent).where(XPEvent.kind == kind, XPEvent.day == day)
            )
            if done_today >= cap:
                return result
        if job_id is not None and kind in ONCE_PER_JOB:
            if s.scalar(select(func.count()).select_from(XPEvent).where(XPEvent.kind == kind, XPEvent.job_id == job_id)):
                return result
        old_level = level_for_xp(state.xp)
        s.add(XPEvent(kind=kind, xp=amount, job_id=job_id, day=day, note=note))
        state.xp += amount
        result["xp_gained"] += amount
        _touch_streak(state, d)
        s.flush()

        # Quests completed by this action (only award once per day each)
        for quest in daily_quests(d):
            if quest.kind != kind:
                continue
            progress = s.scalar(
                select(func.count()).select_from(XPEvent).where(XPEvent.kind == kind, XPEvent.day == day)
            )
            already = s.scalar(
                select(func.count())
                .select_from(XPEvent)
                .where(XPEvent.kind == "quest_complete", XPEvent.day == day, XPEvent.note == quest.key)
            )
            if progress >= quest.target and not already:
                s.add(XPEvent(kind="quest_complete", xp=quest.reward, day=day, note=quest.key))
                state.xp += quest.reward
                result["xp_gained"] += quest.reward
                result["quests"].append(quest.title)

        # Weekly bounties progressed by this action (each pays once per week)
        week = _iso_week(d)
        week_start = (d - timedelta(days=d.weekday())).isoformat()
        for bounty in weekly_bounties(d):
            if bounty.kind != kind:
                continue
            progress = s.scalar(select(func.count()).select_from(XPEvent).where(XPEvent.kind == kind, XPEvent.day >= week_start))
            note = f"{week}:{bounty.key}"
            already = s.scalar(select(func.count()).select_from(XPEvent).where(XPEvent.kind == "bounty_complete", XPEvent.note == note))
            if progress >= bounty.target and not already:
                s.add(XPEvent(kind="bounty_complete", xp=bounty.reward, day=day, note=note))
                state.xp += bounty.reward
                result["xp_gained"] += bounty.reward
                result["quests"].append(f"Bounty: {bounty.title}")

        if kind == "job_applied":
            _check_weekly_goal(s, state, d, result)

        new_level = level_for_xp(state.xp)
        if new_level > old_level:
            result["level_up"] = {"level": new_level, "title": title_for_level(new_level)}
        result["achievements"] = _check_achievements(s, state, kind)
        result["total_xp"] = state.xp

    bus.publish("xp", {"kind": kind, **result})
    return result


def _touch_streak(state: GameState, d: date) -> None:
    last = date.fromisoformat(state.last_active_day) if state.last_active_day else None
    if last == d:
        return
    if last == d - timedelta(days=1):
        state.streak += 1
    elif last == d - timedelta(days=2) and state.last_rest_week != _iso_week(d):
        # One missed day per week is forgiven automatically: life happens.
        state.last_rest_week = _iso_week(d)
        state.streak += 1
    else:
        state.streak = 1
    state.best_streak = max(state.best_streak, state.streak)
    state.last_active_day = d.isoformat()


def _check_weekly_goal(s, state: GameState, d: date, result: dict) -> None:  # type: ignore[no-untyped-def]
    from ..models import Profile

    profile = s.get(Profile, 1)  # same session: opening another one to create the row would wait on this one's write lock
    goal = int(((profile.preferences if profile else None) or {}).get("weekly_goal", 3))
    week_start = (d - timedelta(days=d.weekday())).isoformat()
    applied = s.scalar(
        select(func.count()).select_from(XPEvent).where(XPEvent.kind == "job_applied", XPEvent.day >= week_start)
    )
    already = s.scalar(
        select(func.count())
        .select_from(XPEvent)
        .where(XPEvent.kind == "quest_complete", XPEvent.day >= week_start, XPEvent.note == "weekly_goal")
    )
    if applied >= goal and not already:
        s.add(XPEvent(kind="quest_complete", xp=150, day=d.isoformat(), note="weekly_goal"))
        state.xp += 150
        result["xp_gained"] += 150
        result["quests"].append("Weekly Goal")


def _count(s, kind: str) -> int:  # type: ignore[no-untyped-def]
    return s.scalar(select(func.count()).select_from(XPEvent).where(XPEvent.kind == kind)) or 0


def _check_achievements(s, state: GameState, kind: str) -> list[dict]:  # type: ignore[no-untyped-def]
    have = {a.key for a in s.scalars(select(Achievement))}
    conditions = {
        "awakening": lambda: _count(s, "profile_created") > 0,
        "cartographer": lambda: _count(s, "preferences_set") > 0,
        "first_loot": lambda: (s.scalar(select(func.count()).select_from(Job).where(Job.stage == "ready")) or 0) > 0,
        "legendary": lambda: (
            s.scalar(select(func.count()).select_from(Job).where(Job.stage == "ready", Job.match_score >= 90)) or 0
        )
        > 0,
        "collector": lambda: _count(s, "job_saved") >= 10,
        "wordsmith": lambda: _count(s, "letter_written") >= 1,
        "first_strike": lambda: _count(s, "job_applied") >= 1,
        "bounty_hunter": lambda: _count(s, "job_applied") >= 10,
        "parley": lambda: _count(s, "status_interviewing") >= 1,
        "treasure": lambda: _count(s, "status_offer") >= 1,
        "kindled": lambda: state.best_streak >= 3,
        "unbroken": lambda: state.best_streak >= 7,
        "self_care": lambda: _count(s, "rest_day") >= 1,
        "hunter": lambda: _count(s, "hunt_decision") >= 50,
        "boss_slayer": lambda: _count(s, "boss_defeated") >= 1,
        "fellowship": lambda: _count(s, "party_goal") >= 1,
        "ravenmaster": lambda: _count(s, "followup_sent") >= 3,
        "smith": lambda: _count(s, "resume_forged") >= 1,
        "treasure_hunter": lambda: _count(s, "guild_chest") >= 3,
        "self_aware": lambda: _count(s, "energy_checkin") >= 5,
        "pathfinder": lambda: _count(s, "path_chosen") >= 1,
        "trailblazer": lambda: _count(s, "path_step") >= 3,
        "face_to_face": lambda: _count(s, "boss_call") >= 1,
        "speak_up": lambda: _count(s, "boss_call_voice") >= 1,
        "fresh_ink": lambda: _count(s, "resume_built") >= 1,
        "good_dog": lambda: _count(s, "scout_taught") >= 1,
        "still_standing": lambda: _count(s, "rejection_logged") >= 1,
        "well_connected": lambda: _count(s, "reached_out") >= 3,
        "closure": lambda: _count(s, "rejection_logged") + _count(s, "loop_closed") >= 5,
        "weekly_goal": lambda: (
            s.scalar(
                select(func.count())
                .select_from(XPEvent)
                .where(XPEvent.kind == "quest_complete", XPEvent.note == "weekly_goal")
            )
            or 0
        )
        > 0,
    }
    unlocked = []
    for ach in ACHIEVEMENTS:
        if ach.key not in have and conditions[ach.key]():
            s.add(Achievement(key=ach.key))
            unlocked.append({"key": ach.key, "title": ach.title, "icon": ach.icon})
    return unlocked


def check_achievements() -> None:
    """Re-evaluate achievements after non-XP events (e.g. a job becoming ready)."""
    with session_scope() as s:
        unlocked = _check_achievements(s, _state(s), "")
    if unlocked:
        bus.publish("xp", {"kind": "achievement", "xp_gained": 0, "achievements": unlocked, "quests": []})


def summary() -> dict:
    d = today()
    day = d.isoformat()
    with session_scope() as s:
        state = _state(s)
        level = level_for_xp(state.xp)
        quests = []
        for q in daily_quests(d):
            progress = s.scalar(
                select(func.count()).select_from(XPEvent).where(XPEvent.kind == q.kind, XPEvent.day == day)
            )
            done = bool(
                s.scalar(
                    select(func.count())
                    .select_from(XPEvent)
                    .where(XPEvent.kind == "quest_complete", XPEvent.day == day, XPEvent.note == q.key)
                )
            )
            quests.append(
                {
                    "key": q.key,
                    "kind": q.kind,
                    "title": q.title,
                    "description": q.description,
                    "progress": min(progress, q.target),
                    "target": q.target,
                    "reward": q.reward,
                    "done": done,
                }
            )
        week_start = (d - timedelta(days=d.weekday())).isoformat()
        applied_week = s.scalar(
            select(func.count()).select_from(XPEvent).where(XPEvent.kind == "job_applied", XPEvent.day >= week_start)
        )
        unlocked = {a.key: a.unlocked_at for a in s.scalars(select(Achievement))}
        rested_today = bool(
            s.scalar(select(func.count()).select_from(XPEvent).where(XPEvent.kind == "rest_day", XPEvent.day == day))
        )
        recent = [
            {"kind": e.kind, "xp": e.xp, "at": e.at, "note": e.note}
            for e in s.scalars(select(XPEvent).order_by(XPEvent.id.desc()).limit(12))
        ]
        streak = state.streak
        if state.last_active_day and date.fromisoformat(state.last_active_day) < d - timedelta(days=2):
            streak = 0
        return {
            "xp": state.xp,
            "level": level,
            "title": title_for_level(level),
            "level_floor": xp_for_level(level),
            "level_ceiling": xp_for_level(level + 1),
            "streak": streak,
            "best_streak": state.best_streak,
            "rested_today": rested_today,
            "quests": quests,
            "applied_this_week": applied_week,
            "achievements": [
                {
                    "key": a.key,
                    "title": a.title,
                    "description": a.description,
                    "icon": a.icon,
                    "unlocked_at": unlocked.get(a.key),
                }
                for a in ACHIEVEMENTS
            ],
            "recent": recent,
            "energy": energy_today(d),
            "week": week_stats(d),
            "bounties": bounty_status(d),
            "chest_opened": _count_today(s, "daily_chest", day) > 0,
            "days": week_days(d),
            "recap": day_recap(d),
            "plans": day_plans(d),
        }


def week_stats(d: date | None = None) -> dict:
    """This ISO week's tallies (Monday to today), for the Hub's chronicle and the Realm."""
    d = d or today()
    start = (d - timedelta(days=d.weekday())).isoformat()
    with session_scope() as s:
        counts = dict(s.execute(select(XPEvent.kind, func.count()).where(XPEvent.day >= start).group_by(XPEvent.kind)).all())
        xp_by_day = dict(s.execute(select(XPEvent.day, func.sum(XPEvent.xp)).where(XPEvent.day >= start).group_by(XPEvent.day)).all())
    best = max(xp_by_day.items(), key=lambda kv: kv[1] or 0) if xp_by_day else None
    return {
        "xp": int(sum(v or 0 for v in xp_by_day.values())),
        "hunts": counts.get("hunt_decision", 0),
        "applications": counts.get("job_applied", 0),
        "interviews": counts.get("status_interviewing", 0),
        "quests": counts.get("quest_complete", 0),
        "best_day": date.fromisoformat(best[0]).strftime("%A") + f" (+{int(best[1])} XP)" if best and best[1] else None,
    }


# The end-of-day wrap: what someone did today, in plain words (effort, never outcomes).
RECAP_WORDS: list[tuple[str, str, str]] = [
    ("job_applied", "sent an application", "sent {n} applications"),
    ("rejection_logged", "faced a rejection", "faced {n} rejections"),
    ("interview_logged", "wrote down how an interview went", "wrote down how {n} interviews went"),
    ("followup_sent", "sent a follow-up", "sent {n} follow-ups"),
    ("resume_forged", "tailored a resume", "tailored {n} resumes"),
    ("letter_written", "drafted a cover letter", "drafted {n} cover letters"),
    ("boss_call", "did a practice interview call", "did {n} practice interview calls"),
    ("boss_hit", "practiced an interview answer", "practiced {n} interview answers"),
    ("resume_built", "worked on your resume with Mossworth", "worked on your resume with Mossworth"),
    ("loop_closed", "closed out an old application", "closed out {n} old applications"),
    ("hunt_decision", "sorted a new job", "sorted {n} new jobs"),
    ("job_viewed", "read a job posting", "read {n} job postings"),
    ("scout_taught", "taught Bramble what to skip", "taught Bramble what to skip"),
    ("path_step", "took a step on your path", "took {n} steps on your path"),
    ("reached_out", "reached out to someone you know", "reached out to {n} people you know"),
]


def day_recap(d: date | None = None) -> list[str]:
    day = (d or today()).isoformat()
    with session_scope() as s:
        counts = dict(s.execute(select(XPEvent.kind, func.count()).where(XPEvent.day == day).group_by(XPEvent.kind)).all())
    return [(one if counts[kind] == 1 else many.format(n=counts[kind])) for kind, one, many in RECAP_WORDS if counts.get(kind)]


def week_days(d: date | None = None) -> list[dict]:
    """Monday to Sunday: days you showed up, rest days, and quiet days. A quiet day is just a day, never a failure."""
    d = d or today()
    start = d - timedelta(days=d.weekday())
    with session_scope() as s:
        rows = s.execute(select(XPEvent.day, XPEvent.kind).where(XPEvent.day >= start.isoformat(), XPEvent.day <= d.isoformat())).all()
    active = {day for day, kind in rows if kind != "rest_day"}
    rest = {day for day, kind in rows if kind == "rest_day"}
    out = []
    for i in range(7):
        day = start + timedelta(days=i)
        iso = day.isoformat()
        state = "future" if day > d else "rest" if iso in rest else "active" if iso in active else "quiet"
        out.append({"date": iso, "label": day.strftime("%a")[:1] if i not in (1, 3) else day.strftime("%a")[:2], "state": state, "today": day == d})
    return out


def day_plans(d: date | None = None) -> dict:
    """'Tomorrow I'll start with...': the plan made last night, and the one made tonight."""
    from .. import settings

    d = d or today()
    plan = settings.get("day_plan") or {}
    when = plan.get("for")
    return {
        "today": plan.get("text") if when == d.isoformat() else None,
        "tomorrow": plan.get("text") if when == (d + timedelta(days=1)).isoformat() else None,
    }


def plan_tomorrow(text: str) -> dict:
    from .. import settings

    text = text.strip()[:200]
    settings.update({"day_plan": {"for": (today() + timedelta(days=1)).isoformat(), "text": text} if text else {}})
    return day_plans()


def _count_today(s, kind: str, day: str) -> int:  # type: ignore[no-untyped-def]
    return s.scalar(select(func.count()).select_from(XPEvent).where(XPEvent.kind == kind, XPEvent.day == day)) or 0


CHEST_TABLE = [("Common", 10, 55), ("Uncommon", 18, 25), ("Rare", 30, 13), ("Epic", 55, 6), ("Legendary", 100, 1)]  # rarity, xp, weight
TIPS = [
    "Apply within the first few days a job is posted: early applicants get read first.",
    "Mirror two or three exact phrases from the posting in your resume or letter. Screeners look for them.",
    "A referral beats a cold application by a mile. Who do you know at a company you like?",
    "Following up a week after applying is normal and polite. One short, friendly email.",
    "Quality beats quantity: three tailored applications usually beat twenty generic ones.",
    "Rejections are about fit and timing, rarely about your worth. Every no is one step closer to a yes.",
    "Prepare three short stories (a win, a fix, a hard situation). They answer most interview questions.",
    "Ask in interviews: 'What does success look like in the first 90 days?' It shows you're thinking ahead.",
    "Rest is part of the plan. A clear head writes better applications than a tired one.",
    "Your LinkedIn headline is prime real estate: say what you do and what you want next.",
    "If pay isn't listed, it's fine to ask the recruiter for the range before the first interview.",
    "Keep a 'brag file' of wins as you remember them. It makes resumes and interviews much easier.",
    "Small companies often hire faster and value broad skills. Don't skip them.",
    "Practice answers out loud. Hearing yourself say it once makes the real thing much calmer.",
]


def open_daily_chest() -> dict:
    """Once a day: a little XP of random rarity and a tip. Re-opening returns today's result."""
    import random

    d = today()
    tip = TIPS[d.toordinal() % len(TIPS)]
    with session_scope() as s:
        existing = s.scalar(select(XPEvent).where(XPEvent.kind == "daily_chest", XPEvent.day == d.isoformat()).limit(1))
        if existing is not None:
            return {"already": True, "rarity": existing.note or "Common", "xp": existing.xp, "tip": tip}
    roll = random.choices(CHEST_TABLE, weights=[w for _, _, w in CHEST_TABLE])[0]
    result = award("daily_chest", xp=roll[1], note=roll[0])
    return {"already": False, "rarity": roll[0], "xp": roll[1], "tip": tip, "reward": result}
