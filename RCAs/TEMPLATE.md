# RCA-XXXX: <title: what users saw, where, and the trigger in a few words>

<!--
Structure follows the standard AWS COE layout. Guidance is in comments like
this one; it doesn't show when GitHub renders the file.
Suggested writing order: Timeline, Customer Impact, Incident Response Analysis,
Post Incident Analysis, 5 Whys, Action Items, Lessons Learned, then Summary LAST.
Public repo: no account IDs, secrets, cookies, internal links or ticket numbers.
Blameless: name roles (platform team, app team), not people.
Link every action item where it's justified, as [AI-n](#action-items).
-->

| | |
|---|---|
| **ID** | RCA-XXXX |
| **Status** | Draft <!-- Draft / In review / Final --> |
| **Incident date** | <!-- YYYY-MM-DD --> |
| **Environment** | <!-- dev / stage / prod --> |
| **Severity** | <!-- and why --> |
| **Author** | <!-- role --> |

## Background

<!--
What a reader needs to know to follow the rest: each component involved, in one
or two lines (what it does, who owns it), and any term you use later. Then one
sentence on what this RCA focuses on.
-->

## Summary

All times are in UTC.

<!--
Paragraph 1: on <date>, between <start> and <end> (<duration>), <who> experienced
<what>, receiving <status code / message>. Point to Customer Impact for detail.

Paragraph 2: what triggered it, and the mechanism by which it reached users.

Then one paragraph per failure mode, each ending with the action item that fixes
it: [AI-n](#action-items).

Last paragraph: the direction you're taking so this class of problem doesn't
recur. Write this section last.
-->

## Metrics / Graphs

<!--
One graph per symptom (e.g. 5xx per 5 minutes, API 4xx per 5 minutes). Under each:
the source (query or dashboard name) and a sentence saying what it shows.
Images go in RCAs/images/.
-->

## Customer Impact

<!--
Start with the same one-sentence statement as the Summary, then per affected
page or API:
**<page or API>**: between HH:MM and HH:MM UTC (<duration>), <how many users /
requests> experienced <failure rate>, receiving <error>.
Say what still worked, and whether any data was lost or exposed.
-->

*Consider how blast radius could be reduced. As a thought exercise, how could you cut the blast radius for a similar event in half?*

<!--
One bullet per gap that widened the impact:
* **<gap>** - what it allowed to happen, and what would have contained it. [AI-n](#action-items)
-->

## What Went Well

<!-- * **<thing>** - what it did, and why it helped. -->

## Incident Response Analysis

* **How was the event detected (e.g. our alarm, another team's alarm, manual)?**
    * 
* **How long did it take to detect the issue? How could time to detection be improved? As a thought exercise, how would you have cut the time in half?**
    * 
* **How did you reach the point where you knew how to mitigate the impact? How long did this take?**
    * 
* **After this point, how long did it take to mitigate the issue? How could time to mitigation be improved? As a thought exercise, how would you have cut the time in half?**
    * 
* **Did you notify affected users? If yes, how quickly from the start of impact?**
    * 
* **How did you confirm that your system was fully recovered?**
    * 

## Post Incident Analysis

*Answer the following questions about the diagnosis of the event:*

* **How was the root cause diagnosed?**
    * 
* **Did you have a test designed to identify this failure mode?**
    * <!-- Yes / No -->
    * **If no, why not? If there are challenges that prevent such a test, what are they?**
        * 
* **Can an automated test prevent this event from reoccurring?**
    * 
* **How long did it take to diagnose the issue? How could time to diagnosis be improved? As a thought exercise, how would you have cut the time in half?**
    * 
* **Did you have a test designed to exercise recovery from this failure mode?**
    * <!-- Yes / No -->
    * **If no, why not? If there are challenges that prevent such a test, what are they?**
        * 
* **Did you have an existing backlog item or ticket which, if addressed, would have prevented or greatly reduced impact of this event?**
    * <!-- Yes / No -->
    * **If yes, why was this not completed prior to the event?**
        * 

## Timeline

All times are in UTC.

<!--
Every entry comes from a source (logs, Git, pipeline history, metrics), not memory.
Mark the key moments in bold: [Event Starts] (the trigger), [Impact Begins],
[Detection], [Root Cause Identified], [Mitigation], [Impact Ends], [Event Ends].
Include the diagnosis steps and wrong turns too.
-->

**YYYY-MM-DD**

* HH:MM - **[Event Starts]** - 
* HH:MM - **[Impact Begins]** - 
* HH:MM - **[Detection]** - 
* HH:MM - 
* HH:MM - **[Impact Ends]** - 
* HH:MM - **[Event Ends]** - 

## 5 Whys

<!--
Group the chains by theme, for example "Why users saw errors" and
"Detection, root cause and mitigation". Keep asking why until you reach
something you can change in the system (a test, an alarm, a design, a process),
not a person. Where a "why" has a fix, end it with [AI-n](#action-items).
-->

**<theme 1>**

* Why ...?
    * 
* Why ...?
    * 
* Why ...?
    * 

**Detection, Root Cause & Mitigation**

* Why ...?
    * 
* Why ...?
    * 

## Lessons Learned

<!-- General lessons another team could apply, one per bullet. -->

* 

## Action Items

<!--
Each item is concrete and checkable, has an owner, a priority and a due date, and
links to the PR or issue that delivers it. Every item is referenced from the
section that justifies it. Types: Detect, Prevent, Recover, Learn.
-->

| ID | Action | Type | Owner | Priority | Due | Tracking |
|---|---|---|---|---|---|---|
| AI-1 | | | | | | |
