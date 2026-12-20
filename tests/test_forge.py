import asyncio

from jobquest.db import session_scope
from jobquest.models import Job, Profile
from jobquest.services import forge

RESUME = """Jordan Lee
Systems Administrator, Acme Corp, 2021-2025
- Managed 300 Windows servers and Active Directory for 1,200 users
- Automated patching with PowerShell
Skills: PowerShell, Active Directory, VMware, Intune
B.S. Information Technology
"""


class Smith:
    model = "fake"

    async def complete_json(self, system, prompt, model, max_tokens=0, **kwargs):
        assert "Platform Engineer" in prompt and "{{" not in prompt
        return model.model_validate({
            "headline": "Windows infrastructure admin moving into platform work",
            "summary": "Ran 300 Windows servers and cut patch time by 80%.",  # 80% is invented
            "skills": ["PowerShell", "Kubernetes", "Active Directory"],  # Kubernetes isn't in the resume
            "experience": [{"title": "Systems Administrator", "company": "Acme Corp", "dates": "2021-2025",
                            "bullets": ["Managed 300 Windows servers for 1,200 users", "Automated patching with PowerShell"]}],
            "education": ["B.S. Information Technology"], "missing": ["Kubernetes"],
        })  # fmt: skip


def test_forge_checks_figures_and_skills(monkeypatch):
    monkeypatch.setattr(forge.forge_docx, "read_text_lines", lambda text: [])  # nothing line-shaped: the rebuild fallback
    with session_scope() as s:
        profile = s.get(Profile, 1) or Profile(id=1)
        profile.resume_text = RESUME
        s.merge(profile)
        job = Job(source="test", external_id="forge-1", url="https://x", title="Platform Engineer", company="Initech", dedupe_key="initech|forge", stage="ready")
        s.add(job)
        s.flush()
        job_id = job.id
    out = asyncio.run(forge.forge(Smith(), job_id))
    assert out["data"]["mode"] == "rebuilt" and out["data"]["skills"] == ["PowerShell", "Active Directory"]
    assert out["checks"]["dropped_skills"] == ["Kubernetes"]
    assert not out["checks"]["ok"] and "80%" in out["checks"]["figures"][0]["reason"]
    text = forge.as_text(out["data"], {"name": "Jordan Lee", "email": "j@example.com"})
    assert text.startswith("Jordan Lee") and "• Automated patching with PowerShell" in text
    blob = forge.resume_docx(out["data"], {"name": "Jordan Lee"})
    assert blob[:2] == b"PK" and len(blob) > 5000
    assert forge.get(job_id)["data"]["headline"].startswith("Windows")


def test_skill_check_understands_aliases_and_phrases():
    resume = "Skills: M365, Active Directory. Troubleshot Windows 11 laptops daily."
    data = {"skills": ["Microsoft 365", "Windows 11 troubleshooting", "Kubernetes", "Active Directory"]}
    checks = forge.check(data, resume)
    assert data["skills"] == ["Microsoft 365", "Windows 11 troubleshooting", "Active Directory"]
    assert checks["dropped_skills"] == ["Kubernetes"]


# ---------------------------------------------------------------- keeping the user's own format

import io  # noqa: E402

import docx  # noqa: E402

from jobquest import settings  # noqa: E402
from jobquest.services import forge_docx  # noqa: E402
from jobquest.services import resume as resume_mod  # noqa: E402

WORD_LINES = [
    ("Riley Example", None),
    ("Burlington, VT · 802-555-0142 · riley@example.com", None),
    ("Summary", "Heading 1"),
    ("Help desk technician who troubleshoots hardware and software issues and keeps users productive every day.", None),
    ("Experience", "Heading 1"),
    ("Help Desk Technician", None),
    ("June 2022 - Present", None),
    ("Resolve hardware, software and account tickets for staff across three offices each week.", "List Bullet"),
    ("Write how-to guides for common fixes and keep the knowledge base current.", "List Bullet"),
    ("Skills", "Heading 1"),
    ("Troubleshooting, Active Directory, Excel, Ticketing systems", None),
]


def _word_resume() -> bytes:
    d = docx.Document()
    for text, style in WORD_LINES:
        d.add_paragraph(text, style=style)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


