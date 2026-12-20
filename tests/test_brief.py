import asyncio
import json

from jobquest.models import Job
from jobquest.services import brief

POSTING = """Acme Robotics builds warehouse robots that help small businesses ship faster every single day.

What you'll do
Keep 400 Windows laptops patched and healthy
Run the help desk queue: triage, fix, and document tickets
Automate onboarding with PowerShell

Requirements:
3+ years of experience in IT support
Strong Windows 10/11 and Active Directory knowledge
CompTIA A+ or equivalent experience

Nice to have
Experience with Intune
Scripting in Python

Benefits
Health, dental and vision
401(k) with 4% match

About us
We are a fun team. This line should not be a requirement.

Pay: $65,000 - $80,000 per year. This is a hybrid role in Denver, CO. Full-time, Monday-Friday.
A bachelor's degree or equivalent experience is preferred. Must be at least 18 years of age.
"""


def _job(**kw) -> Job:
    base = dict(source="test", external_id="1", url="https://x", title="IT Support Specialist", company="Acme",
                description=POSTING, location="Denver, CO", remote=None)  # fmt: skip
    return Job(**(base | kw))


def test_rule_brief_reads_sections_and_facts():
    b = brief.rule_brief(_job())
    assert b["source"] == "rules"
    assert b["pay"]["min"] == 65000 and b["pay"]["max"] == 80000 and b["pay"]["period"] == "year"
    assert b["work_mode"] == "hybrid"
    assert b["schedule"].startswith("Full-time")
    assert b["experience"].startswith("3+ years")
    assert b["education"] == "Bachelor's degree (or equivalent experience)"
    assert "Strong Windows 10/11 and Active Directory knowledge" in b["must_have"]
    assert "Experience with Intune" in b["nice_to_have"]
    assert any("PowerShell" in r for r in b["responsibilities"])
    assert any("401(k)" in x for x in b["benefits"])
    assert not any("fun team" in x for x in b["must_have"] + b["benefits"])
    assert {"PowerShell", "Active Directory", "Intune", "Python"} <= set(b["tools"])
    assert b["summary"].startswith("Acme Robotics builds")


def test_hourly_pay_and_structured_salary():
    hourly = brief.rule_brief(_job(description="Great job. Pays $22 - $26/hr for weekend shifts."))
    assert hourly["pay"] == {"min": 22.0, "max": 26.0, "currency": "USD", "period": "hour", "text": "$22 - $26/hr for weekend shifts"}
    board = brief.rule_brief(_job(salary_min=90000, salary_max=110000))
    assert board["pay"]["min"] == 90000 and board["pay"]["max"] == 110000


def test_age_is_not_experience():
    b = brief.rule_brief(_job(description="You must be 21 years of age or older. Bring a smile."))
    assert b["experience"] == ""


def test_requirement_checks_use_the_character_sheet():
    analysis = {"sheet": {"skills": [{"name": "Active Directory"}, {"name": "PowerShell"}], "perks": [{"name": "CompTIA A+"}]}}
    checks = brief.check_requirements(
        ["Strong Active Directory knowledge", "CompTIA A+ or equivalent", "Experience with Intune MDM", "Kind heart"],
        analysis,
        gaps=["Intune MDM experience"],
    )
    assert [c["status"] for c in checks] == ["have", "have", "gap", "unknown"]
    assert checks[0]["skill"] == "Active Directory"


def test_brief_is_cached_and_glance_is_small():
    job = _job()
    first = brief.brief_for(job)
    assert job.brief is first and first["rules_v"] == brief.RULES_VERSION
    g = brief.glance(first)
    assert len(g["must_have"]) <= 3 and g["work_mode"] == "hybrid"


class FakeProvider:
    model = "fake"

    async def complete_json(self, system, prompt, model, max_tokens=0, **kwargs):
        assert "IT Support Specialist" in prompt
        return model.model_validate(json.loads(json.dumps({
            "summary": "Keeps an office's laptops running.", "pay": {"min": "60,000", "max": None},
            "work_mode": "hybrid", "must_have": ["3+ years IT support"], "tools": ["Intune"],
        })))  # fmt: skip


def test_ai_brief_prefers_board_salary():
    b = asyncio.run(brief.ai_brief(FakeProvider(), _job(salary_min=70000, salary_max=85000)))
    assert b["source"] == "ai" and b["model"] == "fake"
    assert b["pay"]["min"] == 70000 and b["pay"]["max"] == 85000
    assert b["must_have"] == ["3+ years IT support"]
