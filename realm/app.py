"""The Realm HTTP API (all routes under /realm/v1)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import VERSION, config
from .models import (Activity, Block, Cheer, Friendship, Guild, GuildMember, Message, Party, PartyMember, Report, Session_, User, WeekStat,
                     db, init, utcnow)  # fmt: skip
from .security import DUMMY_HASH, hash_password, invite_code, limiter, new_token, token_hash, verify_password

USERNAME_RE = re.compile(r"^[a-z0-9_]{3,20}$")
GOAL_KINDS = ("applications", "hunts", "xp", "quests")
EMOJI_MAX = 16


def current_week(now: datetime | None = None) -> str:
    y, w, _ = (now or utcnow()).isocalendar()
    return f"{y}-W{w:02d}"


def _clean(text: str, limit: int) -> str:
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text).strip()
    return text[:limit]


# ---------- auth ----------


def _client_ip(request: Request) -> str:
    if config.TRUST_PROXY:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "?"


def current_user(authorization: Annotated[str | None, Header()] = None) -> int:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sign in to the realm first.")
    token = authorization[7:].strip()
    with db() as s:
        sess = s.get(Session_, token_hash(token))
        if sess is None or _aware(sess.expires_at) < utcnow():
            raise HTTPException(401, "Your realm session expired. Sign in again.")
        user = s.get(User, sess.user_id)
        if user is None or user.banned:
            raise HTTPException(401, "This account can't sign in to this realm.")
        if utcnow() - _aware(user.last_seen) > timedelta(minutes=2):
            user.last_seen = utcnow()
        return user.id


Me = Annotated[int, Depends(current_user)]


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class Register(BaseModel):
    username: str
    password: str = Field(min_length=8, max_length=200)
    display_name: str = Field(min_length=1, max_length=40)

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        v = v.strip().lower()
        if not USERNAME_RE.match(v):
            raise ValueError("3-20 characters: letters, numbers and underscores")
        return v


class Login(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=200)


def _issue(s: Session, user: User) -> str:
    token, hashed = new_token()
    s.add(Session_(token_hash=hashed, user_id=user.id, expires_at=utcnow() + timedelta(days=config.SESSION_DAYS)))
    return token


# ---------- serializers ----------


def public_user(u: User, week: WeekStat | None = None) -> dict[str, Any]:
    online = utcnow() - _aware(u.last_seen) < timedelta(minutes=10)
    return {
        "id": u.id, "username": u.username, "display_name": u.display_name, "avatar": u.avatar,
        "character_class": u.character_class, "level": u.level, "title": u.title, "xp": u.xp, "streak": u.streak,
        "best_streak": u.best_streak, "achievements": u.achievements, "bio": u.bio, "online": online, "badges": u.badges or [],
        "week": _week_dict(week),
    }  # fmt: skip


def _week_dict(w: WeekStat | None) -> dict[str, int]:
    if w is None:
        return {"xp": 0, "applications": 0, "hunts": 0, "interviews": 0, "quests": 0}
    return {"xp": w.xp, "applications": w.applications, "hunts": w.hunts, "interviews": w.interviews, "quests": w.quests}


def _weeks(s: Session, user_ids: list[int]) -> dict[int, WeekStat]:
    if not user_ids:
        return {}
    rows = s.scalars(select(WeekStat).where(WeekStat.user_id.in_(user_ids), WeekStat.week == current_week()))
    return {w.user_id: w for w in rows}


def _friend_ids(s: Session, me: int) -> list[int]:
    rows = s.execute(
        select(Friendship.requester_id, Friendship.addressee_id).where(
            Friendship.status == "accepted", or_(Friendship.requester_id == me, Friendship.addressee_id == me)
        )
    ).all()
    return [b if a == me else a for a, b in rows]


def _blocked(s: Session, me: int) -> set[int]:
    """Everyone hidden from me: people I blocked and people who blocked me."""
    rows = s.execute(select(Block.blocker_id, Block.blocked_id).where(or_(Block.blocker_id == me, Block.blocked_id == me))).all()
    return {b if a == me else a for a, b in rows}


def _party_of(s: Session, me: int) -> Party | None:
    member = s.get(PartyMember, me)
    return s.get(Party, member.party_id) if member else None


def _guild_of(s: Session, me: int) -> tuple[Guild | None, GuildMember | None]:
    member = s.get(GuildMember, me)
    return (s.get(Guild, member.guild_id), member) if member else (None, None)


def _post(s: Session, user_id: int, kind: str, icon: str, text: str, client_id: str | None = None, data: dict | None = None) -> None:
    s.add(Activity(user_id=user_id, kind=kind, icon=icon, text=_clean(text, 200), client_id=client_id, data=data))


# ---------- app ----------

router = APIRouter(prefix="/realm/v1")


@router.get("/health")
def health() -> dict:
    return {"ok": True, "app": "JobQuest Realm", "version": VERSION}


@router.post("/auth/register")
def register(body: Register, request: Request) -> dict:
    if not limiter.allow(f"register:{_client_ip(request)}", 5, 3600):
        raise HTTPException(429, "Too many new accounts from here. Try again later.")
    with db() as s:
        if s.scalar(select(User.id).where(User.username == body.username)):
            raise HTTPException(409, "That name is taken. Try another.")
        user = User(username=body.username, display_name=_clean(body.display_name, 40) or body.username, password_hash=hash_password(body.password))
        s.add(user)
        try:
            s.flush()
        except IntegrityError as exc:
            raise HTTPException(409, "That name is taken. Try another.") from exc
        _post(s, user.id, "joined", "🌟", "joined the realm")
        token = _issue(s, user)
        return {"token": token, "user": public_user(user)}


@router.post("/auth/login")
def login(body: Login, request: Request) -> dict:
    name = body.username.strip().lower()
    if not limiter.allow(f"login:{_client_ip(request)}", 20, 300) or not limiter.allow(f"login-user:{name}", 10, 300):
        raise HTTPException(429, "Too many sign-in attempts. Wait a few minutes.")
    with db() as s:
        user = s.scalar(select(User).where(User.username == name))
        ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
        if user is None or not ok:
            raise HTTPException(401, "Wrong username or password.")
        if user.banned:
            raise HTTPException(403, "This account has been suspended by the realm's keepers.")
        token = _issue(s, user)
        return {"token": token, "user": public_user(user)}


@router.post("/auth/logout")
def logout(me: Me, authorization: Annotated[str | None, Header()] = None) -> dict:
    with db() as s:
        s.execute(delete(Session_).where(Session_.token_hash == token_hash((authorization or "")[7:].strip())))
    return {"ok": True}


@router.get("/me")
def get_me(me: Me) -> dict:
    with db() as s:
        user = s.get(User, me)
        assert user is not None
        party = _party_of(s, me)
        guild, membership = _guild_of(s, me)
        incoming = s.scalar(select(func.count()).select_from(Friendship).where(Friendship.addressee_id == me, Friendship.status == "pending"))
        return {
            **public_user(user, _weeks(s, [me]).get(me)),
            "discoverable": user.discoverable,
            "share_activity": user.share_activity,
            "party": {"id": party.id, "name": party.name} if party else None,
            "guild": {"id": guild.id, "name": guild.name, "tag": guild.tag, "emblem": guild.emblem, "role": membership.role} if guild and membership else None,
            "friend_requests": incoming,
        }


class ProfileUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=40)
    bio: str | None = Field(default=None, max_length=200)
    avatar: str | None = Field(default=None, max_length=EMOJI_MAX)
    discoverable: bool | None = None
    share_activity: bool | None = None


@router.patch("/me")
def update_me(body: ProfileUpdate, me: Me) -> dict:
    with db() as s:
        user = s.get(User, me)
        assert user is not None
        for field, value in body.model_dump(exclude_none=True).items():
            setattr(user, field, _clean(value, 200) if isinstance(value, str) else value)
    return get_me(me)


class SyncEvent(BaseModel):
    id: str = Field(max_length=64)
    kind: Literal["level_up", "achievement", "applied", "interview", "offer", "streak", "hunt", "quest"]
    text: str = Field(max_length=200)
    icon: str = Field(default="✨", max_length=EMOJI_MAX)


class SyncWeek(BaseModel):
    week: str = Field(pattern=r"^\d{4}-W\d{2}$")
    xp: int = Field(ge=0, le=1_000_000)
    applications: int = Field(ge=0, le=10_000)
    hunts: int = Field(ge=0, le=100_000)
    interviews: int = Field(ge=0, le=10_000)
    quests: int = Field(ge=0, le=10_000)


class Badge(BaseModel):
    icon: str = Field(max_length=EMOJI_MAX)
    title: str = Field(max_length=40)
    key: str | None = Field(default=None, max_length=40)  # the achievement, for clients that draw their own emblems


class Sync(BaseModel):
    level: int = Field(ge=1, le=999)
    title: str = Field(max_length=40)
    xp: int = Field(ge=0, le=100_000_000)
    streak: int = Field(ge=0, le=100_000)
    best_streak: int = Field(ge=0, le=100_000)
    achievements: int = Field(ge=0, le=1000)
    character_class: str = Field(default="Adventurer", max_length=60)
    avatar: str | None = Field(default=None, max_length=EMOJI_MAX)
    week: SyncWeek
    events: list[SyncEvent] = Field(default_factory=list, max_length=50)
    since: datetime | None = None  # last sync: report cheers and requests that arrived after it
    badges: list[Badge] | None = Field(default=None, max_length=60)


@router.post("/me/sync")
def sync(body: Sync, me: Me) -> dict:
    """The desktop app reports its game stats and new milestones. Nothing about jobs is required."""
    if not limiter.allow(f"sync:{me}", 30, 300):
        raise HTTPException(429, "Syncing too often.")
    added = 0
    with db() as s:
        user = s.get(User, me)
        assert user is not None
        user.level, user.title, user.xp = body.level, _clean(body.title, 40), body.xp
        user.streak, user.best_streak, user.achievements = body.streak, body.best_streak, body.achievements
        user.character_class = _clean(body.character_class, 60) or user.character_class
        if body.avatar:
            user.avatar = body.avatar
        if body.badges is not None:
            user.badges = [b.model_dump() for b in body.badges]
        stat = s.scalar(select(WeekStat).where(WeekStat.user_id == me, WeekStat.week == body.week.week))
        if stat is None:
            stat = WeekStat(user_id=me, week=body.week.week)
            s.add(stat)
        for field in ("xp", "applications", "hunts", "interviews", "quests"):
            setattr(stat, field, getattr(body.week, field))
        known = set(s.scalars(select(Activity.client_id).where(Activity.user_id == me, Activity.client_id.in_([e.id for e in body.events]))))
        for e in body.events:
            if e.id not in known:
                _post(s, me, e.kind, e.icon, e.text, client_id=e.id)
                added += 1
    with db() as s:
        rewards: dict[str, Any] = {"week": current_week(), "party": None, "guild": None}
        party = _party_of(s, me)
        if party:
            member_ids = list(s.scalars(select(PartyMember.user_id).where(PartyMember.party_id == party.id)))
            weeks = _weeks(s, member_ids)
            progress = sum(_week_dict(weeks.get(uid))[party.goal_kind] for uid in member_ids)
            rewards["party"] = {"name": party.name, "goal_reached": progress >= party.goal_target and len(member_ids) >= 2}
        guild, _ = _guild_of(s, me)
        if guild:
            summary = _guild_summary(s, guild)
            reached = sum(1 for t in guild_tiers(summary["members"]) if summary["week_xp"] >= t["xp"])
            rewards["guild"] = {"name": guild.name, "chests": reached}
        news: dict[str, Any] = {"cheers": [], "cheer_count": 0, "friend_requests": 0}
        if body.since is not None:
            since = _aware(body.since)
            rows = s.execute(
                select(User.display_name, Activity.text).select_from(Cheer)
                .join(Activity, Activity.id == Cheer.activity_id).join(User, User.id == Cheer.user_id)
                .where(Activity.user_id == me, Cheer.user_id != me, Cheer.created_at > since).order_by(Cheer.id.desc()).limit(50)
            ).all()  # fmt: skip
            news["cheer_count"] = len(rows)
            news["cheers"] = [{"by": who, "text": text} for who, text in rows[:5]]
            news["friend_requests"] = s.scalar(select(func.count()).select_from(Friendship).where(
                Friendship.addressee_id == me, Friendship.status == "pending", Friendship.created_at > since)) or 0  # fmt: skip
    return {"ok": True, "added": added, "week": current_week(), "rewards": rewards, "news": news}


# ---------- people & friends ----------


@router.get("/users/search")
def search_users(q: str, me: Me) -> list[dict]:
    q = q.strip().lower()
    if len(q) < 2:
        return []
    like = f"%{q.replace('%', '').replace('_', r'\_')}%"
    with db() as s:
        users = s.scalars(
            select(User).where(User.discoverable.is_(True), User.id != me,
                               or_(User.username.like(like, escape="\\"), func.lower(User.display_name).like(like, escape="\\")))
            .order_by(User.level.desc()).limit(20)
        ).all()  # fmt: skip
        status = _relations(s, me)
        hidden = _blocked(s, me)
        return [{**public_user(u), "relation": status.get(u.id, "none")} for u in users if u.id not in hidden]


def _relations(s: Session, me: int) -> dict[int, str]:
    out: dict[int, str] = {}
    for f in s.scalars(select(Friendship).where(or_(Friendship.requester_id == me, Friendship.addressee_id == me))):
        other = f.addressee_id if f.requester_id == me else f.requester_id
        out[other] = "friend" if f.status == "accepted" else ("outgoing" if f.requester_id == me else "incoming")
    return out


@router.get("/users/{username}")
def user_profile(username: str, me: Me) -> dict:
    with db() as s:
        user = s.scalar(select(User).where(User.username == username.lower()))
        if user is None:
            raise HTTPException(404, "No adventurer by that name.")
        relation = _relations(s, me).get(user.id, "self" if user.id == me else "none")
        if user.id in _blocked(s, me) or (not user.discoverable and relation not in ("friend", "self")):
            raise HTTPException(404, "No adventurer by that name.")
        guild, _ = _guild_of(s, user.id)
        recent = []
        if user.share_activity or relation == "self":
            recent = [_activity(a, user, {}, set()) for a in s.scalars(select(Activity).where(Activity.user_id == user.id).order_by(Activity.id.desc()).limit(10))]
        return {**public_user(user, _weeks(s, [user.id]).get(user.id)), "relation": relation,
                "guild": {"name": guild.name, "tag": guild.tag, "emblem": guild.emblem} if guild else None, "recent": recent}  # fmt: skip


class FriendRequest(BaseModel):
    username: str = Field(max_length=40)


@router.get("/friends")
def friends(me: Me) -> dict:
    with db() as s:
        rows = s.scalars(select(Friendship).where(or_(Friendship.requester_id == me, Friendship.addressee_id == me))).all()
        ids = [f.addressee_id if f.requester_id == me else f.requester_id for f in rows]
        users = {u.id: u for u in s.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
        weeks = _weeks(s, ids)
        out: dict[str, list] = {"friends": [], "incoming": [], "outgoing": []}
        for f in rows:
            other = f.addressee_id if f.requester_id == me else f.requester_id
            if other not in users:
                continue
            entry = {**public_user(users[other], weeks.get(other)), "friendship_id": f.id}
            key = "friends" if f.status == "accepted" else ("outgoing" if f.requester_id == me else "incoming")
            out[key].append(entry)
        out["friends"].sort(key=lambda u: (not u["online"], -u["week"]["xp"]))
        return out


@router.post("/friends/request")
def request_friend(body: FriendRequest, me: Me) -> dict:
    if not limiter.allow(f"friend:{me}", 30, 3600):
        raise HTTPException(429, "That's a lot of friend requests. Take a breather.")
    with db() as s:
        other = s.scalar(select(User).where(User.username == body.username.strip().lower()))
        if other is None or other.id == me or other.id in _blocked(s, me):
            raise HTTPException(404, "No adventurer by that name.")
        existing = s.scalar(select(Friendship).where(or_(
            and_(Friendship.requester_id == me, Friendship.addressee_id == other.id),
            and_(Friendship.requester_id == other.id, Friendship.addressee_id == me))))  # fmt: skip
        if existing:
            if existing.status == "pending" and existing.addressee_id == me:  # they already asked: accept
                existing.status = "accepted"
                return {"ok": True, "status": "accepted"}
            return {"ok": True, "status": existing.status}
        s.add(Friendship(requester_id=me, addressee_id=other.id))
    return {"ok": True, "status": "pending"}


@router.post("/friends/{friendship_id}/accept")
def accept_friend(friendship_id: int, me: Me) -> dict:
    with db() as s:
        f = s.get(Friendship, friendship_id)
        if f is None or f.addressee_id != me:
            raise HTTPException(404, "Request not found.")
        f.status = "accepted"
        other = s.get(User, f.requester_id)
        if other:
            _post(s, me, "friend", "🤝", f"teamed up with {other.display_name}")
    return {"ok": True}


@router.delete("/friends/{friendship_id}")
def remove_friend(friendship_id: int, me: Me) -> dict:
    with db() as s:
        f = s.get(Friendship, friendship_id)
        if f is None or me not in (f.requester_id, f.addressee_id):
            raise HTTPException(404, "Not found.")
        s.delete(f)
    return {"ok": True}


class BlockIn(BaseModel):
    username: str = Field(max_length=40)


@router.get("/blocks")
def list_blocks(me: Me) -> list[dict]:
    with db() as s:
        rows = s.execute(select(User).join(Block, Block.blocked_id == User.id).where(Block.blocker_id == me)).scalars().all()
        return [{"username": u.username, "display_name": u.display_name, "avatar": u.avatar} for u in rows]


@router.post("/blocks")
def block(body: BlockIn, me: Me) -> dict:
    with db() as s:
        other = s.scalar(select(User).where(User.username == body.username.strip().lower()))
        if other is None or other.id == me:
            raise HTTPException(404, "No adventurer by that name.")
        if not s.scalar(select(Block.id).where(Block.blocker_id == me, Block.blocked_id == other.id)):
            s.add(Block(blocker_id=me, blocked_id=other.id))
        s.execute(delete(Friendship).where(or_(
            and_(Friendship.requester_id == me, Friendship.addressee_id == other.id),
            and_(Friendship.requester_id == other.id, Friendship.addressee_id == me))))  # fmt: skip
    return {"ok": True}


@router.delete("/blocks/{username}")
def unblock(username: str, me: Me) -> dict:
    with db() as s:
        other = s.scalar(select(User).where(User.username == username.lower()))
        if other:
            s.execute(delete(Block).where(Block.blocker_id == me, Block.blocked_id == other.id))
    return {"ok": True}


class ReportIn(BaseModel):
    username: str = Field(max_length=40)
    reason: Literal["spam", "harassment", "scam", "other"]
    details: str = Field(default="", max_length=500)
    activity_id: int | None = None
    message_id: int | None = None


@router.post("/reports")
def report(body: ReportIn, me: Me) -> dict:
    if not limiter.allow(f"report:{me}", 20, 3600):
        raise HTTPException(429, "Too many reports. The realm's keepers will catch up.")
    with db() as s:
        target = s.scalar(select(User).where(User.username == body.username.strip().lower()))
        if target is None or target.id == me:
            raise HTTPException(404, "No adventurer by that name.")
        context = ""
        if body.activity_id:
            a = s.get(Activity, body.activity_id)
            context = a.text if a and a.user_id == target.id else ""
        elif body.message_id:
            m = s.get(Message, body.message_id)
            context = m.text if m and m.user_id == target.id else ""
        s.add(Report(reporter_id=me, target_id=target.id, reason=body.reason, details=_clean(body.details, 500), context=context[:600]))
    return {"ok": True}


# ---------- feed & cheers ----------


def _activity(a: Activity, u: User, cheers: dict[int, int], mine: set[int]) -> dict:
    return {"id": a.id, "kind": a.kind, "icon": a.icon, "text": a.text, "created_at": a.created_at,
            "user": {"username": u.username, "display_name": u.display_name, "avatar": u.avatar, "level": u.level},
            "cheers": cheers.get(a.id, 0), "cheered": a.id in mine}  # fmt: skip


@router.get("/feed")
def feed(me: Me, before: int | None = None) -> list[dict]:
    with db() as s:
        circle = set(_friend_ids(s, me)) | {me}
        guild, _ = _guild_of(s, me)
        if guild:
            circle |= set(s.scalars(select(GuildMember.user_id).where(GuildMember.guild_id == guild.id)))
        party = _party_of(s, me)
        if party:
            circle |= set(s.scalars(select(PartyMember.user_id).where(PartyMember.party_id == party.id)))
        circle -= _blocked(s, me)
        stmt = (
            select(Activity, User).join(User, User.id == Activity.user_id)
            .where(Activity.user_id.in_(circle), or_(User.share_activity.is_(True), User.id == me))
            .order_by(Activity.id.desc()).limit(40)
        )  # fmt: skip
        if before:
            stmt = stmt.where(Activity.id < before)
        rows = s.execute(stmt).all()
        ids = [a.id for a, _ in rows]
        cheers = dict(s.execute(select(Cheer.activity_id, func.count()).where(Cheer.activity_id.in_(ids)).group_by(Cheer.activity_id)).all()) if ids else {}
        mine = set(s.scalars(select(Cheer.activity_id).where(Cheer.activity_id.in_(ids), Cheer.user_id == me))) if ids else set()
        return [_activity(a, u, cheers, mine) for a, u in rows]


@router.post("/activities/{activity_id}/cheer")
def cheer(activity_id: int, me: Me) -> dict:
    with db() as s:
        a = s.get(Activity, activity_id)
        if a is None:
            raise HTTPException(404, "Not found.")
        existing = s.scalar(select(Cheer).where(Cheer.activity_id == activity_id, Cheer.user_id == me))
        if existing:
            s.delete(existing)
            cheered = False
        else:
            s.add(Cheer(activity_id=activity_id, user_id=me))
            cheered = True
        s.flush()
        count = s.scalar(select(func.count()).select_from(Cheer).where(Cheer.activity_id == activity_id))
    return {"cheered": cheered, "cheers": count}


# ---------- parties ----------


class PartyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class PartyJoin(BaseModel):
    code: str = Field(min_length=4, max_length=8)


class PartyGoal(BaseModel):
    goal_kind: Literal["applications", "hunts", "xp", "quests"]
    goal_target: int = Field(ge=1, le=100_000)


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


def _messages(s: Session, scope: str, scope_id: int, hide: set[int] | None = None) -> list[dict]:
    rows = s.execute(
        select(Message, User).join(User, User.id == Message.user_id)
        .where(Message.scope == scope, Message.scope_id == scope_id).order_by(Message.id.desc()).limit(50)
    ).all()  # fmt: skip
    return [{"id": m.id, "text": m.text, "created_at": m.created_at, "user": {"username": u.username, "display_name": u.display_name, "avatar": u.avatar}}
            for m, u in reversed(rows) if u.id not in (hide or set())]  # fmt: skip


@router.post("/parties")
def create_party(body: PartyCreate, me: Me) -> dict:
    with db() as s:
        if s.get(PartyMember, me):
            raise HTTPException(409, "Leave your current party first.")
        party = Party(name=_clean(body.name, 40), code=invite_code(), leader_id=me)
        s.add(party)
        s.flush()
        s.add(PartyMember(user_id=me, party_id=party.id))
    return my_party(me)


@router.post("/parties/join")
def join_party(body: PartyJoin, me: Me) -> dict:
    if not limiter.allow(f"code:{me}", 20, 3600):
        raise HTTPException(429, "Too many code attempts. Try again later.")
    with db() as s:
        if s.get(PartyMember, me):
            raise HTTPException(409, "Leave your current party first.")
        party = s.scalar(select(Party).where(Party.code == body.code.strip().upper()))
        if party is None:
            raise HTTPException(404, "No party with that code.")
        size = s.scalar(select(func.count()).select_from(PartyMember).where(PartyMember.party_id == party.id))
        if size >= config.PARTY_MAX:
            raise HTTPException(409, f"That party is full ({config.PARTY_MAX} max).")
        s.add(PartyMember(user_id=me, party_id=party.id))
        _post(s, me, "party", "🎉", f"joined the party {party.name}")
    return my_party(me)


@router.get("/parties/mine")
def my_party(me: Me) -> dict:
    with db() as s:
        party = _party_of(s, me)
        if party is None:
            return {"party": None}
        member_ids = list(s.scalars(select(PartyMember.user_id).where(PartyMember.party_id == party.id)))
        users = s.scalars(select(User).where(User.id.in_(member_ids))).all()
        weeks = _weeks(s, member_ids)
        members = [{**public_user(u, weeks.get(u.id)), "leader": u.id == party.leader_id} for u in users]
        progress = sum(m["week"][party.goal_kind] for m in members)
        members.sort(key=lambda m: -m["week"][party.goal_kind])
        return {"party": {"id": party.id, "name": party.name, "code": party.code, "leader": party.leader_id == me,
                          "goal_kind": party.goal_kind, "goal_target": party.goal_target, "progress": progress,
                          "week": current_week(), "members": members, "max": config.PARTY_MAX,
                          "messages": _messages(s, "party", party.id, _blocked(s, me))}}  # fmt: skip


@router.patch("/parties/mine")
def set_party_goal(body: PartyGoal, me: Me) -> dict:
    with db() as s:
        party = _party_of(s, me)
        if party is None or party.leader_id != me:
            raise HTTPException(403, "Only the party leader can set the goal.")
        party.goal_kind, party.goal_target = body.goal_kind, body.goal_target
    return my_party(me)


@router.post("/parties/leave")
def leave_party(me: Me) -> dict:
    with db() as s:
        member = s.get(PartyMember, me)
        if member is None:
            return {"party": None}
        party = s.get(Party, member.party_id)
        s.delete(member)
        s.flush()
        if party:
            rest = s.scalars(select(PartyMember).where(PartyMember.party_id == party.id).order_by(PartyMember.joined_at)).all()
            if not rest:
                s.execute(delete(Message).where(Message.scope == "party", Message.scope_id == party.id))
                s.delete(party)
            elif party.leader_id == me:
                party.leader_id = rest[0].user_id  # longest-standing member leads now
    return {"party": None}


@router.post("/parties/mine/chat")
def party_chat(body: ChatIn, me: Me) -> dict:
    if not limiter.allow(f"chat:{me}", 20, 60):
        raise HTTPException(429, "Slow down a little.")
    with db() as s:
        party = _party_of(s, me)
        if party is None:
            raise HTTPException(404, "You're not in a party.")
        s.add(Message(scope="party", scope_id=party.id, user_id=me, text=_clean(body.text, 500)))
    return my_party(me)


# ---------- guilds ----------


class GuildCreate(BaseModel):
    name: str = Field(min_length=3, max_length=40)
    tag: str = Field(min_length=2, max_length=5)
    emblem: str = Field(default="🏰", max_length=EMOJI_MAX)
    description: str = Field(default="", max_length=300)
    public: bool = True

    @field_validator("tag")
    @classmethod
    def _tag(cls, v: str) -> str:
        v = v.strip().upper()
        if not re.match(r"^[A-Z0-9]{2,5}$", v):
            raise ValueError("2-5 letters or numbers")
        return v


class GuildJoin(BaseModel):
    invite_code: str | None = Field(default=None, max_length=10)


class RoleChange(BaseModel):
    role: Literal["officer", "member"]


def guild_tiers(members: int) -> list[dict]:
    """The weekly guild quest: chests unlocked by the guild's combined XP, scaled to its size."""
    n = max(1, members)
    return [{"name": "Bronze chest", "icon": "🥉", "xp": 300 * n}, {"name": "Silver chest", "icon": "🥈", "xp": 800 * n},
            {"name": "Gold chest", "icon": "🥇", "xp": 1500 * n}]  # fmt: skip


