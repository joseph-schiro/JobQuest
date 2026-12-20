"""People you know: friends, former coworkers and recruiters, matched to the companies you're applying to.

Referrals are about 1% of applications but around 18% of hires (Ashby's hiring data), and "who do I even
ask, and what do I say?" is one of the hardest parts of a search when you're worn out. So this keeps a
small list of people, shows who you know at a company right on its jobs, reminds you to check in, and
drafts the short, low-pressure message (a referral ask, a check-in, a thank-you) for you to edit.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, Field
from sqlalchemy import Date, DateTime, Integer, String, Text, func, select
from sqlalchemy.orm import Mapped, mapped_column

from .. import prompts
from ..db import Base, session_scope
from ..events import bus
from ..llm import LLMProvider
from ..models import Job, Profile, utcnow
from ..schemas import Text as LenientText
from . import game

HOW = {
    "friend": "Friend or family",
    "coworker": "Worked together",
    "school": "From school",
    "recruiter": "Recruiter",
    "met": "Met them somewhere",
    "other": "Other",
}
ASKS = ("referral", "checkin", "thanks", "intro")
_CORP = re.compile(r"\b(inc|llc|ltd|corp|corporation|co|company|gmbh|plc|group|holdings|the)\b\.?", re.IGNORECASE)


class Person(Base):
    __tablename__ = "people"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    company: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(200), default="")
    how: Mapped[str] = mapped_column(String(16), default="other")
    email: Mapped[str] = mapped_column(String(200), default="")
    link: Mapped[str] = mapped_column(String(500), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    last_contact: Mapped[datetime | None] = mapped_column(Date)
    next_contact: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


def company_key(name: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", _CORP.sub(" ", name.lower())))


def as_dict(p: Person) -> dict:
    nxt = p.next_contact if p.next_contact is None or p.next_contact.tzinfo else p.next_contact.replace(tzinfo=timezone.utc)
    return {"id": p.id, "name": p.name, "company": p.company, "role": p.role, "how": p.how, "how_label": HOW.get(p.how, "Other"),
            "email": p.email, "link": p.link, "notes": p.notes, "last_contact": p.last_contact.isoformat() if p.last_contact else None,
            "next_contact": nxt}  # fmt: skip


def all_people() -> list[dict]:
    with session_scope() as s:
        return [as_dict(p) for p in s.scalars(select(Person).order_by(func.lower(Person.name)))]


def at_company(company: str) -> list[dict]:
    key = company_key(company)
    if not key:
        return []
    return [p for p in all_people() if p["company"] and company_key(p["company"]) == key]


def save(data: dict, person_id: int | None = None) -> dict:
    fields = {k: (str(v).strip() if isinstance(v, str) else v) for k, v in data.items() if k in ("name", "company", "role", "how", "email", "link", "notes", "next_contact")}
    if "how" in fields and fields["how"] not in HOW:
        fields["how"] = "other"
    with session_scope() as s:
        if person_id is None:
            person = Person(**fields)
            s.add(person)
        else:
            person = s.get(Person, person_id)
            if person is None:
                raise ValueError("Not found")
            for k, v in fields.items():
                setattr(person, k, v)
        s.flush()
        out = as_dict(person)
    bus.publish("people", {"id": out["id"]})
    return out


def delete(person_id: int) -> None:
    with session_scope() as s:
        person = s.get(Person, person_id)
        if person is not None:
            s.delete(person)
    bus.publish("people", {"id": person_id})


def contacted(person_id: int, check_back_days: int | None = None) -> dict:
    """You reached out: note the date, and optionally check back in a while."""
    with session_scope() as s:
        person = s.get(Person, person_id)
        if person is None:
            raise ValueError("Not found")
        person.last_contact = datetime.now().date()
        person.next_contact = datetime.now(timezone.utc) + timedelta(days=check_back_days) if check_back_days else None
        out = as_dict(person)
    reward = game.award("reached_out", note=str(person_id))
    bus.publish("people", {"id": person_id})
    return {"person": out, "reward": reward}


def due() -> list[dict]:
    """People you planned to check in with, due by tomorrow (for Home's Coming up)."""
    soon = datetime.now(timezone.utc) + timedelta(days=1)
    with session_scope() as s:
        rows = s.scalars(select(Person).where(Person.next_contact.isnot(None), Person.next_contact <= soon).order_by(Person.next_contact))
        return [as_dict(p) for p in rows]


def known_companies() -> dict[str, list[str]]:
    """company key -> names, for marking jobs where you know someone."""
    out: dict[str, list[str]] = {}
    for p in all_people():
        if p["company"]:
            out.setdefault(company_key(p["company"]), []).append(p["name"])
    return out


# ----- drafting a message -----


class Message(BaseModel):
    subject: LenientText = Field(default="", description="Short subject line (empty for a LinkedIn-style message)")
    body: LenientText = Field(default="", description="The message: 50-110 words, warm, specific, easy to say no to, signed with the sender's first name")


def _first(name: str) -> str:
    return (name or "").strip().split(" ")[0]


def template(ask: str, person: dict, job: dict | None, sender: str) -> dict:
    hi = f"Hi {_first(person['name'])},"
    me = _first(sender) or "[Your name]"
    role = f"the {job['title']} role at {job['company']}" if job else f"roles at {person['company'] or 'your company'}"
    bodies = {
        "referral": f"{hi}\n\nI hope you're doing well! I'm applying for {role} and it looks like a great fit for my background. Would you be comfortable "
                    f"referring me, or pointing me to the right person? No pressure at all if it's not a good time. I'm happy to send my resume and a "
                    f"couple of lines you could pass along.\n\nThanks so much,\n{me}",
        "intro": f"{hi}\n\nI hope things are good with you. I'm looking at {role} and would love to hear what it's really like there. Would you have 15 "
                 f"minutes for a quick call in the next week or two? Totally fine if not.\n\nThanks,\n{me}",
        "checkin": f"{hi}\n\nIt's been a while, and I wanted to say hello. How are things going for you? I'm in the middle of a job search myself, "
                   f"looking at {role.replace('the ', '', 1) if job else 'my next role'}. I'd love to catch up sometime.\n\nBest,\n{me}",
        "thanks": f"{hi}\n\nThank you so much for your help with {role}. It really meant a lot, whatever happens next. I'll let you know how it goes!"
                  f"\n\nThanks again,\n{me}",
    }  # fmt: skip
    subjects = {"referral": "Quick question about a role", "intro": "A quick question", "checkin": "Hello!", "thanks": "Thank you!"}
    return {"subject": subjects[ask], "body": bodies[ask]}


async def draft(provider: LLMProvider | None, person_id: int, ask: str, job_id: int | None = None) -> dict:
    ask = ask if ask in ASKS else "checkin"
    with session_scope() as s:
        person = s.get(Person, person_id)
        if person is None:
            raise ValueError("Not found")
        p = as_dict(person)
        job = s.get(Job, job_id) if job_id else None
        j = {"title": job.title, "company": job.company} if job else None
        profile = s.get(Profile, 1)
        sheet = ((profile.analysis or {}).get("sheet") or {}) if profile else {}
        sender = ((profile.contact or {}).get("name") if profile else "") or sheet.get("name") or ""
    if provider is None:
        return template(ask, p, j, sender) | {"ai": False}
    what = {"referral": "ask, gently, whether they'd refer them for the job (or point them to the right person)",
            "intro": "ask for a 15-minute chat about what it's like to work there",
            "checkin": "reconnect warmly and mention the search lightly, with no ask",
            "thanks": "thank them for their help"}[ask]  # fmt: skip
    result = await provider.complete_json(
        prompts.system("reach_out"),
        prompts.render("reach_out", what=what, person=f"{p['name']} ({p['how_label'].lower()}){', ' + p['role'] if p['role'] else ''}"
                       f"{' at ' + p['company'] if p['company'] else ''}", notes=p["notes"][:800] or "none",
                       job=f"{j['title']} at {j['company']}" if j else "none in particular", sender=sender or "the candidate",
                       background=(sheet.get("headline") or "")[:200] or "not given"),  # fmt: skip
        Message,
        max_tokens=700,
        quick=True,
    )
    data = result.model_dump()
    if not data["body"].strip():
        return template(ask, p, j, sender) | {"ai": False}
    return data | {"ai": True}
