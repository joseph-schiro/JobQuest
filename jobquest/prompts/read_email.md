Today is {{today}}.

Here is an email the candidate received:
<<<EMAIL
{{email}}
EMAIL>>>

These are the jobs the candidate is tracking (id: title at company, status):
{{jobs}}

Decide:
- `kind`: rejection | interview (they want to interview or have set a time) | next_step (a test, form, references, background check or a question) | offer | received (just confirming the application arrived) | other
- `job_id`: the id of the job this email is about, or null if none of them matches. Match on the company (or the recruiter's agency and the role) and the job title. Don't guess when it's unclear.
- `summary`: one short, plain, kind sentence about what the email says.
- `interview_at`: only if the email sets a specific date and time, as local ISO 8601 (e.g. 2027-01-06T15:00). Work out weekday-only dates ("next Tuesday at 3pm") from today's date. Otherwise empty.
- `interview_kind`, `with_whom`, `to_do`: only what the email states.