def _guild_summary(s: Session, g: Guild) -> dict:
    member_ids = list(s.scalars(select(GuildMember.user_id).where(GuildMember.guild_id == g.id)))
    week_xp = s.scalar(select(func.coalesce(func.sum(WeekStat.xp), 0)).where(WeekStat.user_id.in_(member_ids), WeekStat.week == current_week())) if member_ids else 0
    return {"id": g.id, "name": g.name, "tag": g.tag, "emblem": g.emblem, "description": g.description, "public": g.public,
            "members": len(member_ids), "week_xp": week_xp, "max": config.GUILD_MAX}  # fmt: skip


@router.get("/guilds")
def list_guilds(me: Me, q: str = "") -> list[dict]:
    with db() as s:
        stmt = select(Guild).where(Guild.public.is_(True))
        if q.strip():
            stmt = stmt.where(func.lower(Guild.name).like(f"%{q.strip().lower().replace('%', '')}%"))
        guilds = s.scalars(stmt.limit(50)).all()
        out = [_guild_summary(s, g) for g in guilds]
        out.sort(key=lambda g: (-g["week_xp"], -g["members"]))
        return out


@router.post("/guilds")
def create_guild(body: GuildCreate, me: Me) -> dict:
    with db() as s:
        if s.get(GuildMember, me):
            raise HTTPException(409, "Leave your current guild first.")
        if s.scalar(select(Guild.id).where(func.lower(Guild.name) == body.name.strip().lower())):
            raise HTTPException(409, "A guild with that name already exists.")
        guild = Guild(name=_clean(body.name, 40), tag=body.tag, emblem=body.emblem or "🏰", description=_clean(body.description, 300),
                      public=body.public, invite_code=invite_code(8), leader_id=me)  # fmt: skip
        s.add(guild)
        s.flush()
        s.add(GuildMember(user_id=me, guild_id=guild.id, role="leader"))
        _post(s, me, "guild", guild.emblem, f"founded the guild {guild.name} [{guild.tag}]")
    return my_guild(me)


