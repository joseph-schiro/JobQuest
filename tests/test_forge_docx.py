"""The Forge edits the user's own Word resume in place: locked lines stay, formatting survives."""

import copy
import io

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from jobquest.services import forge_docx

RESUME_TEXT = """Jordan Example
Denver, CO · 303-555-0100 · jordan@example.com
Professional Summary
Skilled in troubleshooting desktop systems and supporting users in busy healthcare offices.
Experience
Support Engineer II
Adirondack Health, Saranac Lake, NY
March 2025 - Present
Resolve escalated hardware, software and networking tickets for 600 staff across two sites.
Maintain the knowledge base and document fixes for recurring problems.
Data work: Pulled ticket history into Excel and grouped it by category to find repeat issues.
Education
B.S. Computer Science, May 2023
Skills
Troubleshooting | Active Directory | Office 365 | Excel"""

SUMMARY = "Skilled in troubleshooting desktop systems and supporting users in busy healthcare offices."
TICKETS = "Resolve escalated hardware, software and networking tickets for 600 staff across two sites."
KB = "Maintain the knowledge base and document fixes for recurring problems."
DATA = "•	Data work: Pulled ticket history into Excel and grouped it by category to find repeat issues."
SKILLS = "Troubleshooting | Active Directory | Office 365 | Excel"


def make_resume() -> bytes:
    d = docx.Document()
    name = d.add_paragraph()
    r = name.add_run("Jordan Example")
    r.bold, r.font.size, r.font.color.rgb = True, Pt(22), RGBColor(0x1F, 0x4E, 0x79)
    d.add_paragraph("Denver, CO · 303-555-0100 · jordan@example.com")
    d.add_paragraph("Professional Summary", style="Heading 1")
    summary = d.add_paragraph()
    for part in ("Skilled in troubleshooting ", "desktop systems and supporting users "):  # Word often splits one look into several runs
        s1 = summary.add_run(part)
        s1.font.name, s1.font.size = "Georgia", Pt(11)
    summary.add_run("in busy healthcare offices.").italic = True
    d.add_paragraph("Experience", style="Heading 1")
    d.add_paragraph("Support Engineer II")
    d.add_paragraph("Adirondack Health, Saranac Lake, NY")
    d.add_paragraph("March 2025 - Present")
    d.add_paragraph(TICKETS, style="List Bullet")
    d.add_paragraph(KB, style="List Bullet")
    # A typed bullet in its own run, a tab, then a bold "Label:" and the words.
    data = d.add_paragraph()
    data.add_run("•")
    data.add_run("\t")
    data.add_run("Data work:").bold = True
    data.add_run(" Pulled ticket history into Excel and grouped it by category to find repeat issues.")
    d.add_paragraph("Education", style="Heading 1")
    d.add_paragraph("B.S. Computer Science, May 2023")
    d.add_paragraph("Skills", style="Heading 1")
    table = d.add_table(rows=1, cols=1)
    table.rows[0].cells[0].paragraphs[0].text = SKILLS
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def _line_numbers(data: bytes) -> dict[str, int]:
    return {line.text: line.n for line in forge_docx.read_lines(data) if line.text}


def test_only_summary_bullets_and_skills_are_editable():
    lines = {line.text: line for line in forge_docx.read_lines(make_resume()) if line.text}
    assert sorted(t for t, line in lines.items() if line.editable) == sorted([SUMMARY, TICKETS, KB, DATA, SKILLS])
    assert lines["Jordan Example"].why_locked == "your name"
    assert lines["Denver, CO · 303-555-0100 · jordan@example.com"].kind == "contact"
    assert lines["Support Engineer II"].why_locked == "heading or title"
    assert lines["Adirondack Health, Saranac Lake, NY"].why_locked == "company or location"
    assert lines["March 2025 - Present"].why_locked.startswith("dates")
    assert lines["B.S. Computer Science, May 2023"].why_locked.startswith("dates")
    assert lines[TICKETS].kind == "bullet" and lines[SKILLS].kind == "list"
    assert lines[DATA].label == "Data work:"
    outline = forge_docx.outline(forge_docx.read_lines(make_resume()))
    assert "  - Jordan Example" in outline and f"] {KB}   <= {forge_docx.word_limit(KB)} words" in outline


