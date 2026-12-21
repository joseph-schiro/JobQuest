"""On a shared JobQuest, a realm of its own: everyone on the host finds each other in the Tavern, no setup.

The realm server (the `realm` package, normally run on its own) is mounted inside the shared JobQuest at
/realm/v1, with its database in the data folder. Nobody can sign up or sign in to it from outside: each
person on the host gets a realm account made for them here, and their JobQuest talks to it with that
account's token, like it would to any realm.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
from typing import Any

from . import config, db, settings

log = logging.getLogger(__name__)

_mounted: list[bool] = []
CLOSED_PATHS = ("/realm/v1/auth/register", "/realm/v1/auth/login")  # accounts are only made in here


def base_url() -> str:
    return f"http://127.0.0.1:{config.PORT}"


def is_builtin(url: str) -> bool:
    return bool(_mounted) and url.rstrip("/") == base_url()


def mount(app: Any) -> bool:
    """Add the realm's routes to the shared JobQuest (False when the realm package isn't installed)."""
    os.environ.setdefault("REALM_DATA_DIR", str(config.DATA_DIR))  # read when the realm package loads: keep it in our folder
    try:
        from realm import models
        from realm.app import router
    except ImportError:
        log.info("The realm package isn't available; the Tavern needs an outside realm.")
        return False
    models.init(f"sqlite:///{config.DATA_DIR / 'realm.db'}")
    app.include_router(router)
    _mounted.append(True)
    return True


def _realm_name(username: str, account_id: int) -> str:
    base = re.sub(r"[^a-z0-9_]", "_", username.lower())[:20]
    return base if len(base) >= 3 else f"{base}_{account_id}"[:20]


def connect(account_id: int, username: str, display_name: str) -> None:
    """Give the person whose work this is (db.tenant()) a realm account here and sign them in, unless they
    already use a realm. The same JobQuest account always gets the same realm account back."""
    url = settings.get("realm_url")
    if not _mounted or (url and not (is_builtin(url) and not settings.get_secret("realm_token"))):
        return  # they use another realm, or are already signed in to this one
    from sqlalchemy import select

    from realm.app import _issue, _post
    from realm.models import User
    from realm.models import db as realm_db
    from realm.security import hash_password

    from . import hosting

    key = f"realm:{account_id}"
    with realm_db() as s:
        known = hosting.meta(key)
        user = s.scalar(select(User).where(User.username == known)) if known else None
        if user is None:
            name = _realm_name(username, account_id)
            if s.scalar(select(User.id).where(User.username == name)):
                name = f"{name[:15]}_{account_id}"[:20]
            user = User(username=name, display_name=display_name[:40] or name, password_hash=hash_password(secrets.token_urlsafe(24)))
            s.add(user)
            s.flush()
            _post(s, user.id, "joined", "🌟", "joined the realm")
            hosting.set_meta(key, name)
        token = _issue(s, user)
        realm_user = user.username
    settings.set_secret("realm_token", token)
    settings.update({"realm_url": base_url(), "realm_user": realm_user, "realm_synced": {}})


def forget(account_id: int) -> None:
    """Someone was removed from the host: their realm account is closed and nobody can be linked to it again."""
    from . import hosting

    key = f"realm:{account_id}"
    name = hosting.meta(key)
    if name is None:
        return
    hosting.set_meta(key, None)
    if not _mounted:
        return
    from sqlalchemy import delete, select

    from realm.models import Session_, User
    from realm.models import db as realm_db

    with realm_db() as s:
        user = s.scalar(select(User).where(User.username == name))
        if user is not None:
            user.banned = True
            s.execute(delete(Session_).where(Session_.user_id == user.id))


def connect_everyone() -> None:
    """At start: everyone on the host (the owner too) gets their realm account, if they don't use another realm."""
    if not _mounted:
        return
    from . import hosting

    for who in hosting.everyone():
        try:
            with db.acting_for(hosting.tenant_for(who)):
                connect(who.id, who.username, who.display_name)
        except Exception:
            log.exception("Couldn't give %s a realm account", who.username)