@router.post("/guilds/{guild_id}/join")
def join_guild(guild_id: int, body: GuildJoin, me: Me) -> dict:
    with db() as s:
        if s.get(GuildMember, me):
            raise HTTPException(409, "Leave your current guild first.")
        guild = s.get(Guild, guild_id)
        if guild is None or (not guild.public and (body.invite_code or "").upper() != guild.invite_code):
            raise HTTPException(404, "Guild not found, or it needs an invite code.")
        size = s.scalar(select(func.count()).select_from(GuildMember).where(GuildMember.guild_id == guild.id))
        if size >= config.GUILD_MAX:
            raise HTTPException(409, "That guild is full.")
        s.add(GuildMember(user_id=me, guild_id=guild.id))
        _post(s, me, "guild", guild.emblem, f"joined the guild {guild.name} [{guild.tag}]")
    return my_guild(me)


@router.post("/guilds/join-code")
def join_guild_by_code(body: GuildJoin, me: Me) -> dict:
    if not limiter.allow(f"code:{me}", 20, 3600):
        raise HTTPException(429, "Too many code attempts. Try again later.")
    with db() as s:
        guild = s.scalar(select(Guild).where(Guild.invite_code == (body.invite_code or "").strip().upper()))
        if guild is None:
            raise HTTPException(404, "No guild with that invite code.")
        guild_id = guild.id
    return join_guild(guild_id, body, me)