class EditSmith:
    model = "fake"

    def __init__(self, numbers):
        self.n = numbers

    async def complete_json(self, system, prompt, model, max_tokens=0, **kwargs):
        assert "   <= " in prompt and "  - Riley Example" in prompt  # locked lines are shown, not offered
        return model.model_validate({
            "edits": [
                {"n": self.n["summary"], "text": "Help desk technician who troubleshoots hardware and software issues and documents fixes for users."},
                {"n": f"[{self.n['guides']}]", "text": "Write how-to guides for common fixes and track repeat issues in the knowledge base."},
                {"n": 0, "text": "Somebody Else"},
            ],
            "matched": ["Troubleshooting"], "missing": ["SQL"],
        })  # fmt: skip


def _job(external_id: str, title: str = "IT Analyst") -> int:
    with session_scope() as s:
        job = Job(source="test", external_id=external_id, url="https://x", title=title, company="Initech", dedupe_key=f"initech|{external_id}", stage="ready")
        s.add(job)
        s.flush()
        return job.id


def test_word_resume_is_tailored_in_place_and_changes_can_be_switched_off():
    raw = _word_resume()
    folder = forge.resume_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "Riley Example Resume.docx"
    path.write_bytes(raw)
    try:
        with session_scope() as s:
            profile = s.get(Profile, 1) or Profile(id=1)
            profile.resume_text = resume_mod.extract_text("r.docx", raw)
            profile.resume_filename = "Riley Example Resume.docx"
            s.merge(profile)
        numbers = {line.text: line.n for line in forge_docx.read_lines(raw) if line.text}
        summary_n, guides_n = numbers[WORD_LINES[3][0]], numbers[WORD_LINES[8][0]]
        job_id = _job("forge-inplace")
        out = asyncio.run(forge.forge(EditSmith({"summary": summary_n, "guides": guides_n}), job_id))
        assert out["data"]["mode"] == "inplace" and len(out["data"]["edits"]) == 2 and out["stale"] == ""
        assert [line["text"] for line in out["data"]["lines"]][0] == "Riley Example"

        made = docx.Document(io.BytesIO(forge.build_docx(out["data"], {})))
        texts = [p.text for p in made.paragraphs]
        assert texts[0] == "Riley Example" and texts[1].startswith("Burlington, VT")
        assert "documents fixes for users" in texts[3] and made.paragraphs[8].style.name == "List Bullet"
        assert "Somebody Else" not in texts

        off = forge.set_edit(job_id, summary_n, False)
        assert [e["on"] for e in off["data"]["edits"]] == [False, True]
        assert WORD_LINES[3][0] in forge.build_text(off["data"], {})

        path.write_bytes(raw + b"")  # same bytes: still fresh
        assert forge.get(job_id)["stale"] == ""

        # Their current resume came from a later text upload: the old Word file isn't theirs to edit any more.
        with session_scope() as s:
            s.get(Profile, 1).resume_filename = "pasted resume.txt"
        rebuilt = asyncio.run(forge.forge(Smith(), _job("forge-after-text", "Platform Engineer")))
        assert rebuilt["data"]["mode"] == "lines" and rebuilt["data"]["lines"][0]["text"] == "Riley Example"

        path.unlink()
        assert "Re-forge" in forge.get(job_id)["stale"]
    finally:
        path.unlink(missing_ok=True)


