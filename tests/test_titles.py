from jobquest.models import Job
from jobquest.services import prefilter, titles
from jobquest.services.prefilter import ProfileContext


def ctx(roles: list[str]) -> ProfileContext:
    return ProfileContext(target_roles=roles, skills=[], keywords=[], excluded=[], work_modes=["remote"], country="United States", locations=[],
                          willing_to_relocate=False, min_salary=None)  # fmt: skip


def test_every_name_belongs_to_one_family():
    seen: dict[frozenset[str], int] = {}
    for i, family in enumerate(titles.FAMILIES):
        assert len(family) >= 2, family
        for name in family:
            assert seen.setdefault(titles._key(name), i) == i, f"{name} is in two families"


def test_other_names_skip_what_they_already_typed():
    names = titles.other_names(["IT Support Specialist", "Help Desk Technician"])
    assert names["Service Desk Analyst"] == "IT Support Specialist"
    assert "Help Desk Technician" not in names and "IT Support Specialist" not in names
    assert titles.other_names(["Sr. Systems Administrator (Remote)"])["Sysadmin"] == "Sr. Systems Administrator (Remote)"
    assert titles.other_names(["Underwater Basket Weaver"]) == {}


def test_another_name_for_their_role_counts_almost_like_their_own():
    c = ctx(["IT Support Specialist"])
    assert c.title_fit("Help Desk Technician II") == (prefilter.OTHER_NAME_CREDIT, "IT Support Specialist")
    assert c.title_fit("Senior IT Support Specialist") == (1.0, None)
    assert c.title_fit("Staff Accountant")[0] == 0.0
    assert c.title_fit("Help Desk Manager")[0] < 0.6  # a step up shares words, not the job
    job = Job(source="test", external_id="titles-1", url="https://example.com/1", title="Service Desk Analyst", company="Acme",
              description="Support our staff with their laptops and accounts.", location="Remote", remote=True, dedupe_key="acme|service desk")  # fmt: skip
    result = prefilter.score(job, c)
    assert not result.rejected
    assert "Same job as IT Support Specialist, by another name" in result.notes


def test_other_names_only_fill_free_search_slots():
    one = ctx(["IT Support Specialist"]).search_terms({})
    assert one[:2] == ["IT Support Specialist", "IT Support Technician"]
    assert len(one) == prefilter.SEARCHES_WITH_OTHER_NAMES
    six = ["Systems Engineer", "Cloud Engineer", "DevOps Engineer", "Security Analyst", "Database Developer", "Network Engineer"]
    assert ctx(six).search_terms({}) == six  # a full list stays theirs
