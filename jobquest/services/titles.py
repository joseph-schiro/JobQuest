"""Job titles that name the same job.

Employers call one job by several names: someone after "IT Support Specialist" wants the "Help Desk Technician"
and "Service Desk Analyst" openings too, and those share no words with what they typed. Each family lists names
for the same work at the same level. Neighbouring jobs (a step up, a related specialty) are left out on purpose:
those are the person's call, or the AI's research. A name counts in a job title only when it is the job: words in
front specialize it ("ICU Registered Nurse", "Entry Level Help Desk Technician"), words after change it ("SRE Manager",
"RN Supervisor"). Short forms ("Help Desk") and names that are ambiguous even alone are left out.
"""

from __future__ import annotations

import re

from ..sources.textmatch import tokens, words

FAMILIES: tuple[tuple[str, ...], ...] = (
    # IT and software
    ("IT Support Specialist", "IT Support Technician", "Help Desk Technician", "Help Desk Analyst", "Help Desk Specialist", "Service Desk Analyst",
     "Service Desk Technician", "Desktop Support Technician", "Desktop Support Specialist", "Technical Support Specialist", "IT Technician"),
    ("Systems Administrator", "Sysadmin", "IT Systems Administrator", "Server Administrator", "Systems Admin"),
    ("Network Administrator", "Network Admin", "Network Systems Administrator"),
    ("Network Engineer", "Network Infrastructure Engineer"),
    ("DevOps Engineer", "Site Reliability Engineer", "SRE", "DevOps Specialist"),
    ("Cloud Engineer", "Cloud Infrastructure Engineer", "Cloud Systems Engineer", "Cloud Operations Engineer"),
    ("Security Analyst", "Cybersecurity Analyst", "Cyber Security Analyst", "Information Security Analyst", "SOC Analyst", "Security Operations Analyst",
     "IT Security Analyst"),
    ("Security Engineer", "Cybersecurity Engineer", "Cyber Security Engineer", "Information Security Engineer", "IT Security Engineer"),
    ("Software Engineer", "Software Developer", "Software Development Engineer", "Application Developer", "Programmer Analyst"),
    ("Front End Developer", "Frontend Developer", "Front-End Developer", "Front End Engineer", "Frontend Engineer", "UI Developer"),
    ("Back End Developer", "Backend Developer", "Back-End Developer", "Backend Engineer", "Back End Engineer"),
    ("Full Stack Developer", "Full-Stack Developer", "Fullstack Developer", "Full Stack Engineer", "Full-Stack Engineer"),
    ("Web Developer", "Web Programmer", "Website Developer"),
    ("Mobile Developer", "Mobile App Developer", "Mobile Application Developer"),
    ("QA Engineer", "QA Analyst", "Software Tester", "Software Test Engineer", "QA Tester"),
    ("Database Administrator", "DBA", "Database Admin"),
    ("Data Analyst", "Data Reporting Analyst"),
    ("Business Intelligence Analyst", "BI Analyst", "Business Intelligence Developer", "BI Developer"),
    ("Data Engineer", "ETL Developer", "Big Data Engineer", "Data Pipeline Engineer"),
    ("Machine Learning Engineer", "ML Engineer"),
    ("Business Analyst", "Business Systems Analyst", "IT Business Analyst"),
    ("Systems Analyst", "IT Systems Analyst", "Computer Systems Analyst"),
    ("Application Support Analyst", "Application Support Specialist", "Application Support Engineer", "Applications Analyst", "Production Support Analyst"),
    ("IT Project Manager", "Technical Project Manager", "Technology Project Manager"),
    ("UX Designer", "User Experience Designer", "UX/UI Designer", "UI/UX Designer"),
    ("Technical Writer", "Technical Documentation Specialist", "Technical Communicator", "Documentation Writer"),
    ("Knowledge Management Specialist", "Knowledge Management Analyst", "Knowledge Base Specialist"),
    # Office, customers and sales
    ("Administrative Assistant", "Office Assistant", "Administrative Coordinator", "Office Administrator", "Admin Assistant", "Administrative Specialist"),
    ("Executive Assistant", "Executive Administrative Assistant"),
    ("Receptionist", "Front Desk Receptionist", "Front Desk Coordinator", "Front Office Assistant"),
    ("Data Entry Clerk", "Data Entry Specialist", "Data Entry Operator"),
    ("Customer Service Representative", "Customer Service Associate", "Customer Support Representative", "Customer Care Representative",
     "Customer Service Specialist", "Customer Service Agent", "Call Center Representative"),
    ("Customer Success Manager", "Client Success Manager"),
    ("Sales Associate", "Retail Sales Associate", "Retail Associate"),
    ("Sales Representative", "Sales Rep"),
    ("Project Coordinator", "Project Assistant", "Project Support Specialist"),
    ("Event Coordinator", "Event Planner", "Events Coordinator"),
    # Marketing, design and writing
    ("Marketing Coordinator", "Marketing Associate", "Marketing Specialist"),
    ("Social Media Manager", "Social Media Specialist", "Social Media Coordinator"),
    ("Graphic Designer", "Visual Designer", "Graphic Artist"),
    ("Content Writer", "Web Content Writer"),
    # People and money
    ("Recruiter", "Talent Acquisition Specialist", "Talent Acquisition Partner", "Recruiting Specialist"),
    ("HR Generalist", "Human Resources Generalist", "HR Specialist", "Human Resources Specialist"),
    ("Bookkeeper", "Accounting Clerk", "Bookkeeping Specialist"),
    ("Accounts Payable Specialist", "Accounts Payable Clerk", "AP Specialist", "AP Clerk"),
    ("Staff Accountant", "Accountant", "General Ledger Accountant"),
    ("Financial Analyst", "Finance Analyst", "FP&A Analyst"),
    ("Paralegal", "Legal Assistant"),
    # Health, schools, warehouses and the road
    ("Medical Assistant", "Certified Medical Assistant", "Clinical Medical Assistant"),
    ("Registered Nurse", "RN"),
    ("Pharmacy Technician", "Pharmacy Tech", "Certified Pharmacy Technician"),
    ("Teaching Assistant", "Teacher Assistant", "Teacher's Aide", "Paraprofessional", "Instructional Aide"),
    ("Warehouse Associate", "Warehouse Worker", "Material Handler", "Order Picker", "Picker Packer"),
    ("Delivery Driver", "Courier", "Delivery Associate"),
)  # fmt: skip