def test_rebuilt_resume_follows_the_original_layout_and_keeps_the_name():
    text = """RILEY EXAMPLE | riley@example.com | 802-555-0142
TECHNICAL SKILLS
Troubleshooting | Active Directory | Excel | Ticketing
WORK EXPERIENCE
Help Desk Technician, Northwind Clinic, June 2022 - Present
- Resolved hardware and software tickets for staff
- Wrote how-to guides for common fixes
VOLUNTEER EXPERIENCE
- Taught basic computer skills at the public library
EDUCATION
A.A.S. Information Technology, Champlain College
"""
    with session_scope() as s:
        profile = s.get(Profile, 1) or Profile(id=1)
        profile.resume_text = text
        profile.contact = {"name": "", "email": "", "phone": "", "location": "", "links": []}  # a saved header with a blank name
        s.merge(profile)
    settings.update({"applicant": {}})
    data = {
        "mode": "rebuilt", "layout": resume_mod.layout(text),
        "headline": "IT support moving into analysis", "summary": "Not in their format.",
        "skills": ["Excel", "Troubleshooting"],
        "experience": [{"title": "Help Desk Technician", "company": "Northwind Clinic", "dates": "June 2022 - Present",
                        "bullets": ["Resolved hardware and software tickets for staff", "Wrote how-to guides for common fixes"]}],
        "education": ["A.A.S. Information Technology, Champlain College"], "certifications": [],
    }  # fmt: skip
    try:
        contact = forge.contact_for_export()
    finally:
        with session_scope() as s:
            s.get(Profile, 1).contact = None  # don't leave a nameless letter header for other tests
    assert contact["name"] == "RILEY EXAMPLE" and contact["email"] == "riley@example.com"
    blocks = forge._blocks(data, contact)
    headings = [t for k, t in blocks if k == "heading"]
    assert headings == ["TECHNICAL SKILLS", "WORK EXPERIENCE", "VOLUNTEER EXPERIENCE", "EDUCATION"]  # their order, their words
    assert blocks[0] == ("name", "RILEY EXAMPLE")
    assert ("para", "Excel | Troubleshooting") in blocks  # their separator
    assert ("bullet", "Taught basic computer skills at the public library") in blocks  # kept as written
    assert not any(k == "para" and t == "Not in their format." for k, t in blocks)  # no summary section in theirs
    assert not any(k == "headline" for k, _ in blocks)  # no title line under their name either
    assert forge.as_text(data, contact).startswith("RILEY EXAMPLE")


def test_rewritten_titles_and_dates_are_flagged():
    resume = "Help Desk Technician, Northwind Clinic, June 2022 - Present\nB.S. Information Technology"
    data = {"experience": [{"title": "Senior IT Support Engineer", "company": "Northwind Clinic", "dates": "Jun 2022 – Present", "bullets": []}],
            "education": ["B.S. Information Technology"], "skills": []}  # fmt: skip
    checks = forge.check(data, resume)
    assert not checks["ok"]
    assert [f["statement"] for f in checks["facts"]] == ["Senior IT Support Engineer"]  # month spelling and dashes don't count


class StretchSmith(EditSmith):
    """Rewrites two lines, then (asked to double-check) admits one of them claims something new."""

    drop = False

    async def complete_json(self, system, prompt, model, max_tokens=0, **kwargs):
        if model is forge.EditChecks:
            assert "BEFORE:" in prompt and "AFTER:" in prompt
            return model.model_validate({"checks": [{"n": self.n["guides"], "adds_claim": True, "claim": "tracking repeat issues"},
                                                    {"n": self.n["summary"], "drops_claim": self.drop, "dropped": "keeping users productive"}]})  # fmt: skip
        return await super().complete_json(system, prompt, model, max_tokens)


def test_the_double_check_holds_back_a_line_that_claims_more():
    raw = _word_resume()
    path = forge.resume_dir() / "Riley Example Resume.docx"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    try:
        with session_scope() as s:
            profile = s.get(Profile, 1)
            profile.resume_text = resume_mod.extract_text("r.docx", raw)
            profile.resume_filename = "Riley Example Resume.docx"
        numbers = {line.text: line.n for line in forge_docx.read_lines(raw) if line.text}
        smith = StretchSmith({"summary": numbers[WORD_LINES[3][0]], "guides": numbers[WORD_LINES[8][0]]})
        out = asyncio.run(forge.forge(smith, _job("forge-double-check")))
        assert [e["n"] for e in out["data"]["edits"]] == [numbers[WORD_LINES[3][0]]]
        held = out["checks"]["rejected"]
        assert held[0]["n"] == numbers[WORD_LINES[8][0]] and "claims more than your original line (tracking repeat issues)" in held[0]["reason"]
    finally:
        path.unlink(missing_ok=True)