@router.get("/guilds/mine")
def my_guild(me: Me) -> dict:
    with db() as s:
        guild, membership = _guild_of(s, me)
        if guild is None or membership is None:
            return {"guild": None}
        rows = s.execute(select(GuildMember, User).join(User, User.id == GuildMember.user_id).where(GuildMember.guild_id == guild.id)).all()
        weeks = _weeks(s, [u.id for _, u in rows])
        members = [{**public_user(u, weeks.get(u.id)), "role": m.role} for m, u in rows]
        members.sort(key=lambda m: ({"leader": 0, "officer": 1}.get(m["role"], 2), -m["week"]["xp"]))
        summary = _guild_summary(s, guild)
        return {"guild": {**summary, "role": membership.role,
                          "invite_code": guild.invite_code if membership.role in ("leader", "officer") else None,
                          "tiers": guild_tiers(summary["members"]), "week": current_week(), "member_list": members,
                          "messages": _messages(s, "guild", guild.id, _blocked(s, me))}}  # fmt: skip


@router.post("/guilds/leave")
def leave_guild(me: Me) -> dict:
    with db() as s:
        member = s.get(GuildMember, me)
        if member is None:
            return {"guild": None}
        guild = s.get(Guild, member.guild_id)
        s.delete(member)
        s.flush()
        if guild:
            rest = s.scalars(select(GuildMember).where(GuildMember.guild_id == guild.id).order_by(GuildMember.joined_at)).all()
            if not rest:
                s.execute(delete(Message).where(Message.scope == "guild", Message.scope_id == guild.id))
                s.delete(guild)
            elif guild.leader_id == me:
                heir = next((m for m in rest if m.role == "officer"), rest[0])
                heir.role, guild.leader_id = "leader", heir.user_id
    return {"guild": None}


