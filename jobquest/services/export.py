"""A copy of everything someone keeps in JobQuest, as one zip they can take with them.

Readable files (JSON and plain text), not a database: their resume details, the jobs they saved and
applied to with dates and notes, cover letters, the journal, the people they know, and their resume file.
On a shared host this is how someone takes their things with them.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import datetime, timezone

from sqlalchemy import or_, select

from ..db import session_scope
from ..models import CoverLetter, Job, Profile
from . import forge, journal, people, tracker

README = """Your JobQuest data, as of {when}.

profile.json        what JobQuest read from your resume, your search preferences and contact details
applications.json   the jobs you saved, applied to or closed, with their dates, notes and offers
cover_letters/      every cover letter, as plain text
journal/            your journal entries, one file per day
people.json         the people you know at companies
resume/             the resume file you uploaded

Nothing here is shared with anyone. Keep it somewhere safe: it's personal.
"""


def _safe(name: str) -> str:
    """A file name every system can unzip (no <>:\"/\\|?* or control characters)."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", name).strip(" .-")[:80] or "file"


def _dump(obj: object) -> str:
    return json.dumps(obj, indent=2, default=str, ensure_ascii=False)


def build() -> bytes:
    """The zip, for whoever the current request is for (db.tenant())."""
    out = io.BytesIO()
    now = datetime.now(timezone.utc)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", README.format(when=now.strftime("%B %d, %Y")))
        with session_scope() as s:
            p = s.get(Profile, 1)
            if p is not None:
                z.writestr("profile.json", _dump({
                    "resume_file": p.resume_filename, "analysis": p.analysis, "preferences": p.preferences, "contact": p.contact,
                }))  # fmt: skip
            jobs = s.scalars(select(Job).where(or_(Job.user_status.is_not(None), Job.notes.is_not(None))).order_by(Job.found_at)).all()
            events: dict[int, list] = {}
            for e in s.scalars(select(tracker.JobEvent).where(tracker.JobEvent.job_id.in_([j.id for j in jobs]))).all():
                events.setdefault(e.job_id, []).append(tracker.as_dict(e))
            z.writestr("applications.json", _dump([{
                "title": j.title, "company": j.company, "location": j.location, "url": j.apply_url or j.url, "status": j.user_status,
                "applied_at": j.applied_at, "close_reason": j.close_reason, "fit": j.match_score, "notes": j.notes, "offer": j.offer,
                "dates": events.get(j.id, []),
            } for j in jobs]))  # fmt: skip
            rows = s.execute(select(CoverLetter, Job.company).join(Job, Job.id == CoverLetter.job_id, isouter=True).order_by(CoverLetter.id)).all()
            for letter, company in rows:
                name = _safe(f"{company or 'job'}-{letter.id}")
                if letter.content:
                    z.writestr(f"cover_letters/{name}.txt", letter.content)
            for entry in s.scalars(select(journal.JournalEntry).order_by(journal.JournalEntry.id)).all():
                e = journal.as_dict(entry)
                z.writestr(f"journal/{e.get('day', entry.id)}-{entry.id}.txt", (f"{e['prompt']}\n\n" if e.get("prompt") else "") + (e.get("text") or ""))
            z.writestr("people.json", _dump([people.as_dict(x) for x in s.scalars(select(people.Person)).all()]))
        folder = forge.resume_dir()
        if folder.is_dir():
            for f in folder.iterdir():
                if f.is_file() and f.stat().st_size < 25_000_000:
                    z.write(f, f"resume/{f.name}")
    return out.getvalue()
