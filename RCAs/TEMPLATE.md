# RCA-XXXX: <one-line title: what users saw, and where>

<!--
How to use: copy this file to RCA-<next number>.md, replace XXXX, fill in the
sections. Guidance is in comments like this one; it doesn't show when rendered.
Suggested order: timeline, impact, incident questions, five whys, root cause,
what went well/poorly, action items, lessons, and the summary LAST.
Public repo: no account IDs, secrets, cookies, internal links or ticket numbers.
Blameless: roles (platform team, app team), not names; facts, not judgement words.
-->

| | |
|---|---|
| **ID** | RCA-XXXX |
| **Status** | Draft <!-- Draft / In review / Final --> |
| **Date of incident** | <!-- YYYY-MM-DD --> |
| **Environment** | <!-- dev / stage / prod --> |
| **Severity** | <!-- High / Medium / Low, and why --> |
| **Author** | <!-- role --> |
| **Duration** | <!-- start to recovery, HH:MM to HH:MM UTC --> |
| **Detected by** | <!-- person, alarm, test; and how long after the start --> |

## 1. Summary

<!--
Four or five sentences that stand alone: what users saw, when, for how long, the
root cause in one sentence, how it was fixed, and the main change that prevents
it. Someone who reads only this paragraph should understand the incident.
-->

## 2. Impact

<!--
- How many requests / users / operations failed, with the source of the number.
- What exactly users experienced (page, error message, status code).
- What still worked.
- Was any data lost, corrupted or exposed?
-->

## 3. Timeline (UTC)

<!--
Every row needs a source (logs, Git, metrics, pipeline history), not memory.
Include the trigger, the start of impact, detection, each diagnosis step
(including wrong turns), the mitigation, recovery, and closing the incident.
Mark anything not yet confirmed with "(verify)".
-->

| Time | Event | Source |
|---|---|---|
| | | |

## 4. Metrics

<!--
The graph that shows the incident, with a sentence saying what it shows:
when it started, when it ended, and what the normal level is.
Put screenshots in RCAs/images/ and link them here.
-->

## 5. Incident questions

### Detection
<!--
How was it detected, and how long after it started? Was there an alarm? If
not, why not, and what alarm or test would have caught it, how quickly?
-->

### Diagnosis
<!--
How long from detection to knowing the cause? Which logs and metrics helped,
which were missing? What slowed it down, and why did wrong turns look plausible?
-->

### Mitigation
<!--
What restored service? Was rollback possible, and why was it chosen or not?
How long from cause found to recovered, and how could that be shorter?
-->

### Prevention
<!--
Why did the change pass review, tests and the pipeline? What would have
stopped it before it reached this environment?
-->

## 6. Five whys

<!--
Start from the impact and keep asking "why" until you reach something you can
change in the system: a test, an alarm, a process, a design. Not a person.
Check: could the same thing happen to another careful engineer? If yes, you
have found a system cause. Add a second chain for "why did it last so long".
-->

1. **Why ...?**
2. **Why ...?**
3. **Why ...?**
4. **Why ...?**
5. **Why ...?**

## 7. Root cause

<!--
One paragraph. Name the mechanism, then say what confirms it (a log entry,
a reproduction, the fix working). If part of it is unconfirmed, say so plainly.
-->

## 8. What went well

<!-- Real things that helped, and why each one helped. -->

## 9. What went poorly

<!-- Gaps in detection, diagnosis, mitigation or prevention. No blame. -->

## 10. Action items

<!--
Each item is concrete and checkable ("alarm on X below Y for 5 minutes", not
"monitor better"), and maps to a question above. Every item has an owner, a
priority, a due date and a PR or issue. Types:
Detect (find it sooner), Prevent (stop it happening), Recover (restore faster),
Learn (docs, runbooks, training).
-->

| # | Action | Type | Owner | Priority | Due | Tracking |
|---|---|---|---|---|---|---|
| 1 | | | | | | |

## 11. Lessons learned

<!-- What would you tell another team about this, in two or three sentences? -->

## 12. Related

<!-- The change that triggered it, the fix PRs, ADRs, runbooks. -->
