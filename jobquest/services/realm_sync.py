"""Share game progress with the Realm (the online social side), if the user connected one.

What gets shared: level, title, XP, streaks, achievement count, this week's tallies (XP, applications,
Hunt decisions, interviews, quests) and milestone posts. Job titles and companies are shared only when
the user turns on "share details". Resumes, notes, letters and AI output never leave this machine.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone

import httpx
from sqlalchemy import func, select

from .. import config, netguard, settings
from ..db import session_scope
from ..events import bus, notifier
from ..models import Achievement, Job, Profile, XPEvent
from ..tenancy import PerTenant
from . import game

log = logging.getLogger(__name__)

SYNC_EVERY = 120  # seconds between checks; only sends when something changed
NEWS_EVERY = 600  # ...but checks in at least this often for cheers and friend requests
STREAK_MILESTONES = (3, 7, 14, 21, 30, 50, 75, 100, 150, 200, 365)

_CLASS_ICONS = [
    (r"paladin|guardian|defender|sentinel|warden", "🛡️"), (r"mage|wizard|sorcer|warlock|arcan", "🧙"),
    (r"ranger|hunter|tracker|scout", "🏹"), (r"rogue|thief|assassin|shadow", "🗡️"), (r"bard|herald|storyteller", "🎻"),
    (r"cleric|healer|priest|medic", "✨"), (r"druid|shaman|nature", "🌿"), (r"engineer|artificer|tinker|smith|builder|architect", "⚙️"),
    (r"alchemist|chemist|data|sage|scholar|oracle|seer", "🔮"), (r"knight|warrior|fighter|champion|barbarian", "⚔️"),
    (r"monk|mystic", "🧘"), (r"merchant|trader|quartermaster", "💰"), (r"navigator|cartographer|pilot|captain", "🧭"),
]  # fmt: skip  (mirrors web/src/components/Hud.tsx)


def class_icon(character_class: str) -> str:
    return next((icon for pattern, icon in _CLASS_ICONS if re.search(pattern, character_class or "", re.I)), "🧝")


def _iso_week(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def build_payload(synced: dict, share_details: bool) -> tuple[dict, dict]:
    """(payload for /me/sync, bookkeeping to store once it's accepted)."""
    summary = game.summary()
    today = game.today()
    week_start = (today - timedelta(days=today.weekday())).isoformat()
    with session_scope() as s:
        profile = s.get(Profile, 1)
        sheet = ((profile.analysis or {}).get("sheet") or {}) if profile else {}
        counts = dict(
            s.execute(select(XPEvent.kind, func.count()).where(XPEvent.day >= week_start).group_by(XPEvent.kind)).all()
        )
        week_xp = s.scalar(select(func.coalesce(func.sum(XPEvent.xp), 0)).where(XPEvent.day >= week_start)) or 0
        max_id = s.scalar(select(func.max(XPEvent.id))) or 0
        unlocked = {a.key: a.unlocked_at for a in s.scalars(select(Achievement))}
        first = not synced
        last_id = int(synced.get("last_event_id", max_id if first else 0))
        new_events = s.scalars(
            select(XPEvent).where(XPEvent.id > last_id, XPEvent.kind.in_(("job_applied", "status_interviewing", "status_offer")))
            .order_by(XPEvent.id)
        ).all()  # fmt: skip
        jobs = {j.id: j for j in s.scalars(select(Job).where(Job.id.in_([e.job_id for e in new_events if e.job_id])))} if new_events else {}

        events = []
        for e in new_events[-20:]:
            job = jobs.get(e.job_id or -1)
            detail = f" ({job.title} at {job.company})" if share_details and job else ""
            text, icon, kind = {
                "job_applied": (f"applied to a job{detail}", "⚔️", "applied"),
                "status_interviewing": (f"landed an interview{detail}!", "🗣️", "interview"),
                "status_offer": (f"received a job offer{detail}!", "👑", "offer"),
            }[e.kind]
            events.append({"id": f"xp-{e.id}", "kind": kind, "text": text[:200], "icon": icon})

    shared_achievements = set(synced.get("achievements", list(unlocked) if first else []))
    for ach in game.ACHIEVEMENTS:
        if ach.key in unlocked and ach.key not in shared_achievements:
            events.append({"id": f"ach-{ach.key}", "kind": "achievement", "text": f"unlocked {ach.title}", "icon": ach.icon})
    shared_level = int(synced.get("level", summary["level"] if first else 1))
    if summary["level"] > shared_level:
        events.append({"id": f"level-{summary['level']}", "kind": "level_up", "icon": "⬆️",
                       "text": f"reached level {summary['level']}: {summary['title']}"})  # fmt: skip
    streak = summary["streak"]
    if streak in STREAK_MILESTONES and int(synced.get("streak_posted", 0)) != streak:
        events.append({"id": f"streak-{streak}-{today.isoformat()}", "kind": "streak", "icon": "🔥", "text": f"is on a {streak}-day streak"})

    character_class = sheet.get("character_class") or "Adventurer"
    payload = {
        "level": summary["level"],
        "title": summary["title"],
        "xp": summary["xp"],
        "streak": streak,
        "best_streak": summary["best_streak"],
        "achievements": len(unlocked),
        "character_class": character_class[:60],
        "avatar": settings.get("avatar") or class_icon(character_class),
        "badges": [{"icon": a.icon, "title": a.title} for a in game.ACHIEVEMENTS if a.key in unlocked],
        "week": {
            "week": _iso_week(today),
            "xp": int(week_xp),
            "applications": counts.get("job_applied", 0),
            "hunts": counts.get("hunt_decision", 0),
            "interviews": counts.get("status_interviewing", 0),
            "quests": counts.get("quest_complete", 0),
        },
        "events": events[:50],
    }
    bookkeeping = {
        "last_event_id": max_id,
        "achievements": sorted(unlocked),
        "level": summary["level"],
        "streak_posted": streak if streak in STREAK_MILESTONES else int(synced.get("streak_posted", 0)),
    }
    return payload, bookkeeping


class RealmSync:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._last_digest = ""
        self._last_sent = 0.0
        self.last_result: dict = {}

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def _loop(self) -> None:
        await asyncio.sleep(10)
        while True:
            try:
                await self.sync(force=False)
            except Exception:
                log.exception("Realm sync failed")
            await asyncio.sleep(SYNC_EVERY)

    @staticmethod
    def _announce(news: dict) -> None:
        """Cheers and friend requests from the realm become a toast and a desktop notification."""
        cheers, count = news.get("cheers") or [], int(news.get("cheer_count") or 0)
        if cheers:
            first = cheers[0]
            title = f"🎉 {first['by']} cheered you!" if count == 1 else f"🎉 {count} cheers from your friends!"
            message = f"For: {first['text']}" if count == 1 else ", ".join(sorted({c["by"] for c in cheers})) + " cheered your milestones."
            bus.publish("notify", {"title": title, "message": message})
            if settings.get("notifications"):
                notifier.notify(title, message)
        requests = int(news.get("friend_requests") or 0)
        if requests:
            title = "🤝 New friend request" if requests == 1 else f"🤝 {requests} new friend requests"
            bus.publish("notify", {"title": title, "message": "Open the Tavern to say hello."})
            if settings.get("notifications"):
                notifier.notify(title, "Open the Tavern in JobQuest to say hello.")

    @staticmethod
    def _claim_rewards(rewards: dict, previous: dict) -> dict:
        """Social progress pays out in the local game: a party goal once a week, each guild chest once a week."""
        week = rewards.get("week")
        if not week:
            return {}
        kept: dict = {}
        party = rewards.get("party") or {}
        if party.get("goal_reached") and previous.get("party_rewarded") != week:
            game.award("party_goal", note=f"{week} {party.get('name', '')}"[:255])
            kept["party_rewarded"] = week
        chests = int((rewards.get("guild") or {}).get("chests", 0))
        opened = int(previous.get("guild_chests", 0)) if previous.get("guild_chests_week") == week else 0
        for _ in range(max(0, chests - opened)):
            game.award("guild_chest", note=week)
        kept["guild_chests"], kept["guild_chests_week"] = max(chests, opened), week
        return kept

    async def sync(self, force: bool = True) -> dict:
        cfg = settings.get_all()
        token = settings.get_secret("realm_token")
        if not cfg["realm_url"] or not token:
            return {"ok": False, "reason": "not_connected"}
        payload, bookkeeping = build_payload(cfg["realm_synced"] or {}, bool(cfg["realm_share_details"]))
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()
        # Even with nothing new to share, check in every few minutes for cheers and friend requests.
        due = time.monotonic() - self._last_sent > NEWS_EVERY
        if not force and digest == self._last_digest and not due:
            return {"ok": True, "skipped": True}
        since = (cfg["realm_synced"] or {}).get("news_since")
        if since:
            payload["since"] = since
        sent_at = datetime.now(timezone.utc).isoformat()
        try:
            async with httpx.AsyncClient(timeout=15, headers={"User-Agent": config.USER_AGENT}, **netguard.client_options()) as client:
                resp = await client.post(f"{cfg['realm_url'].rstrip('/')}/realm/v1/me/sync", json=payload,
                                         headers={"Authorization": f"Bearer {token}"})  # fmt: skip
        except httpx.HTTPError as exc:
            self.last_result = {"ok": False, "reason": "unreachable", "detail": str(exc)[:200]}
            return self.last_result
        if resp.status_code == 401:
            settings.set_secret("realm_token", None)
            settings.update({"realm_user": ""})
            bus.publish("realm", {"connected": False})
            self.last_result = {"ok": False, "reason": "signed_out"}
            return self.last_result
        if resp.status_code != 200:
            self.last_result = {"ok": False, "reason": "error", "detail": resp.text[:200]}
            return self.last_result
        self._last_digest = digest
        self._last_sent = time.monotonic()
        data = resp.json()
        previous = cfg["realm_synced"] or {}
        rewards = self._claim_rewards(data.get("rewards") or {}, previous)
        settings.update({"realm_synced": {**previous, **bookkeeping, **rewards, "news_since": sent_at}})
        self._announce(data.get("news") or {})
        self.last_result = {"ok": True, "added": data.get("added", 0)}
        if self.last_result["added"]:
            bus.publish("realm", {"synced": True})
        return self.last_result


realm_sync: RealmSync = PerTenant(RealmSync)  # type: ignore[assignment]  # each person's own realm account
