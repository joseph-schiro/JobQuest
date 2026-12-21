import io
from datetime import date

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from sqlalchemy import create_engine

from jobquest.db import add_missing_columns, session_scope
from jobquest.llm.base import LLMProvider
from jobquest.models import Job, Profile, XPEvent
from jobquest.schemas import CoverLetterDraft, FactCheck, LetterOptions, UnsupportedClaim
from jobquest.services import letters
from jobquest.services.docx_export import cover_letter_docx, letter_filename
from jobquest.services.resume import extract_contact

RESUME = """Alex Rivera
Knoxville, TN | alex.rivera@example.com | (555) 010-2233 | linkedin.com/in/alex-rivera
SUMMARY
IT professional with ~5 years in systems administration and endpoint management.
- Managed ~2,000 endpoints with SCCM/MECM and migrated device management to Microsoft Intune.
- Automated onboarding with PowerShell, reducing ticket time by 60%.
"""
POSTING = "We need an Intune engineer to support 40 sites. 3+ years required."


def make_ctx(**overrides) -> letters._Context:
    values = dict(
        job_id=1, title="Intune Engineer", company="Acme Corp", location="Remote", posting=POSTING, resume=RESUME,
        preferences="", fit_notes="", known_gaps="", signature="Alex Rivera", tone="warm", length="standard",
        instructions="",
    )  # fmt: skip
    values.update(overrides)
    return letters._Context(**values)


def test_number_check_flags_only_invented_figures():
    letter = (
        "I managed 2,000 endpoints. I cut costs by 35%. I have 10 years of experience. "
        "Supporting your 40 sites appeals to me. I reduced ticket time by 60%."
    )
    flagged = " | ".join(i.statement for i in letters.number_issues(letter, RESUME + POSTING))
    assert "35%" in flagged and "10 years" in flagged
    assert "2,000" not in flagged and "40 sites" not in flagged and "60%" not in flagged


def test_users_own_notes_count_as_facts():
    ctx = make_ctx(instructions="Mention that I finish my B.S. in May 2027")
    assert letters.number_issues("I finish my degree in May 2027.", ctx.fact_sources) == []
    assert letters.number_issues("I finish my degree in May 2027.", make_ctx().fact_sources)


def test_render_text_cleans_up_model_output():
    draft = CoverLetterDraft(
        greeting="Dear [Hiring Manager],",
        paragraphs=["Dear Hiring Team,", "**I led** the Intune migration at [Company].\n\nSecond paragraph.", "Sincerely,\nAlex Rivera"],
        closing="Thank you for your time and consideration.",
    )  # fmt: skip
    text = letters.render_text(draft, make_ctx())
    assert text.startswith("Dear Hiring Team,\n\nI led the Intune migration at Acme.")
    assert "**" not in text and "[" not in text and text.count("Dear") == 1
    assert "Thank you for your time and consideration." in text
    assert text.endswith("Sincerely,\nAlex Rivera")


def test_sign_off_never_repeats_the_name():
    # Real gemma4 output: the closing came back as "Sincerely, Alex Rivera".
    for closing, expected in [("Sincerely, Alex Rivera", "Sincerely,"), ("best regards,", "Best regards,"), ("", "Sincerely,")]:
        draft = CoverLetterDraft(paragraphs=["A body paragraph."], closing=closing)
        text = letters.render_text(draft, make_ctx())
        assert text.endswith(f"\n\n{expected}\nAlex Rivera"), text
        assert text.count("Alex Rivera") == 1


def test_greeting_drops_legal_suffixes():
    draft = CoverLetterDraft(greeting="Dear CACI International Inc Hiring Team,", paragraphs=["Body."])
    text = letters.render_text(draft, make_ctx(company="CACI International Inc"))
    assert text.startswith("Dear CACI International Hiring Team,")
    fallback = letters.render_text(CoverLetterDraft(greeting="", paragraphs=["Body."]), make_ctx(company="Rapinno Tech, LLC"))
    assert fallback.startswith("Dear Rapinno Tech Hiring Team,")


def test_local_models_are_asked_for_longer_letters():
    assert "about 390 words" in letters._draft_prompt(make_ctx(), "ollama")
    assert "about 300 words" in letters._draft_prompt(make_ctx(), "claude")


def test_fact_checker_quotes_must_exist_in_the_letter():
    letter = "I migrated 2,000 endpoints to Intune. I automate everything with PowerShell."
    assert letters._locate("I hold a PMP certification", letter) is None
    assert letters._locate("I migrated 2,000 endpoints to Intune", letter) == "I migrated 2,000 endpoints to Intune"


def test_docx_export_has_header_and_left_aligned_body():
    contact = {"name": "Alex Rivera", "email": "a@example.com", "phone": "555-0100", "location": "Knoxville, TN", "links": []}
    data = cover_letter_docx(
        "Dear Acme Hiring Team,\n\nBody one.\n\nSincerely,\nAlex Rivera", contact, "Acme Corp", today=date(2026, 12, 8)
    )
    document = docx.Document(io.BytesIO(data))
    texts = [p.text for p in document.paragraphs]
    assert texts[0] == "Alex Rivera" and document.paragraphs[0].runs[0].bold
    assert "a@example.com" in texts[1]
    assert "December 8, 2026" in texts and "Body one." in texts
    assert all(p.alignment in (None, WD_ALIGN_PARAGRAPH.LEFT) for p in document.paragraphs)
    name = letter_filename('Acme: "Corp"', "Sys/Admin")
    assert name.endswith(".docx") and not any(c in name for c in '<>:"/\\|?*')


