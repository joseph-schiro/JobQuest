"""JobQuest with the AI off: the resume is read in code, searches start from real titles, and jobs are judged by rules."""

import asyncio

from jobquest import llm, settings
from jobquest.services import plain_read
from jobquest.services import profile as profile_service

RESUME = """Jordan Baker
Columbus, OH | jordan.baker@example.com | (555) 010-7788

SUMMARY
Help desk technician moving into systems administration.

EXPERIENCE
Systems Administrator — Brightline Logistics, Columbus, OH | Feb 2022 – Present
- Led the move of 120 laptops to Intune, cutting setup time by 40%.
- Wrote 30 knowledge-base articles and trained two new technicians.
Help Desk Technician — Acme Health, Columbus, OH | Jun 2019 – Jan 2022
- Tier 1 support for 300 users: Active Directory, printers, Microsoft 365.

SKILLS
PowerShell, Active Directory, Intune, Microsoft 365, ServiceNow

CERTIFICATIONS
CompTIA A+, CompTIA Network+

EDUCATION
A.S. Computer Networking — Columbus State Community College
"""


def test_the_off_switch_wins_over_a_configured_model():
    try:
        settings.update({"llm_provider": "none", "ollama_model": "gemma4:e4b"})
        assert llm.get_provider() is None and llm.get_provider("background") is None
    finally:
        settings.update({"llm_provider": "ollama", "ollama_model": ""})


def test_the_resume_is_read_in_code():
    sheet, research = plain_read.read(RESUME)
    assert sheet.name == "Jordan Baker" and sheet.location == "Columbus, OH"
    assert [r.title for r in research.roles] == ["Systems Administrator", "Help Desk Technician"]
    assert {"PowerShell", "Intune", "ServiceNow"} <= {s.name for s in sheet.skills}
    assert {p.name for p in sheet.perks} >= {"CompTIA A+", "CompTIA Network+"}
    assert sheet.education.startswith("A.S. Computer Networking")
    assert 6 <= sheet.years_experience <= 8 and sheet.seniority == "mid"
    assert sheet.character_class == "Infrastructure Artificer"
    leadership = next(a for a in sheet.attributes if a.name == "Leadership")
    assert "1 lines" in leadership.blurb or "lines about leading" in leadership.blurb


def test_setup_finishes_without_an_ai_and_fills_in_preferences():
    try:
        settings.update({"llm_provider": "none"})
        profile_service.save_resume("jordan.txt", RESUME)
        asyncio.run(profile_service._run_analysis())
        profile = profile_service.get_or_create()
        assert profile.analysis_status == "done" and profile.analysis["provider"] == "rules"
        prefs = profile_service.default_preferences()
        assert prefs.target_roles[:2] == ["Systems Administrator", "Help Desk Technician"]
        assert "PowerShell" in prefs.keywords
    finally:
        settings.update({"llm_provider": "ollama"})


def test_rule_scores_sit_on_the_ai_scale():
    from jobquest.services.matching import AI_GOOD_FIT, RULES_GOOD_FIT, rules_fit

    assert rules_fit(RULES_GOOD_FIT) == AI_GOOD_FIT and rules_fit(100) == 100 and rules_fit(0) == 0
    assert rules_fit(1000) == 100 and rules_fit(-5) == 0
    scores = [rules_fit(p) for p in range(0, 101, 5)]
    assert scores == sorted(scores)


def test_without_an_ai_jobs_are_judged_by_the_rules():
    from jobquest.db import session_scope
    from jobquest.models import Job
    from jobquest.services.scanner import scanner

    def add(n: int, **extra) -> int:
        fields = dict(source="remotive", external_id=f"rules-{n}", url=f"https://example.com/{n}", title="Systems Administrator",
                      company="Example Co", description="Windows Server, PowerShell and Intune.", dedupe_key=f"rules-{n}",
                      stage="queued_match") | extra  # fmt: skip
        with session_scope() as s:
            job = Job(**fields)
            s.add(job)
            s.flush()
            return job.id

    try:
        settings.update({"llm_provider": "none", "min_match": 65})
        good, weak = add(1, prefilter_score=62, prefilter_notes=["Title matches"]), add(2, prefilter_score=55)
        mine = add(3, source="manual", prefilter_score=1000, prefilter_notes=["Added by you"])
        for job_id in (good, weak, mine):
            asyncio.run(scanner._process(job_id))
        with session_scope() as s:
            jobs = {j.id: (j.stage, j.match_score, j.match_detail) for j in s.query(Job).filter(Job.id.in_([good, weak, mine]))}
        assert jobs[good][:2] == ("queued_legit", 67) and jobs[good][2]["rules_score"] == 62 and jobs[good][2]["rule_only"]
        assert jobs[weak][:2] == ("match_low", 60)
        # a job they added themselves always gets checked, with a real rules score rather than its place in line
        assert jobs[mine][0] == "queued_legit" and 0 <= jobs[mine][1] <= 100 and jobs[mine][2]["rules_score"] <= 100
    finally:
        settings.update({"llm_provider": "ollama"})