TEXT_RESUME = """RILEY EXAMPLE
Plattsburgh, NY | riley.example@example.com | (518) 555-0123

TECHNICAL SKILLS
Troubleshooting | Active Directory | Excel | Windows 11 | SQL basics

WORK EXPERIENCE
Help Desk Analyst, North Country Medical Group          January 2023 - Present
- Resolve about 35 tickets a week covering hardware, software, accounts and network access for 250 staff
- Built a weekly Excel report of ticket volume by category that the IT manager uses to plan staffing
IT Intern, SUNY Plattsburgh IT Services          May 2022 - December 2022
- Imaged and set up 120 lab computers before the fall semester

EDUCATION
B.S. Computer Science, SUNY Plattsburgh, 2022
"""


class LineSmith:
    model = "fake"

    async def complete_json(self, system, prompt, model, max_tokens=0, **kwargs):
        if model is forge.EditChecks:
            return model.model_validate({"checks": []})
        numbers = {line.text: line.n for line in forge_docx.read_text_lines(TEXT_RESUME)}
        report = numbers["- Built a weekly Excel report of ticket volume by category that the IT manager uses to plan staffing"]
        skills = numbers["Troubleshooting | Active Directory | Excel | Windows 11 | SQL basics"]
        return model.model_validate({"edits": [
            {"n": report, "text": "- Built a weekly Excel report analyzing ticket volume by category that the IT manager uses for staffing"},
            {"n": skills, "text": "Excel | SQL basics | Troubleshooting | Active Directory | Windows 11"},
        ], "matched": ["Excel"], "missing": ["Power BI"]})  # fmt: skip


def test_a_text_resume_is_tailored_line_by_line_and_nothing_goes_missing():
    with session_scope() as s:
        profile = s.get(Profile, 1)
        profile.resume_text, profile.resume_filename = TEXT_RESUME, "riley.pdf"
    job_id = _job("forge-lines")
    out = asyncio.run(forge.forge(LineSmith(), job_id))
    assert out["data"]["mode"] == "lines" and out["data"]["source"] == "riley.pdf" and out["stale"] == ""
    assert len(out["data"]["edits"]) == 2

    made = docx.Document(io.BytesIO(forge.build_docx(out["data"], {})))
    texts = [p.text for p in made.paragraphs]
    for kept in ("RILEY EXAMPLE", "WORK EXPERIENCE", "EDUCATION", "B.S. Computer Science, SUNY Plattsburgh, 2022",
                 "Imaged and set up 120 lab computers before the fall semester"):  # fmt: skip
        assert kept in texts  # every line of theirs is still there
    assert "Help Desk Analyst, North Country Medical Group\tJanuary 2023 - Present" in texts  # dates go to the right margin
    assert "IT Intern, SUNY Plattsburgh IT Services\tMay 2022 - December 2022" in texts
    assert "Excel | SQL basics | Troubleshooting | Active Directory | Windows 11" in texts
    bullet = next(p for p in made.paragraphs if p.text.startswith("Built a weekly Excel report analyzing"))
    assert bullet.style.name == "List Bullet"  # the typed "- " became a real bullet

    report = next(e for e in out["data"]["edits"] if e["before"].startswith("- Built a weekly"))
    off = forge.set_edit(job_id, report["n"], False)
    assert "- Built a weekly Excel report of ticket volume by category" in forge.build_text(off["data"], {})


def test_the_double_check_also_holds_back_a_line_that_leaves_something_out():
    raw = _word_resume()
    path = forge.resume_dir() / "Riley Example Resume.docx"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    try:
        with session_scope() as s:
            profile = s.get(Profile, 1)
            profile.resume_text = resume_mod.extract_text("r.docx", raw)
            profile.resume_filename = "Riley Example Resume.docx"
        numbers = {line.text: line.n for line in forge_docx.read_lines(raw) if line.text}
        smith = StretchSmith({"summary": numbers[WORD_LINES[3][0]], "guides": numbers[WORD_LINES[8][0]]})
        smith.drop = True
        out = asyncio.run(forge.forge(smith, _job("forge-dropped")))
        assert out["data"]["edits"] == []
        reasons = {r["n"]: r["reason"] for r in out["checks"]["rejected"]}
        assert reasons[numbers[WORD_LINES[3][0]]] == "it leaves out something your original line says (keeping users productive)"
    finally:
        path.unlink(missing_ok=True)