def test_edits_are_validated_then_applied_without_touching_formatting():
    data = make_resume()
    lines = forge_docx.read_lines(data)
    n = _line_numbers(data)
    edits = [
        {"n": n[SUMMARY], "text": "Support specialist who analyzes recurring desktop issues and documents fixes for healthcare offices."},
        {"n": n[KB], "text": "Track recurring problems in ticket data and document fixes in the knowledge base."},
        {"n": n["Jordan Example"], "text": "Someone Else"},  # locked: the name
        {"n": n[SKILLS], "text": "Excel"},  # far too short
        {"n": n[TICKETS], "text": "Resolved 1,200 escalated tickets a month for 600 staff, cutting wait times by 40% across two sites."},  # invented figures
    ]  # fmt: skip
    kept, rejected = forge_docx.validate(edits, lines, RESUME_TEXT)
    assert [e["n"] for e in kept] == sorted([n[SUMMARY], n[KB]]) and all(e["on"] for e in kept)
    assert {r["reason"] for r in rejected} == {"too different in length (it would shift your layout)", "it added a figure that isn't in your resume"}
    assert all(r["before"] != "Jordan Example" for r in rejected)  # a reach for a locked line isn't even shown

    out = docx.Document(io.BytesIO(forge_docx.apply(data, kept)))
    paragraphs = out.paragraphs
    assert paragraphs[0].text == "Jordan Example" and paragraphs[0].runs[0].bold and paragraphs[0].runs[0].font.size == Pt(22)
    summary = paragraphs[3]
    assert summary.text.startswith("Support specialist who analyzes")
    main = next(r for r in summary.runs if r.text)
    assert main.font.name == "Georgia" and main.font.size == Pt(11)  # the line's main run carries the new words
    bullet = next(p for p in paragraphs if p.text.startswith("Track recurring problems"))
    assert bullet.style.name == "List Bullet"
    assert out.tables[0].rows[0].cells[0].paragraphs[0].text == SKILLS
    # Switching an edit off puts the original line back.
    off = [dict(kept[0], on=False), kept[1]]
    assert SUMMARY in forge_docx.full_text(forge_docx.apply(data, off))


def test_bullet_symbol_and_bold_label_survive_a_rewrite():
    data = make_resume()
    lines = forge_docx.read_lines(data)
    n = _line_numbers(data)
    # The AI drops the bullet and rewrites the label; both come back as they were.
    edit = {"n": n[DATA], "text": "Analysis: Pulled ticket history into Excel and sorted it by category to spot repeat issues."}
    kept, rejected = forge_docx.validate([edit], lines, RESUME_TEXT)
    assert not rejected and kept[0]["after"] == "•\tData work: Pulled ticket history into Excel and sorted it by category to spot repeat issues."
    out = docx.Document(io.BytesIO(forge_docx.apply(data, kept)))
    p = next(p for p in out.paragraphs if "sorted it by category" in p.text)
    runs = [r for r in p.runs if r.text]
    assert [r.text for r in runs[:3]] == ["•", "\t", "Data work:"] and runs[2].bold
    assert runs[3].text == " Pulled ticket history into Excel and sorted it by category to spot repeat issues." and not runs[3].bold


def test_invented_tools_skills_and_overall_growth_are_refused():
    data = make_resume()
    lines = forge_docx.read_lines(data)
    n = _line_numbers(data)
    kept, rejected = forge_docx.validate(
        [
            {"n": n[KB], "text": "Maintain the knowledge base in Confluence and document fixes for recurring problems."},
            {"n": n[SKILLS], "text": "Excel | SQL | Troubleshooting | Active Directory"},
        ],
        lines,
        RESUME_TEXT,
        skill_ok=lambda s: s.lower() in RESUME_TEXT.lower(),
    )
    assert not kept
    reasons = {r["n"]: r["reason"] for r in rejected}
    assert "Confluence" in reasons[n[KB]]
    assert "SQL" in reasons[n[SKILLS]]

    # Each rewrite is within its own length limit, but together they'd push the page longer.
    longer = [
        {"n": n[SUMMARY], "text": SUMMARY.rstrip(".") + " and clinics alike."},  # +18 characters
        {"n": n[TICKETS], "text": TICKETS.rstrip(".") + " with careful notes."},  # +19
        {"n": n[KB], "text": KB.rstrip(".") + " for the team."},  # +14
    ]
    kept, rejected = forge_docx.validate(longer, lines, RESUME_TEXT)
    assert [r["n"] for r in rejected] == [n[TICKETS]] and rejected[0]["reason"] == "it would make your resume longer overall"
    total = sum(len(line.text) for line in lines)
    assert sum(len(e["after"]) - len(e["before"]) for e in kept) <= max(40, forge_docx.GROWTH_BUDGET * total)


