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


def test_a_name_counts_only_when_it_is_the_job():
    c = ctx(["DevOps Engineer", "Registered Nurse", "Database Administrator", "IT Support Specialist", "Data Analyst", "Technical Writer"])
    for title in ["SRE Manager", "RN Supervisor", "DBA Manager", "IT Technician Supervisor", "Financial Reporting Analyst",
                  "Clinical Documentation Specialist", "Pharmacy Technician"]:  # fmt: skip
        assert c.title_fit(title)[1] is None, title
    assert ctx(["DevOps Engineer"]).title_fit("Senior SRE, Managed Gateways") == (prefilter.OTHER_NAME_CREDIT, "DevOps Engineer")
    assert ctx(["IT Support Specialist"]).title_fit("IT Desktop Support Technician - Remote")[1] == "IT Support Specialist"
    assert ctx(["Security Analyst"]).title_fit("Tier 2 SOC Analyst")[1] == "Security Analyst"


def test_another_name_is_their_own_line_of_work():
    job = Job(source="test", external_id="titles-2", url="https://example.com/2", title="Registered Nurse - ICU", company="Mercy",
              description="Care for patients in the ICU.", location="Remote", remote=True, dedupe_key="mercy|rn")  # fmt: skip
    result = prefilter.score(job, ctx(["RN"]))
    assert "Same job as RN, by another name" in result.notes
    assert not any("different line of work" in n for n in result.notes)


def test_everything_feeds_keep_other_names_only_whole():
    from jobquest.sources.base import SearchQuery

    q = SearchQuery(terms=["IT Support Specialist"], keywords=[], remote_ok=True, onsite_ok=True, locations=[], country="United States",
                    also=["IT Technician", "Help Desk Technician"])  # fmt: skip
    assert q.keeps("Help Desk Technician II") and q.keeps("Senior IT Support Specialist")
    assert not q.keeps("Pharmacy Technician") and not q.keeps("HVAC Technician")


def test_words_in_front_specialize_the_job_and_words_after_change_it():
    assert ctx(["IT Support Specialist"]).title_fit("Entry Level Help Desk Technician")[1] == "IT Support Specialist"
    assert ctx(["IT Support Specialist"]).title_fit("Help Desk Technician Tier 2")[1] == "IT Support Specialist"
    assert ctx(["Warehouse Associate"]).title_fit("Part-Time Material Handler")[1] == "Warehouse Associate"
    assert ctx(["RN"]).title_fit("ICU Registered Nurse")[1] == "RN"
    assert ctx(["RN"]).title_fit("Registered Nurse Per Diem")[1] == "RN"
    for title in ["Case Manager - RN", "Nurse Manager (RN)"]:
        assert ctx(["Registered Nurse"]).title_fit(title)[1] is None, title
    assert ctx(["DevOps Engineer"]).title_fit("Engineering Manager, SRE")[1] is None


SAME = [("IT Support Specialist", t) for t in ["Help Desk Technician II", "Entry Level Help Desk Technician", "Help Desk Technician Tier 2",
        "IT Desktop Support Technician - Remote", "Remote - Help Desk Technician", "Help Desk / Desktop Support Technician",
        "IT Support / Help Desk Technician", "Cloud Desktop Support Technician"]] + [
    ("DevOps Engineer", "Senior SRE, Managed Gateways"), ("DevOps Engineer", "Snr. Site Reliability Engineer (Remote in Brazil)"),
    ("Security Analyst", "Tier 2 SOC Analyst"), ("Security Analyst", "SOC Analyst - Tier 2"), ("RN", "ICU Registered Nurse"),
    ("RN", "Registered Nurse - ICU"), ("RN", "Registered Nurse Per Diem"), ("Registered Nurse", "PRN - RN"),
    ("Retail Associate", "(USA) Sales Associate"), ("Warehouse Associate", "Part-Time Material Handler"),
    ("Warehouse Associate", "Seasonal - Warehouse Worker"), ("Warehouse Associate", "Forklift Operator / Material Handler"),
    ("Administrative Assistant", "Receptionist / Office Assistant"), ("Application Support Analyst", "Clinical Applications Support Specialist"),
]  # fmt: skip
NOT_SAME = [("DevOps Engineer", t) for t in ["SRE Manager", "Engineering Manager, SRE"]] + [
    ("Registered Nurse", t) for t in ["RN Supervisor", "Case Manager - RN", "Nurse Manager (RN)", "Director of Nursing RN", "Nurse Manager RN",
                                      "House Supervisor RN", "Case Manager RN"]] + [
    ("Database Administrator", "DBA Manager"), ("IT Support Specialist", "IT Technician Supervisor"), ("IT Support Specialist", "Pharmacy Technician"),
    ("Administrative Assistant", "Executive Administrative Assistant"), ("Sysadmin", "Network Systems Administrator"),
    ("Administrative Assistant", "Front Office Assistant"), ("Paraprofessional", "Graduate Teaching Assistant"),
    ("UX Designer", "Industrial Product Designer"), ("QA Engineer", "Supplier Quality Assurance Engineer"),
]  # fmt: skip


def test_every_reviewed_title_is_judged_right():
    wrong = [f"{t} should be the same job as {r}" for r, t in SAME if ctx([r]).title_fit(t)[1] is None]
    wrong += [f"{t} isn't the same job as {r}" for r, t in NOT_SAME if ctx([r]).title_fit(t)[1] is not None]
    assert not wrong, wrong
