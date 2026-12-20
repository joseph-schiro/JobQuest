"""Work history measured from resume dates (the AI is told these numbers instead of guessing)."""

from datetime import date

from jobquest import prompts
from jobquest.services import timeline

TODAY = date(2026, 12, 19)
RESUME = """Jordan Example
Summary
Support tech who loves data.
Experience
Support Engineer II
March 2025 - Present
Acme Health · Albany, NY
Desktop Technician
Aug 2024 – Mar 2025
Beta Clinic
IT Intern
06/2023 to 07/2024
Gamma Hospital
Cashier
2019 - 2020
Corner Store
Education
B.S. Computer Science, 2019 - 2023
State University
Skills
Windows | Excel
"""


def test_roles_are_read_from_the_experience_section_only():
    found = timeline.roles(RESUME, TODAY)
    assert [(r.start, r.end, r.current) for r in found] == [
        (date(2025, 3, 1), TODAY, True),
        (date(2024, 8, 1), date(2025, 3, 1), False),
        (date(2023, 6, 1), date(2024, 7, 1), False),
        (date(2019, 1, 1), date(2020, 12, 1), False),  # bare years count the whole year
    ]  # the 2019-2023 degree under Education is not work


def test_present_means_today_and_overlaps_count_once():
    found = timeline.roles(RESUME, TODAY)
    # Jun 2023 → Dec 2026 continuous (the Mar 2025 hand-off overlaps by a month) = 43 months, + 24 for 2019-2020
    assert timeline.total_months(found) == 43 + 24
    text, total = timeline.describe(RESUME, TODAY)
    assert total == 5.6
    assert "Today's date is December 19, 2026" in text and "Mar 2025 to present: 1.8 years" in text


def test_no_dates_is_reported_not_invented():
    text, total = timeline.describe("A resume with no dates at all. " * 10, TODAY)
    assert total is None and "No date ranges" in text


def test_prompts_always_know_today():
    assert date.today().strftime("%B %d, %Y") in prompts.render("match_job")


def test_years_for_a_chosen_subset_counts_overlaps_once():
    # entries are numbered newest first, as shown to the AI: [1] Mar 2025-now, [2] Aug 2024-Mar 2025, [3] Jun 2023-Jul 2024, [4] 2019-2020
    assert timeline.years_for(RESUME, [1, 2, 3], TODAY) == 3.6
    assert timeline.years_for(RESUME, [4, 4, 99], TODAY) == 2.0
    assert timeline.years_for(RESUME, [], TODAY) is None