def test_lines_with_links_or_fields_are_locked():
    d = docx.Document(io.BytesIO(make_resume()))
    bullet = next(p for p in d.paragraphs if p.text == KB)
    bullet._p.addnext(copy.deepcopy(bullet._p))  # a field-free copy right after it stays editable
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    bullet._p.append(field)
    out = io.BytesIO()
    d.save(out)
    lines = [line for line in forge_docx.read_lines(out.getvalue()) if line.text == KB]
    assert [line.editable for line in lines] == [False, True]
    assert "fields" in lines[0].why_locked


def test_overlap_tells_a_stale_word_file_apart():
    text = forge_docx.full_text(make_resume())
    assert forge_docx.overlap(RESUME_TEXT, text) > 0.95
    assert forge_docx.overlap("Barista with five years of latte art, inventory and cash handling.", text) < 0.2


def _labelled_skills() -> tuple[bytes, str]:
    d = docx.Document()
    d.add_paragraph("Jordan Example")
    d.add_paragraph("jordan@example.com")
    d.add_paragraph("Skills", style="Heading 1")
    p = d.add_paragraph()
    p.add_run("Technical:").bold = True
    p.add_run(" Troubleshooting, Active Directory, Excel, Office 365 (Word, Outlook), Networking basics")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue(), "Technical: Troubleshooting, Active Directory, Excel, Office 365 (Word, Outlook), Networking basics"


def test_a_reordered_skills_list_survives_the_ais_padding_but_not_lost_skills():
    data, original = _labelled_skills()
    lines = forge_docx.read_lines(data)
    line = next(x for x in lines if x.text == original)
    assert line.kind == "list" and line.label == "Technical:"
    on_resume = lambda s: s.lower() in original.lower()  # noqa: E731

    # Reordered, with invented detail on Excel and the label recapitalized: the detail goes, the order stays.
    padded = "technical: Excel (pivot tables, lookups), Office 365 (Word, Outlook), Troubleshooting, Active Directory, Networking basics"
    kept, rejected = forge_docx.validate([{"n": line.n, "text": padded}], lines, original, skill_ok=on_resume)
    assert not rejected
    assert kept[0]["after"] == "Technical: Excel, Office 365 (Word, Outlook), Troubleshooting, Active Directory, Networking basics"

    # Leaving skills out isn't tailoring.
    shorter = "Technical: Excel, Troubleshooting, Active Directory, Office 365 (Word, Outlook)"
    kept, rejected = forge_docx.validate([{"n": line.n, "text": shorter}], lines, original, skill_ok=on_resume)
    assert not kept and rejected[0]["reason"] == "it dropped skills this line lists (Networking basics)"

    out = docx.Document(io.BytesIO(forge_docx.apply(data, forge_docx.validate([{"n": line.n, "text": padded}], lines, original, skill_ok=on_resume)[0])))
    runs = [r for r in out.paragraphs[3].runs if r.text]
    assert runs[0].text == "Technical:" and runs[0].bold and runs[1].text.startswith(" Excel, Office 365") and not runs[1].bold


def test_list_items_respect_brackets():
    assert forge_docx._list_items("Excel (pivot tables, lookups) | SQL, Python") == ["Excel (pivot tables, lookups)", "SQL", "Python"]
    assert forge_docx._separator("Office 365 (Word, Excel) | SQL") == " | "


def test_copying_the_postings_duties_into_a_line_is_refused():
    data = make_resume()
    lines = forge_docx.read_lines(data)
    n = _line_numbers(data)
    job = "Junior Data Analyst. Document data definitions and reporting processes. Spot trends and root causes in operational data."
    copied = {"n": n[KB], "text": "Maintain the knowledge base on data definitions and reporting processes."}
    vocabulary = {"n": n[TICKETS], "text": "Resolve escalated hardware, software and networking tickets, finding root causes for 600 staff across two sites."}
    kept, rejected = forge_docx.validate([copied, vocabulary], lines, RESUME_TEXT, job_text=job)
    assert [e["n"] for e in kept] == [n[TICKETS]]  # borrowing one phrase of the job's vocabulary is fine
    assert rejected[0]["n"] == n[KB] and "copies the job posting's duties" in rejected[0]["reason"] and "data definitions" in rejected[0]["reason"]


