Boil this job posting down into a brief.

JOB POSTING:
Title: {{title}}
Company: {{company}}
Location: {{location}}
Remote: {{remote}}
Salary (from the job board, may be blank): {{salary}}
Employment type: {{employment_type}}

{{description}}

Rules:
- `pay`: numbers only if the posting or job board states them. Hourly rates use period "hour". If only a single figure is given, put it in `min` and leave `max` null.
- `must_have` = required qualifications only; `nice_to_have` = preferred/bonus ones. Each 2-8 words.
- `responsibilities` = the 3-5 duties that take most of the time.
- `work_mode`: remote, hybrid, onsite, or unclear.
- `extras`: only hard facts that could rule someone in or out (clearance, citizenship, travel %, on-call, shifts, physical demands, visa sponsorship).