def test_contact_details_come_from_the_resume_header():
    contact = extract_contact(RESUME)
    assert contact["name"] == "Alex Rivera"
    assert contact["email"] == "alex.rivera@example.com"
    assert "010-2233" in contact["phone"]
    assert contact["links"] == ["linkedin.com/in/alex-rivera"]


def test_migration_adds_new_columns_to_old_databases(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE profile (id INTEGER PRIMARY KEY, resume_text TEXT)")
    assert add_missing_columns(engine) == ["profile.contact"]
    assert add_missing_columns(engine) == []  # idempotent
    with engine.connect() as conn:
        assert "contact" in {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(profile)")}


class ScriptedProvider(LLMProvider):
    """Plays back canned AI replies so the whole pipeline can be tested without a model."""

    name, model = "fake", "scripted"

    def __init__(self, drafts: list[CoverLetterDraft], checks: list[FactCheck]) -> None:
        self.drafts, self.checks, self.calls = drafts, checks, []

    async def complete(self, system, prompt, **kwargs):  # type: ignore[no-untyped-def]
        raise NotImplementedError

    async def health(self):  # type: ignore[no-untyped-def]
        return True, "fake"

    async def complete_json(self, system, prompt, model, **kwargs):  # type: ignore[no-untyped-def]
        self.calls.append(model.__name__)
        return self.drafts.pop(0) if model is CoverLetterDraft else self.checks.pop(0)


def _seed_job() -> int:
    with session_scope() as s:
        profile = s.get(Profile, 1)
        if profile is None:
            profile = Profile(id=1)
            s.add(profile)
        profile.resume_text = RESUME
        profile.analysis = {"sheet": {"name": "Alex Rivera", "location": "Knoxville, TN"}}
        profile.preferences = {"work_modes": ["remote"]}
        job = Job(
            source="test", external_id=f"letter-{date.today()}-{id(profile)}", url="https://example.com/job",
            title="Intune Engineer", company="Acme Corp", description=POSTING, dedupe_key="acme|intune",
            match_detail={"why_fits": ["Led an Intune migration"], "gaps": ["Ansible"]},
        )  # fmt: skip
        s.add(job)
        s.flush()
        return job.id


async def test_generation_catches_and_fixes_invented_claims():
    job_id = _seed_job()
    provider = ScriptedProvider(
        drafts=[
            CoverLetterDraft(
                greeting="Dear Acme Corp Hiring Team,",
                paragraphs=[
                    "I'm applying for the Intune Engineer role because endpoint management is the core of my work. "
                    "I managed 2,000 endpoints and cut costs by 35%.",
                    "I also hold a PMP certification, and I automated user onboarding with PowerShell, which reduced "
                    "ticket time by 60%. I would bring the same hands-on approach to your team and your fleet, starting "
                    "with a careful look at how you manage devices today.",
                ],
                gaps=["Ansible"],
            ),
            CoverLetterDraft(
                greeting="Dear Acme Corp Hiring Team,",
                paragraphs=[
                    "I'm applying for the Intune Engineer role because endpoint management is the core of my work. "
                    "I managed 2,000 endpoints with SCCM and moved them to Intune.",
                    "I automated user onboarding with PowerShell, which reduced ticket time by 60%.",
                ],
            ),
        ],  # fmt: skip
        checks=[
            FactCheck(unsupported=[UnsupportedClaim(statement="I also hold a PMP certification", reason="No PMP")]),
            FactCheck(verdict="Everything is supported."),
        ],
    )
    letter_id = letters.create(job_id, LetterOptions(tone="warm"))
    await letters.generate(letter_id, provider=provider)

    letter = letters.get(letter_id)
    assert letter["status"] == "ready", letter["error"]
    assert "35%" not in letter["content"] and "PMP" not in letter["content"]
    assert letter["content"].startswith("Dear Acme Hiring Team,")
    assert letter["content"].endswith("Sincerely,\nAlex Rivera")
    assert letter["fact_check"]["fixed"] == 2  # the invented 35% and the PMP claim
    assert letter["fact_check"]["issues"] == []
    assert letter["gaps"] == ["Ansible"]
    assert provider.calls == ["CoverLetterDraft", "FactCheck", "CoverLetterDraft", "FactCheck"]
    with session_scope() as s:
        assert s.query(XPEvent).filter_by(kind="letter_written", job_id=job_id).count() == 1

    edited = letters.save_content(letter_id, letter["content"] + "\n\nP.S. Added by hand.")
    assert edited["edited"] and edited["fact_check"]["stale"]


async def test_near_empty_drafts_are_retried_then_reported():
    one_liner = CoverLetterDraft(paragraphs=["I'd like this job."])
    provider = ScriptedProvider(drafts=[one_liner, one_liner], checks=[])
    letter_id = letters.create(_seed_job(), LetterOptions())
    await letters.generate(letter_id, provider=provider)
    letter = letters.get(letter_id)
    assert provider.calls == ["CoverLetterDraft", "CoverLetterDraft"]
    assert letter["status"] == "error" and "almost empty" in letter["error"]


async def test_generation_without_ai_fails_with_a_clear_message():
    from jobquest import settings

    settings.update({"llm_provider": "ollama", "ollama_model": ""})  # no AI, whatever other tests left behind
    letter_id = letters.create(_seed_job(), LetterOptions())
    await letters.generate(letter_id)  # the test settings have no AI configured
    letter = letters.get(letter_id)
    assert letter["status"] == "error" and "AI provider" in letter["error"]
