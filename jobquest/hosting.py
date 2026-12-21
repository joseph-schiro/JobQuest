"""Sharing one JobQuest with family and friends (host mode).

JobQuest runs on one always-on computer and people use it from a browser anywhere, reaching it
through a tunnel such as Cloudflare Tunnel or Tailscale Funnel (see HOSTING.md). Everyone signs in,
and each person's data is a separate database (db.tenant_by_id), so nobody can see anyone else's
resume, jobs or journal. The owner, whose computer it is, keeps the desktop app's own data and decides
the shared things: which AI model runs, power, updates, and who's invited.

Accounts live in their own small database (host.db), apart from everyone's data.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import re
import secrets
import shutil
import threading
import time
from collections import defaultdict, deque
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from . import config, db

log = logging.getLogger(__name__)

SESSION_DAYS = 60  # signed in this long without signing in again; using JobQuest keeps extending it
INVITE_DAYS = 7
RESET_DAYS = 2
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,23}$")
MEMBER_SCAN_FLOOR = 120  # minutes: on a shared computer, each person's own job search runs at most this often
MEMBER_AI_BUDGET = 10  # new jobs per search that get the AI's full look, per person
QUIET_AFTER_DAYS = 21  # someone who hasn't opened JobQuest in this long gets no background searches


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class HostBase(DeclarativeBase):
    pass


class Account(HostBase):
    __tablename__ = "accounts"
    __table_args__ = {"sqlite_autoincrement": True}  # ids are never reused: nobody inherits a removed person's data or realm account

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(24), unique=True)
    display_name: Mapped[str] = mapped_column(String(40))
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(10), default="member")  # owner | member
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)


class LoginSession(HostBase):
    __tablename__ = "login_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    agent: Mapped[str] = mapped_column(String(200), default="")


class Invite(HostBase):
    __tablename__ = "invites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(8), default="join")  # join | reset
    note: Mapped[str] = mapped_column(String(60), default="")  # who it's for, so the owner can tell links apart
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=True)  # reset: whose
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HostMeta(HostBase):
    __tablename__ = "host_meta"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)


# ---------------------------------------------------------------- the accounts database

_factory: sessionmaker | None = None
_factory_lock = threading.Lock()


def _sessions() -> sessionmaker:
    global _factory
    with _factory_lock:
        if _factory is None:
            config.ensure_dirs()
            made = db.make_engine(config.DATA_DIR / "host.db")
            HostBase.metadata.create_all(made)
            _factory = sessionmaker(made, expire_on_commit=False)
        return _factory


@contextmanager
def _db() -> Iterator[Session]:
    s = _sessions()()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


# ---------------------------------------------------------------- passwords, tokens, rate limits (standard library only)

_N, _R, _P = 2**14, 8, 1  # scrypt: memory-hard; 16 MB per hash


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        test = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(test.hex(), digest)
    except (ValueError, TypeError):
        return False


_dummy: list[str] = []


def _dummy_hash() -> str:
    """A real hash to check against when the username doesn't exist, so timing doesn't reveal which names are taken."""
    if not _dummy:
        _dummy.append(hash_password(secrets.token_hex(8)))
    return _dummy[0]


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _code() -> str:
    return secrets.token_urlsafe(18)


class RateLimiter:
    """Sliding-window limiter kept in memory, keyed by e.g. address or account."""

    MAX_KEYS = 20_000
    LONGEST_WINDOW = 3600  # no caller counts over more than an hour

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._next_prune = 0.0

    def allow(self, key: str, limit: int, per_seconds: float) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > self.MAX_KEYS and now >= self._next_prune:
                self._prune(now)
            hits = self._hits[key]
            while hits and now - hits[0] > per_seconds:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True

    def _prune(self, now: float) -> None:
        """Forget keys with no hit inside the longest window; if a flood still leaves too many, start over."""
        kept = {k: v for k, v in self._hits.items() if v and now - v[-1] <= self.LONGEST_WINDOW}
        self._hits = defaultdict(deque, kept if len(kept) <= self.MAX_KEYS else {})
        self._next_prune = now + 60


limiter = RateLimiter()


def client_ip(peer: str | None, headers: dict[str, str]) -> str:
    """The visitor's address. Behind a tunnel every connection comes from this computer (or the container
    network), so then the tunnel's forwarded header is the real one; from anywhere else it's ignored."""
    try:
        trusted = peer is not None and (ipaddress.ip_address(peer).is_loopback or ipaddress.ip_address(peer).is_private)
    except ValueError:
        trusted = False
    if trusted:
        # The last X-Forwarded-For entry is the one the tunnel added: Tailscale Funnel replaces the header with the
        # real address, and cloudflared appends the real address to whatever the visitor sent. Anything earlier
        # in the list, and headers like CF-Connecting-IP, could come from the visitor themselves.
        forwarded = headers.get("x-forwarded-for", "").split(",")[-1].strip()
        if forwarded:
            return forwarded[:64]
    return peer or "?"


# ---------------------------------------------------------------- who's signed in

@dataclass(frozen=True)
class Member:
    id: int
    username: str
    display_name: str
    role: str

    @property
    def is_owner(self) -> bool:
        return self.role == "owner"

    @property
    def tenant_id(self) -> int:
        return 0 if self.is_owner else self.id  # the owner keeps the desktop app's own data


current: ContextVar[Member | None] = ContextVar("jobquest_member", default=None)


def signed_in() -> Member | None:
    return current.get()


def is_guest() -> bool:
    """A signed-in person who isn't the owner (only possible on a shared host)."""
    who = current.get()
    return config.HOST_MODE and who is not None and not who.is_owner


