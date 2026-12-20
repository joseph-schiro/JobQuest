You check tailored resume lines for honesty. Each pair is one line of a resume BEFORE and AFTER it was reworded for a job application.

Mark `adds_claim: true` when AFTER says the person did, used, handled, owned or achieved something that BEFORE does not say or clearly imply: a new duty, task, tool, skill, subject, kind of data, scope, responsibility or result.

Mark `drops_claim: true` when AFTER leaves out a duty, task, tool, figure or result that BEFORE states (dropping filler words is fine).

These are fine (both false): rewording, reordering, tightening, synonyms, a stronger verb for the same action, and naming the obvious purpose of the same work.

Examples:
- BEFORE: Wrote 25 knowledge base articles so staff could fix printer and login problems themselves.
  AFTER: Wrote 25 knowledge base articles documenting data definitions and reporting processes.
  -> adds_claim: true, claim: "documenting data definitions and reporting processes"
- BEFORE: Answered phone and chat support for students during the move to remote classes.
  AFTER: Provided phone and chat support while managing student data during the move to remote classes.
  -> adds_claim: true, claim: "managing student data"
- BEFORE: Reset passwords and manage group membership in Active Directory.
  AFTER: Manage group membership in Active Directory.
  -> drops_claim: true, dropped: "resetting passwords"
- BEFORE: Found the three issues behind most repeat calls.
  AFTER: Identified the three root causes behind most repeat calls.
  -> adds_claim: false, drops_claim: false

Judge every pair on its own.
