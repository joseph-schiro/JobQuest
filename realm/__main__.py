"""Run or look after a realm.

    python -m realm                      run the server (settings from REALM_* environment variables)
    python -m realm stats                accounts, guilds, parties, open reports
    python -m realm reports [--all]      list reports (open ones by default)
    python -m realm resolve ID           mark a report handled
    python -m realm ban USERNAME         suspend an account (signs it out everywhere)
    python -m realm unban USERNAME
"""

from __future__ import annotations

import argparse
import sys

from . import config


def serve() -> None:
    import uvicorn

    from .app import create_app

    print(f"JobQuest Realm listening on http://{config.HOST}:{config.PORT}  (data: {config.DATABASE_URL})")
    uvicorn.run(create_app(), host=config.HOST, port=config.PORT, proxy_headers=config.TRUST_PROXY, log_level="info")


def admin(args: argparse.Namespace) -> int:
    from sqlalchemy import delete, func, select

    from .models import Guild, Party, Report, Session_, User, db, init

    init()
    with db() as s:
        if args.command == "stats":
            count = lambda model: s.scalar(select(func.count()).select_from(model))  # noqa: E731
            print(f"accounts {count(User)} · guilds {count(Guild)} · parties {count(Party)} · "
                  f"open reports {s.scalar(select(func.count()).select_from(Report).where(Report.status == 'open'))}")  # fmt: skip
        elif args.command == "reports":
            stmt = select(Report).order_by(Report.id.desc())
            if not args.all:
                stmt = stmt.where(Report.status == "open")
            names = {u.id: u.username for u in s.scalars(select(User))}
            for r in s.scalars(stmt.limit(200)):
                print(f"#{r.id} [{r.status}] {r.created_at:%Y-%m-%d} {names.get(r.reporter_id, '?')} → {names.get(r.target_id, '?')}: "
                      f"{r.reason} {r.details!r} {('· context: ' + r.context[:120]) if r.context else ''}")  # fmt: skip
        elif args.command == "resolve":
            report = s.get(Report, args.target)
            if report is None:
                print("No such report.")
                return 1
            report.status = "resolved"
            print(f"Report #{report.id} resolved.")
        else:
            user = s.scalar(select(User).where(User.username == args.target.lower()))
            if user is None:
                print("No such account.")
                return 1
            user.banned = args.command == "ban"
            if user.banned:
                s.execute(delete(Session_).where(Session_.user_id == user.id))
            print(f"@{user.username} {'suspended and signed out' if user.banned else 'restored'}.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m realm", description="Run or look after a JobQuest realm.")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("serve")
    sub.add_parser("stats")
    reports = sub.add_parser("reports")
    reports.add_argument("--all", action="store_true")
    for name in ("resolve", "ban", "unban"):
        p = sub.add_parser(name)
        p.add_argument("target", type=int if name == "resolve" else str)
    args = parser.parse_args()
    if args.command in (None, "serve"):
        serve()
        return 0
    return admin(args)


if __name__ == "__main__":
    sys.exit(main())