GUEST_NO_AI = "The person who runs this JobQuest hasn't set up its AI yet. Let them know, and try again later."


def no_ai(message: str) -> str:
    """'Set up an AI in Settings' is advice only the owner can take: guests hear who to ask instead."""
    return GUEST_NO_AI if is_guest() else message


def _member(row: Account) -> Member:
    return Member(row.id, row.username, row.display_name, row.role)


def tenant_for(who: Member) -> db.Tenant:
    return db.tenant_by_id(who.tenant_id)


_cache: dict[str, tuple[float, Member | None]] = {}  # token hash -> (looked up at, who)
_cache_lock = threading.Lock()
_cache_gen = [0]  # bumped whenever entries are forgotten, so an in-flight lookup doesn't put an old answer back
CACHE_SECONDS = 30


def cached_member(token: str | None) -> tuple[bool, Member | None]:
    """(found in the cache, who): lets the gate skip a database trip for the common case."""
    if not token or len(token) > 200:
        return True, None
    with _cache_lock:
        hit = _cache.get(_token_hash(token))
        if hit is not None and time.monotonic() - hit[0] < CACHE_SECONDS:
            return True, hit[1]
    return False, None


def _forget_cached(account_id: int | None = None) -> None:
    with _cache_lock:
        _cache_gen[0] += 1
        if account_id is None:
            _cache.clear()
        else:
            for key in [k for k, (_, m) in _cache.items() if m is not None and m.id == account_id]:
                del _cache[key]


def member_for_token(token: str | None) -> Member | None:
    """The account a session cookie belongs to, if it's valid. Keeps an active session from expiring."""
    if not token or len(token) > 200:
        return None
    key = _token_hash(token)
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(key)
        if hit is not None and now - hit[0] < CACHE_SECONDS:
            return hit[1]
        generation = _cache_gen[0]
    found: Member | None = None
    with _db() as s:
        sess = s.get(LoginSession, key)
        if sess is not None and _aware(sess.expires_at) > utcnow():
            row = s.get(Account, sess.account_id)
            if row is not None and not row.disabled:
                found = _member(row)
                if _aware(sess.expires_at) - utcnow() < timedelta(days=SESSION_DAYS - 1):
                    sess.expires_at = utcnow() + timedelta(days=SESSION_DAYS)
                if row.last_seen is None or utcnow() - _aware(row.last_seen) > timedelta(minutes=5):
                    row.last_seen = utcnow()
    with _cache_lock:
        if len(_cache) > 5000:
            _cache.clear()
        if _cache_gen[0] == generation:  # nobody was paused or signed out meanwhile
            _cache[key] = (now, found)
    return found