def _key(title: str) -> frozenset[str]:
    """A title's meaningful words, so "Sr. Systems Administrator (Remote)" and "System Administrator" compare equal."""
    return frozenset(tokens(re.sub(r"\(.*?\)", " ", title)))


_FAMILY_OF: dict[frozenset[str], int] = {}
for _i, _family in enumerate(FAMILIES):
    for _name in _family:
        _FAMILY_OF.setdefault(_key(_name), _i)


# Words after a name that leave the job as it is: schedules, shifts, tiers, places to work. Levels (senior, II) are
# already set aside by textmatch.words.
TRAILING = {"remote", "onsite", "on-site", "hybrid", "temporary", "temp", "contract", "contractor", "part-time", "full-time", "seasonal",
            "prn", "per", "diem", "night", "nights", "day", "days", "evening", "evenings", "weekend", "weekends", "shift", "tier",
            "level", "us", "usa"}  # fmt: skip
# In front of a name, these make it a different job: "Nurse Manager RN", "Graduate Teaching Assistant".
ROLE_WORDS = {"manager", "director", "supervisor", "coordinator", "educator", "head", "chief", "officer", "president", "vp", "owner",
              "instructor", "trainer", "consultant", "architect", "graduate", "research", "supplier"}  # fmt: skip
_PARTS = re.compile(r"\s[-\u2013\u2014|]\s|[,(:)]")  # "Site Reliability Engineer - Payments (Remote, US)"
_ALTERNATIVES = re.compile(r"\s/\s")  # "Help Desk / Desktop Support Technician" (but "UX/UI Designer" is one name)
_BY_LENGTH = sorted(((tuple(words(n)), i) for i, family in enumerate(FAMILIES) for n in family), key=lambda pair: -len(pair[0]))


def _family_at_end(phrase: list[str]) -> tuple[int, int] | None:
    """The family of the longest name this phrase ends with, and that name's length: "Front Office Assistant" is a
    receptionist's name, though it ends with "Office Assistant"."""
    for name, family in _BY_LENGTH:
        if name and tuple(phrase[-len(name):]) == name:
            return family, len(name)
    return None


def names_the_job(title: str, name: str) -> bool:
    """The title is a name for the same job as `name`: the first part that names a job ("(USA)", "Remote" and "PRN"
    don't) ends with a name from the same family, give or take a level, a shift or a tier after it, and with no role
    in front ("Nurse Manager RN"). " / " lists alternatives, any of which may match. "Case Manager - RN" is a case manager."""
    family = _FAMILY_OF.get(_key(name))
    if family is None:
        return False
    for part in _PARTS.split(title):
        options = [words(option) for option in _ALTERNATIVES.split(part)]
        if not any(w not in TRAILING and not w.isdigit() for option in options for w in option):
            continue
        for option in options:
            while option and (option[-1] in TRAILING or option[-1].isdigit()):
                option.pop()
            found = _family_at_end(option)
            if found and found[0] == family and not set(option[: -found[1]]) & ROLE_WORDS:
                return True
        return False  # the first part that names a job decides
    return False


def other_names(roles: list[str]) -> dict[str, str]:
    """Other names for the same jobs as these target roles: {other name: the role it stands for}, most common first."""
    have = {_key(r) for r in roles}
    out: dict[str, str] = {}
    for role in roles:
        family = _FAMILY_OF.get(_key(role))
        if family is None:
            continue
        for name in FAMILIES[family]:
            if _key(name) not in have and name not in out:
                out[name] = role
    return out
