Answer these application questions for the job "{{job_title}}" at {{company}}. (Today is {{today}}.)

QUESTIONS (one per line: id | field type | question | options):
{{questions}}

FACTS the applicant gave (the only source for personal, legal and eligibility answers):
{{facts}}

WORK TIMELINE (measured from the resume's dates; use these numbers for any "how many years" question):
{{timeline}}

RESUME:
{{resume}}

JOB POSTING (for context):
{{job_text}}

Return `answers`: one entry per question id, with `value` and `source` ("facts", "resume", "drafted", or "unknown" with an empty value).