# ---------------------------------------------------------------- accounts

class AccountError(ValueError):
    """Something the person can fix (taken username, short password, used invite)."""


def _check_new(username: str, password: str, display_name: str) -> tuple[str, str]:
    username = username.strip().lower()
    if not USERNAME_RE.match(username):
        raise AccountError("Usernames are 3 to 24 letters, numbers, dots, dashes or underscores.")
    if len(password) < 8:
        raise AccountError("Passwords need at least 8 characters.")
    if len(password) > 200:
        raise AccountError("That password is too long.")
    name = re.sub(r"[\x00-\x1f\x7f]", "", display_name).strip()[:40]
    if not name:
        raise AccountError("Add the name people should see.")
    return username, name


def has_owner() -> bool:
    with _db() as s:
        return s.scalar(select(func.count()).select_from(Account).where(Account.role == "owner")) > 0


def setup_code() -> str | None:
    """While nobody owns this JobQuest yet, a code that lets the first person in (printed to the log at start)."""
    if has_owner():
        return None
    code = secrets.token_hex(4).upper()
    with _db() as s:
        row = s.get(HostMeta, "setup_code")
        if row is None:
            s.add(HostMeta(key="setup_code", value=_token_hash(code)))
        else:
            row.value = _token_hash(code)
    return code


def create_owner(username: str, password: str, display_name: str, code: str | None = None, *, trusted: bool = False) -> Member:
    """The owner's account. `trusted`: asked for from this computer's own desktop app (no code needed)."""
    username, name = _check_new(username, password, display_name)
    hashed = hash_password(password)
    with _db() as s:
        if s.scalar(select(func.count()).select_from(Account).where(Account.role == "owner")):
            raise AccountError("This JobQuest already has an owner.")
        if not trusted:
            stored = s.get(HostMeta, "setup_code")
            if stored is None or not code or not hmac.compare_digest(stored.value, _token_hash(code.strip().upper())):
                raise AccountError("That setup code isn't right. It's in the JobQuest log on the host computer.")
        if s.scalar(select(Account.id).where(Account.username == username)):
            raise AccountError("That username is taken.")
        row = Account(username=username, display_name=name, password_hash=hashed, role="owner")
        s.add(row)
        meta = s.get(HostMeta, "setup_code")
        if meta is not None:
            s.delete(meta)
        try:
            s.flush()
        except IntegrityError as exc:
            raise AccountError("That username is taken.") from exc
        return _member(row)


def sign_in(username: str, password: str, agent: str = "") -> tuple[str, Member] | None:
    username = username.strip().lower()
    with _db() as s:
        row = s.scalar(select(Account).where(Account.username == username))
        stored = row.password_hash if row is not None else _dummy_hash()
    if not verify_password(password, stored) or row is None or row.disabled:
        return None
    token = secrets.token_urlsafe(32)
    with _db() as s:
        s.add(LoginSession(token_hash=_token_hash(token), account_id=row.id, expires_at=utcnow() + timedelta(days=SESSION_DAYS), agent=agent[:200]))
        acct = s.get(Account, row.id)
        if acct is not None:
            acct.last_seen = utcnow()
        # Old sessions tidy themselves away.
        s.query(LoginSession).filter(LoginSession.expires_at < utcnow()).delete()
    return token, _member(row)


def sign_out(token: str | None) -> None:
    if not token:
        return
    key = _token_hash(token)
    with _db() as s:
        found = s.get(LoginSession, key)
        if found is not None:
            s.delete(found)
    with _cache_lock:
        _cache.pop(key, None)