@router.post("/guilds/mine/members/{user_id}/role")
def set_role(user_id: int, body: RoleChange, me: Me) -> dict:
    with db() as s:
        guild, mine = _guild_of(s, me)
        target = s.get(GuildMember, user_id)
        if guild is None or mine is None or mine.role != "leader" or target is None or target.guild_id != guild.id or user_id == me:
            raise HTTPException(403, "Only the guild leader can change roles.")
        target.role = body.role
    return my_guild(me)


@router.post("/guilds/mine/members/{user_id}/kick")
def kick(user_id: int, me: Me) -> dict:
    with db() as s:
        guild, mine = _guild_of(s, me)
        target = s.get(GuildMember, user_id)
        if guild is None or mine is None or target is None or target.guild_id != guild.id or user_id == me:
            raise HTTPException(404, "Member not found.")
        if mine.role == "member" or target.role == "leader" or (mine.role == "officer" and target.role == "officer"):
            raise HTTPException(403, "You can't remove that member.")
        s.delete(target)
    return my_guild(me)


@router.post("/guilds/mine/chat")
def guild_chat(body: ChatIn, me: Me) -> dict:
    if not limiter.allow(f"chat:{me}", 20, 60):
        raise HTTPException(429, "Slow down a little.")
    with db() as s:
        guild, _ = _guild_of(s, me)
        if guild is None:
            raise HTTPException(404, "You're not in a guild.")
        s.add(Message(scope="guild", scope_id=guild.id, user_id=me, text=_clean(body.text, 500)))
    return my_guild(me)