def test_a_rewrite_labelled_with_the_wrong_line_goes_to_the_line_it_rewords():
    data = make_resume()
    lines = forge_docx.read_lines(data)
    n = _line_numbers(data)
    shifted = [
        {"n": n[TICKETS], "text": "Keep the knowledge base current and document fixes for recurring problems."},  # rewords KB, labelled TICKETS
        {"n": n[SUMMARY], "text": "Skilled in troubleshooting desktop systems and supporting staff in busy healthcare offices.   <= 16 words"},
    ]
    kept, rejected = forge_docx.validate(shifted, lines, RESUME_TEXT)
    assert not rejected
    assert {e["n"]: e["after"] for e in kept} == {
        n[KB]: "Keep the knowledge base current and document fixes for recurring problems.",
        n[SUMMARY]: "Skilled in troubleshooting desktop systems and supporting staff in busy healthcare offices.",  # the echoed limit is dropped
    }


def test_a_skills_line_keeps_exactly_its_own_skills():
    data, original = _labelled_skills()
    lines = forge_docx.read_lines(data)
    line = next(x for x in lines if x.text == original)
    resume = original + "\nTools: SQL, Power BI"
    on_resume = lambda s: forge_docx._listed(s, resume)  # noqa: E731
    swapped = "Technical: SQL, Active Directory, Excel, Office 365 (Word, Outlook), Networking basics"  # Troubleshooting out, SQL in
    _, rejected = forge_docx.validate([{"n": line.n, "text": swapped}], lines, resume, skill_ok=on_resume)
    assert rejected[0]["reason"] == "it dropped skills this line lists (Troubleshooting)"
    moved = original.replace("Networking basics", "Networking basics, SQL")
    _, rejected = forge_docx.validate([{"n": line.n, "text": moved}], lines, resume, skill_ok=on_resume)
    assert rejected[0]["reason"] == "it moved skills in from elsewhere (SQL)"
    respelled = "Technical: M365 (Word, Outlook), Excel, Troubleshooting, Active Directory, Networking basics"
    kept, rejected = forge_docx.validate([{"n": line.n, "text": respelled}], lines, resume + " M365", skill_ok=on_resume)
    assert not rejected and kept[0]["after"].startswith("Technical: M365 (Word, Outlook), Excel")


def test_a_rewrite_cant_lose_the_lines_figures():
    data = make_resume()
    lines = forge_docx.read_lines(data)
    n = _line_numbers(data)
    weaker = {"n": n[TICKETS], "text": "Resolve escalated hardware, software and networking tickets for staff across both hospital sites."}
    _, rejected = forge_docx.validate([weaker], lines, RESUME_TEXT)
    assert rejected[0]["reason"].startswith("it dropped 600 from the line")


def test_cosmetic_rewrites_are_skipped_and_endings_follow_the_original():
    data = make_resume()
    lines = forge_docx.read_lines(data)
    n = _line_numbers(data)
    edits = [
        {"n": n[KB], "text": "Maintain knowledge base and documented fixes for recurring problems."},  # articles and tense only
        {"n": n[TICKETS], "text": "Resolve escalated hardware, software and network tickets for 600 clinical staff across two sites"},  # no period
    ]
    kept, rejected = forge_docx.validate(edits, lines, RESUME_TEXT + " clinical")
    assert not rejected and [e["n"] for e in kept] == [n[TICKETS]]
    assert kept[0]["after"].endswith("two sites.")  # the original line ended with a period, so the rewrite does too


def test_pdf_text_quirks_ligatures_lost_bullets_and_employer_lines():
    from jobquest.services import resume

    pdf_text = "\n".join([
        "Casey Example",
        "Albany, NY · casey@example.com · (518) 555-0199",
        "EXPERIENCE",
        "IT Support Analyst February 2022 – Present",
        "Hudson Valley Community Services, Albany, NY",
        "Resolve 30+ tickets a week for 300 staﬀ in four",  # a wrapped line, with a PDF ligature
        "oﬃces",
        "Kept the hardware inventory accurate across 400 public computers",  # its bullet symbol was lost
        "SKILLS",
        "Troubleshooting, Microsoft 365, Excel, Intune, Active Directory",
    ])
    lines = {line.text: line for line in forge_docx.read_text_lines(pdf_text)}
    assert lines["Hudson Valley Community Services, Albany, NY"].kind == "meta"
    assert lines["Resolve 30+ tickets a week for 300 staff in four offices"].kind == "bullet"
    assert lines["Kept the hardware inventory accurate across 400 public computers"].editable
    assert resume.section_heading("Hudson Valley Community Services, Albany, NY") is None
    assert resume.section_heading("Community Service") == ("extra", [])
    assert "staff" in resume.extract_text("r.txt", ("Experience in IT support. " * 10 + "staﬀ").encode())
