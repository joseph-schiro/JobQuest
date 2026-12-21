Score how well this job fits the candidate. (Today is {{today}}.)

CANDIDATE PROFILE:
{{profile}}

CANDIDATE PREFERENCES:
{{preferences}}

CAREER GOAL (where they want to head next):
{{goal}}

JOB POSTING:
Title: {{title}}
Company: {{company}}
Location: {{location}}
Remote: {{remote}}
Salary: {{salary}}
Employment type: {{employment_type}}

{{description}}

CHECKED IN CODE (reliable: use these rather than estimating them yourself):
{{checked}}

`told_the_scout` in the preferences lists what they told their job scout. A "Skip ..." item is a dealbreaker: a job that clearly conflicts with one scores under 45, with the reason in `blockers`. A "Keep in mind: ..." item is a wish: weigh it like any other preference.

Return `score`, a one-sentence `verdict` written to the job seeker as "you" (e.g. "A strong fit: your automation work covers most of what they want, though they ask for SIEM experience you don't list."; never "the candidate"), 2-5 `why_fits` bullets citing the candidate's real evidence, the main `gaps` (skills/experience the posting wants that the candidate lacks), `blockers` (ONLY hard dealbreakers: missing required degree/clearance/license, location/work-mode conflict with the preferences, pay clearly below their minimum), `seniority_fit` (under | match | over), and, when a career goal is set, `toward_goal` (0-100: how much this job would move them toward that goal, by the skills, title and track record it builds) with a one-sentence `goal_note`. Leave `toward_goal` null when no goal is set.