# ---------- leaderboards ----------


@router.get("/leaderboard")
def leaderboard(me: Me, scope: Literal["friends", "guild", "global"] = "friends", metric: Literal["xp", "applications", "hunts", "quests"] = "xp") -> dict:
    with db() as s:
        if scope == "friends":
            ids = set(_friend_ids(s, me)) | {me}
            users = s.scalars(select(User).where(User.id.in_(ids))).all()
        elif scope == "guild":
            guild, _ = _guild_of(s, me)
            ids = set(s.scalars(select(GuildMember.user_id).where(GuildMember.guild_id == guild.id))) if guild else {me}
            users = s.scalars(select(User).where(User.id.in_(ids))).all()
        else:
            top = s.execute(
                select(User, WeekStat).join(WeekStat, and_(WeekStat.user_id == User.id, WeekStat.week == current_week()))
                .where(or_(User.discoverable.is_(True), User.id == me)).order_by(getattr(WeekStat, metric).desc()).limit(50)
            ).all()  # fmt: skip
            hidden = _blocked(s, me)
            users = [u for u, _ in top if u.id not in hidden]
            if me not in {u.id for u in users}:
                you = s.get(User, me)
                if you:
                    users.append(you)
        weeks = _weeks(s, [u.id for u in users])
        rows = [{**public_user(u, weeks.get(u.id)), "you": u.id == me} for u in users]
        rows.sort(key=lambda r: (-r["week"][metric], -r["xp"]))
        for i, r in enumerate(rows):
            r["rank"] = i + 1
        return {"scope": scope, "metric": metric, "week": current_week(), "rows": rows}


# ---------- assembly ----------


def create_app(database_url: str | None = None) -> FastAPI:
    init(database_url)
    app = FastAPI(title="JobQuest Realm", version=VERSION, docs_url="/realm/docs", openapi_url="/realm/openapi.json")
    if config.ALLOWED_ORIGINS:
        app.add_middleware(CORSMiddleware, allow_origins=config.ALLOWED_ORIGINS, allow_methods=["*"], allow_headers=["Authorization", "Content-Type"])
    app.include_router(router)
    return app