def change_password(account_id: int, old: str, new: str, keep_token: str | None = None) -> None:
    """New password; every other sign-in ends (if the old one leaked, so does whoever used it)."""
    if len(new) < 8:
        raise AccountError("Passwords need at least 8 characters.")
    keep = _token_hash(keep_token) if keep_token else ""
    with _db() as s:
        row = s.get(Account, account_id)
        if row is None or not verify_password(old, row.password_hash):
            raise AccountError("Your current password isn't right.")
        row.password_hash = hash_password(new)
        s.query(LoginSession).filter(LoginSession.account_id == account_id, LoginSession.token_hash != keep).delete()
    _forget_cached(account_id)


def create_invite(created_by: int, note: str = "", days: int = INVITE_DAYS, *, kind: str = "join", account_id: int | None = None) -> str:
    """A one-time link code. Only its hash is stored, so the link can be shown once and never again."""
    code = _code()
    with _db() as s:
        s.add(Invite(code_hash=_token_hash(code), kind=kind, note=re.sub(r"[\x00-\x1f\x7f]", "", note).strip()[:60],
                     account_id=account_id, created_by=created_by, expires_at=utcnow() + timedelta(days=max(1, min(days, 30)))))  # fmt: skip
    return code


def _claim(s: Session, invite: Invite) -> None:
    """Mark an invite used, atomically: if two people open the same link at once, only one gets in."""
    done = s.execute(update(Invite).where(Invite.id == invite.id, Invite.used_at.is_(None)).values(used_at=utcnow()))
    if done.rowcount != 1:
        raise AccountError("This link was just used. Ask for a new one.")


def _open_invite(s: Session, code: str) -> Invite | None:
    if not code or len(code) > 100:
        return None
    row = s.scalar(select(Invite).where(Invite.code_hash == _token_hash(code)))
    if row is None or row.used_at is not None or _aware(row.expires_at) < utcnow():
        return None
    return row


def invite_info(code: str) -> dict | None:
    with _db() as s:
        row = _open_invite(s, code)
        if row is None:
            return None
        inviter = s.get(Account, row.created_by) if row.created_by else None
        person = s.get(Account, row.account_id) if row.account_id else None
        return {
            "kind": row.kind,
            "from": inviter.display_name if inviter else None,
            "username": person.username if person else None,
            "expires_at": row.expires_at,
        }


def join(code: str, username: str, password: str, display_name: str) -> Member:
    username, name = _check_new(username, password, display_name)
    hashed = hash_password(password)
    try:
        with _db() as s:
            invite = _open_invite(s, code)
            if invite is None or invite.kind != "join":
                raise AccountError("This invite link has expired or was already used. Ask for a new one.")
            if s.scalar(select(Account.id).where(Account.username == username)):
                raise AccountError("That username is taken.")
            _claim(s, invite)
            row = Account(username=username, display_name=name, password_hash=hashed, role="member")
            s.add(row)
            s.flush()
            made = _member(row)
    except IntegrityError as exc:  # someone took the name in the same moment
        raise AccountError("That username is taken.") from exc
    db.tenant_by_id(made.tenant_id)  # their own database, ready before they first sign in
    return made


def reset_password(code: str, password: str) -> Member:
    if len(password) < 8:
        raise AccountError("Passwords need at least 8 characters.")
    hashed = hash_password(password)
    with _db() as s:
        invite = _open_invite(s, code)
        if invite is None or invite.kind != "reset" or invite.account_id is None:
            raise AccountError("This reset link has expired or was already used. Ask for a new one.")
        row = s.get(Account, invite.account_id)
        if row is None:
            raise AccountError("That account no longer exists.")
        if row.disabled:
            raise AccountError("This account is paused. Ask the person who runs this JobQuest.")
        _claim(s, invite)
        row.password_hash = hashed
        s.query(LoginSession).filter(LoginSession.account_id == row.id).delete()  # signed out everywhere
        made = _member(row)
    _forget_cached(made.id)
    return made


# ---------------------------------------------------------------- the owner's view

def _folder_size(path) -> int:  # type: ignore[no-untyped-def]
    total = 0
    try:
        for item in path.rglob("*"):
            if item.is_file():
                total += item.stat().st_size
    except OSError:
        pass
    return total


def people() -> list[dict]:
    with _db() as s:
        rows = s.scalars(select(Account).order_by(Account.role.desc(), Account.created_at)).all()
    out = []
    for row in rows:
        folder = config.DATA_DIR / "people" / str(row.id)
        out.append({
            "id": row.id, "username": row.username, "display_name": row.display_name, "role": row.role,
            "created_at": row.created_at, "last_seen": row.last_seen, "disabled": row.disabled,
            "data_mb": round(_folder_size(folder) / 1e6, 1) if row.role != "owner" and folder.is_dir() else None,
        })  # fmt: skip
    return out


def invites() -> list[dict]:
    with _db() as s:
        rows = s.scalars(select(Invite).where(Invite.used_at.is_(None), Invite.expires_at > utcnow()).order_by(Invite.created_at.desc())).all()
        return [{"id": r.id, "kind": r.kind, "note": r.note, "created_at": r.created_at, "expires_at": r.expires_at} for r in rows]


def cancel_invite(invite_id: int) -> None:
    with _db() as s:
        row = s.get(Invite, invite_id)
        if row is not None:
            s.delete(row)


def set_disabled(account_id: int, disabled: bool) -> None:
    with _db() as s:
        row = s.get(Account, account_id)
        if row is None or row.role == "owner":
            raise AccountError("The owner can't be paused.")
        row.disabled = disabled
        if disabled:
            s.query(LoginSession).filter(LoginSession.account_id == account_id).delete()
            s.query(Invite).filter(Invite.account_id == account_id, Invite.used_at.is_(None)).delete()  # open reset links too
    _forget_cached(account_id)


def remove(account_id: int) -> None:
    """Delete someone's account and everything they kept in JobQuest. Background work must be stopped first."""
    with _db() as s:
        row = s.get(Account, account_id)
        if row is None:
            return
        if row.role == "owner":
            raise AccountError("The owner can't be removed.")
        s.query(LoginSession).filter(LoginSession.account_id == account_id).delete()
        s.query(Invite).filter(Invite.account_id == account_id).delete()
        s.delete(row)
    _forget_cached(account_id)
    db.forget_tenant(account_id)
    folder = config.DATA_DIR / "people" / str(account_id)
    shutil.rmtree(folder, ignore_errors=True)
    if folder.exists():  # something still had a file open: move it aside so it can never be reattached
        try:
            folder.rename(folder.with_name(f"removed-{account_id}-{int(time.time())}"))
        except OSError:
            log.exception("Couldn't delete or move %s", folder)
    from . import builtin_realm

    builtin_realm.forget(account_id)


def meta(key: str) -> Any:
    with _db() as s:
        row = s.get(HostMeta, key)
        return row.value if row is not None else None


def set_meta(key: str, value: Any) -> None:
    with _db() as s:
        row = s.get(HostMeta, key)
        if row is None:
            s.add(HostMeta(key=key, value=value))
        else:
            row.value = value


def everyone() -> list[Member]:
    """Every active account, the owner first."""
    with _db() as s:
        rows = s.scalars(select(Account).where(Account.disabled.is_(False)).order_by(Account.role.desc(), Account.id)).all()
        return [_member(r) for r in rows]


def member_ids() -> list[int]:
    """Everyone but the owner whose account is active: they get their own background job search."""
    if not config.HOST_MODE:
        return []
    with _db() as s:
        return list(s.scalars(select(Account.id).where(Account.role == "member", Account.disabled.is_(False))).all())


def wants_background(tenant_id: int) -> bool:
    """Background searches for people who still use JobQuest; the owner always."""
    if tenant_id == 0 or not config.HOST_MODE:
        return True
    with _db() as s:
        row = s.get(Account, tenant_id)
    if row is None or row.disabled:
        return False
    seen = row.last_seen or row.created_at
    return utcnow() - _aware(seen) < timedelta(days=QUIET_AFTER_DAYS)
