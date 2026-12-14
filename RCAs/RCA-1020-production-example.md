# RCA-1020: Catalog search and course pages returned 503 after an identity change to the API

> **About this example.** This is a teaching RCA, written in production format from a real incident in my own learning platform, Curio. The timeline, commits, mechanism, fix and open questions are real. User counts and business impact are illustrative, to show how a production RCA states them.

| | |
|---|---|
| **ID** | RCA-1020 |
| **Status** | In review: fix deployed, root cause mechanism still open ([AI-11](#action-items)) |
| **Incident date** | 2026-12-12 |
| **Environment** | Production |
| **Severity** | High: a core feature unavailable to every signed-in user for 2 hours 39 minutes |
| **Author** | Platform team |

## Background

Curio is a learning platform. Learners sign in, browse the course catalog, and work through the courses assigned to them.

* **Public load balancer (ALB):** signs users in through Amazon Cognito. After sign-in, it adds a signed token describing the user to every request, in a header called `x-amzn-oidc-data`.
* **Web service (ECS):** renders the pages. It verifies the signed token, then calls the API for data, passing the token on so the API knows who the request is for.
* **Internal load balancer:** sits between the web service and the API. It has no sign-in of its own.
* **API service (ECS):** reads the catalog from DynamoDB. It verifies the token again before answering, so nothing else inside the network can call it as a user it isn't.

This RCA covers why every catalog request failed after the API started checking that token, and why the failure took 2 hours 39 minutes to resolve.

## Summary

All times are in UTC.

On 2026-12-12, between 18:41 and 21:20 (2 hours 39 minutes), signed-in learners could not search the catalog by subject or open a course page. Both pages returned HTTP 503 with the message "Something went wrong. API call failed". The landing page, sign-in and sign-out kept working. No data was lost or exposed. See Customer Impact for detail.

The trigger was a feature change merged at 18:31 (`6dfd578`). It made the API require a verified identity on its two catalog routes, `/courses` and `/courses/{course_id}`. The web service passed that identity as the signed token in `x-amzn-oidc-data`, through the internal load balancer. From 18:41:44, every catalog request reached the API without a usable token. The API rejected each one with 401 before querying DynamoDB, and the web service showed each 401 to the learner as a 503. Web 5XX and API 4XX counts matched one for one.

**The API rejected the identity, and why is not yet proven.** The deployed web service did forward the token; this was checked in the deployed image. AWS documentation doesn't say that a load balancer removes `x-amzn-oidc-*` headers it didn't add, so the mechanism is a hypothesis: the internal load balancer may remove or replace headers with the names ALB authentication uses. A test that drops those headers on that hop reproduces the failure exactly, which shows the hypothesis fits the symptoms, not that it's true. The fix (`800c90a`, deployed at 21:17) sends the same signed token under our own header name, `x-curio-identity`, and the API verifies it exactly as before. Search recovered at 21:20, which supports the hypothesis. Confirming the mechanism is tracked as [AI-11](#action-items). [AI-1](#action-items)

**An identity refusal was reported as an outage.** The web service showed every failed API call as a 503, including the API's 401s. Learners saw "API call failed", and the real status code was only visible in the last line of an error traceback. The same fix now shows a sign-in message for 401 and 403, and keeps 503 for timeouts, connection errors and API 5XX. [AI-2](#action-items)

**Nothing caught the change before learners did.** The images were built and pushed by hand from a feature-branch commit, with no unit tests and no check after the deploy. No alarm watched the error rate, and there was no on-call rotation. The failure was noticed 10 minutes after it started, but investigation only began 87 minutes after that. [AI-3](#action-items) [AI-4](#action-items) [AI-5](#action-items) [AI-6](#action-items)

Every application change now goes through a delivery pipeline: unit tests, including one that sends the token across a load balancer that drops `x-amzn-oidc-*` headers; one image build from `main`; a deploy with automatic rollback; and a smoke test against the live site. A dashboard shows web and API errors side by side, and alarms with paging are next.

## Metrics / Graphs

![Web service 503 responses, CloudWatch Logs Insights, 12 December](images/rca-1020-web-503-logs.png)

\[source: CloudWatch Logs Insights, web service log group, access lines with status 503\] - The graph shows the web service returning 503 for catalog searches (`GET /courses?category=...`). The tall bar, about 180 requests between 21:07 and 21:11, is a reproduction script run during the investigation, not learner traffic. Running it against production added load and noise without adding information: one failed request had already logged everything needed (see Lessons Learned). The last 503 is at 21:11:08; the fix was deployed at 21:17.

**Sample log lines** (web service, filter `"503 Service Unavailable"`):

```text
2026-12-12T21:07:59.338Z  INFO:     172.20.2.37:8126 - "GET /courses?category=Networking HTTP/1.1" 503 Service Unavailable
2026-12-12T21:07:59.389Z  INFO:     172.20.2.37:8126 - "GET /courses?category=Networking HTTP/1.1" 503 Service Unavailable
2026-12-12T21:08:00.547Z  INFO:     172.20.2.37:8126 - "GET /courses?category=Networking HTTP/1.1" 503 Service Unavailable
2026-12-12T21:08:00.590Z  INFO:     172.20.2.37:8126 - "GET /courses?category=Networking HTTP/1.1" 503 Service Unavailable
2026-12-12T21:08:04.155Z  INFO:     172.20.2.37:62158 - "GET /courses?category=Networking HTTP/1.1" 503 Service Unavailable
```

The address on each line is the public load balancer's private IP inside the VPC, not the learner's.

## Customer Impact

*User counts in this section are illustrative.*

On 2026-12-12, between 18:41 and 21:20 UTC (2 hours 39 minutes), signed-in learners could not search the catalog or open a course page.

**Catalog search** (`GET /courses?category=...`): 100% of requests failed with 503 for the whole period. About 1,400 learners tried to search at least once; about 6,200 searches failed.

**Course pages** (`GET /courses/{course_id}`): 100% of requests failed with 503 for the whole period, including links from emails and bookmarks. About 2,100 course page views failed.

Learners could still sign in, sign out and load the landing page. There was no workaround: every way into a course went through one of the two failing routes. No data was lost or exposed, and the identity check never let an unverified request through: it failed closed.

*Consider how blast radius could be reduced. As a thought exercise, how could you cut the blast radius for a similar event in half?*

* **One change hit every user at once.** The new images replaced all tasks in a single deploy, so 100% of traffic failed within 2 minutes. A canary or linear deployment, sending a few percent of traffic to the new version and rolling back automatically on errors, would have limited the impact to a small share of learners for a few minutes. [AI-12](#action-items)
* **A new requirement and its rollout shipped together.** The API began rejecting calls without a token in the same release that started relying on the token reaching it. Shipping the check in report-only mode first, logging failures without rejecting, would have shown the missing header with zero user impact. [AI-13](#action-items)

## What Went Well

* **The identity check failed closed.** When the API couldn't verify who was calling, it refused the request. No learner saw another learner's data, and no unverified call reached DynamoDB.
* **The fix was small and targeted.** Because the problem was isolated to one header on one hop, the fix changed only what crosses that hop, and the API's checks stayed exactly as strict as before.
* **The test that reproduces the failure is now permanent.** It runs on every change, so this exact failure can't ship again unnoticed.

## Incident Response Analysis

* **How was the event detected (e.g. our alarm, another team's alarm, manual)?**
    * Manually. The platform team noticed in the browser that catalog search wasn't working. No alarm fired, because none watched the web service's 5XX or the API's 4XX.
* **How long did it take to detect the issue? How could time to detection be improved? As a thought exercise, how would you have cut the time in half?**
    * 10 minutes, from the first 503 at 18:41 to 18:51. That was luck: someone happened to be using the site.
    * The bigger delay came after detection. With no alarm and no on-call rotation, the report wasn't treated as an outage, and investigation started 87 minutes later, at 20:18.
    * An alarm on web target 5XX and API target 4XX, paging an on-call engineer, would have detected it within 2 to 3 minutes and started the investigation straight away. That alone would have cut the outage from 2 hours 39 minutes to under 1 hour. [AI-6](#action-items)
* **How did you reach the point where you knew how to mitigate the impact? How long did this take?**
    * By 21:02 the failure was narrowed to the identity header on the hop from the web service, through the internal load balancer, to the API: the deployed web service forwarded `x-amzn-oidc-data`, but the API rejected every catalog call with 401. Why the header didn't arrive was unknown, but the mitigation didn't depend on it: send the same signed token under our own header name, `x-curio-identity`, so the result no longer depends on what happens to `x-amzn-oidc-*` headers on that hop. A test with a hop that drops those headers failed with the old code and passed with the change. This took 9 minutes, to 21:11.
    * **A rollback was available, and in hindsight it was the better first move.** Redeploying the previous API image would have restored search within minutes. We fixed forward instead, because rolling back meant running the API without its new identity check for a while. For a customer-facing outage, restore service first and fix second; the trade-off should have been made explicitly and quickly, not by default. [AI-8](#action-items)
* **After this point, how long did it take to mitigate the issue? How could time to mitigation be improved? As a thought exercise, how would you have cut the time in half?**
    * 9 minutes: the fix was committed at 21:15, the images were built and pushed by hand, the deployment change was merged at 21:17, and search recovered at 21:20.
    * To cut it in half: the delivery pipeline now builds and deploys images on merge, removing the manual build [AI-4](#action-items), and a documented one-step rollback would have restored service while the fix was prepared [AI-8](#action-items).
* **Did you notify affected users? If yes, how quickly from the start of impact?**
    * No. There is no status page or in-app banner, so learners only saw an error message with no explanation or expected recovery time. [AI-14](#action-items)
* **How did you confirm that your system was fully recovered?**
    * A signed-in test user searched each subject and opened a course page successfully at 21:20 and 21:21.
    * The web service's access logs show 200 for catalog searches from 21:20, and the API logged no new identity failures.
    * Web 5XX returned to zero and stayed there for the following hour.

## Post Incident Analysis

*Answer the following questions about the diagnosis of the event:*

* **How was the root cause diagnosed?**
    * The web service's error logs showed each failed request raising an HTTP error on the API's response, so the API was answering with an error status. Web 5XX and API 4XX counts matched one for one, which pointed at the API rejecting requests rather than failing.
    * The API logs each rejection with its reason. <!-- Confirm with the Logs Insights query before publishing: if every reason is "missing x-amzn-oidc-data header", state it here; if not, the root cause section changes. -->
    * The deployed web image was checked and did forward the header, which placed the loss on the hop between the two services.
    * The mechanism, why that hop lost the header, is still unconfirmed. [AI-11](#action-items)
* **Did you have a test designed to identify this failure mode?**
    * No.
    * **If no, why not? If there are challenges that prevent such a test, what are they?**
        * The identity check was tested only by calling the API directly. No test sent a request through a load balancer, and the application had no automated tests running before deploys at all.
* **Can an automated test prevent this event from reoccurring?**
    * Yes. A unit test now sends the token across a simulated hop that drops `x-amzn-oidc-*` headers, and it runs on every change. [AI-3](#action-items) A signed-in smoke test after each deploy would catch the wider class of "signed-in pages broken" failures that unit tests can't see. [AI-5](#action-items)
* **How long did it take to diagnose the issue? How could time to diagnosis be improved? As a thought exercise, how would you have cut the time in half?**
    * 44 minutes of active diagnosis, from 20:18 to 21:02. Most of it went to getting to the right log line, not to understanding it:
        * The web service turned the API's 401 into a 503, so the real status code was hidden in the last line of an error traceback.
        * The investigating engineer's read-only access to the production logs wasn't working, so log lines had to be found and copied by hand.
        * About 25 minutes went to building a script to reproduce the failure, which wasn't needed: one failed request had already logged everything.
        * One false lead: the deployed image's tag didn't match any commit on `main`, only because of a squash merge, and it took time to rule out.
    * To cut the time in half or more:
        * A dashboard with web 5XX and API 4XX side by side points at the API from the first look, in under 5 minutes. [AI-7](#action-items)
        * A saved query for the API's identity failures gives the exact reason in one step. [AI-8](#action-items)
        * The web service now shows a 401 as a sign-in problem, so the status code is visible straight away. [AI-2](#action-items)
        * Working read-only log access for whoever is on call. [AI-9](#action-items)
* **Did you have a test designed to exercise recovery from this failure mode?**
    * No.
    * **If no, why not? If there are challenges that prevent such a test, what are they?**
        * Recovery was a manual fix and deploy. There was no automatic rollback and no documented rollback to rehearse. The deployment now rolls back automatically when new tasks fail their health checks, but a version that starts fine and then rejects requests, as here, still needs a smoke test or alarm to trigger it. [AI-5](#action-items) [AI-12](#action-items)
* **Did you have an existing backlog item or ticket which, if addressed, would have prevented or greatly reduced impact of this event?**
    * Yes.
    * **If yes, why was this not completed prior to the event?**
        * The backlog already had automated tests before deploys, image builds in the pipeline, and a smoke test after each deploy. They were planned after the next features, and the identity change shipped first. Delivery safety was treated as something to add later rather than a condition for shipping.

## Timeline

All times are in UTC.

**2026-12-12**

* 18:25 - **[Event Starts]** - Feature commit `bcc49eb` makes the API require a verified identity on `/courses` and `/courses/{course_id}`
* 18:29 - Web and API images built from the feature branch and pushed by hand
* 18:31 - The change is merged to `main` as `6dfd578`; the infrastructure pipeline starts deploying the new images to production
* 18:39 - ECS finishes replacing the web and API tasks
* 18:41:44 - **[Impact Begins]** - First catalog search returns 503; from here every search and course page fails
* 18:51 - **[Detection]** - The platform team notices in the browser that catalog search doesn't work. No alarm fires
* 20:18 - Investigation starts, 87 minutes after detection: no alarm and no on-call rotation, so the report isn't treated as an outage
* 20:26 - The web service's error logs show the API answering with an error status
* 20:36 - A reproduction script is started; it fails at first because of a truncated session cookie
* 21:02 - **[Root Cause Identified]** - The API is rejecting every catalog call with 401 because the identity header doesn't reach it across the internal load balancer; web 5XX and API 4XX match one for one
* 21:07 - 21:11 - The reproduction script sends about 180 requests, all answered with 503
* 21:15 - **[Mitigation]** - Fix committed (`800c90a`): the token travels to the API as `x-curio-identity`, and an API 401 is shown as a sign-in message
* 21:17 - The fixed images are deployed
* 21:20 - **[Impact Ends]** - Catalog search and course pages work again
* 21:21 - **[Event Ends]** - Recovery confirmed by a signed-in test user and the access logs

## 5 Whys

**Why learners couldn't search or open courses**

* Why did catalog searches and course pages return 503?
    * Every call from the web service to the API's catalog routes failed with 401, and the web service showed any failed API call as a 503.
* Why did the API return 401?
    * Since `6dfd578`, the API requires a verified identity on its catalog routes. The calls reached it without the identity header, so it rejected them.
* Why did the calls arrive without the identity header?
    * The web service sent the token in `x-amzn-oidc-data`, a header name ALB authentication uses, and it didn't arrive across the internal load balancer. Why is not confirmed. The token now travels as `x-curio-identity`. [AI-1](#action-items) [AI-11](#action-items)
* Why wasn't the missing header found before production?
    * The identity check was only tested by calling the API directly, never through a load balancer. Nothing exercised the real path before learners did. [AI-3](#action-items)
* Why could an untested change reach production at all?
    * Images were built and pushed by hand, with no automated tests, no staged rollout and no check after the deploy. The pipeline only deployed infrastructure. [AI-4](#action-items) [AI-12](#action-items)
* Why would today's smoke test still miss it?
    * It only checks public pages and that protected pages redirect to sign-in. The failing pages need a signed-in user. [AI-5](#action-items)

**Why every learner was affected at once**

* Why did 100% of learners see the failure within 2 minutes?
    * The deployment replaced every task in one step, and the API's new check rejected requests from the first one. Neither a canary deployment nor a report-only phase for the check limited the impact. [AI-12](#action-items) [AI-13](#action-items)

**Why the error was misleading**

* Why did learners and logs show an outage instead of an identity problem?
    * The web service mapped every non-2XX response from the API to 503, including 401 and 403. It now shows a sign-in message for those. [AI-2](#action-items)

**Detection, Root Cause & Mitigation**

* Why was the failure noticed by a person, and not by an alarm?
    * No alarm watched web 5XX or API 4XX, and no dashboard showed them. [AI-6](#action-items) [AI-7](#action-items)
* Why did investigation only start 87 minutes after detection?
    * There was no alarm to signal an outage and no on-call rotation to page, so the report waited. [AI-6](#action-items)
* Why did diagnosis take 44 minutes?
    * The status code was hidden behind the 503, log access for the investigator wasn't working, and time went to a reproduction script that wasn't needed. There was no runbook or saved query. [AI-8](#action-items) [AI-9](#action-items)
* Why did learners stay down while the fix was being built?
    * Rolling back wasn't the default first step, and no documented rollback existed. [AI-8](#action-items)
* Why is some of the evidence for this RCA at risk?
    * The web service's logs are kept for only 7 days. [AI-10](#action-items)

## Lessons Learned

* **You can fix an incident before you fully understand it, but say so.** We removed the dependency on the part we couldn't explain. The RCA stays open until the mechanism is confirmed, because an unexplained cause can come back in another form.
* **Restore first, fix second.** A rollback was available within minutes. Fixing forward kept learners down for longer than needed.
* **Error messages are part of observability.** Turning every downstream failure into a generic 503 hid the real cause from users and engineers alike.
* **Don't make the outage bigger while investigating.** One failed request had logged everything we needed. Generating more failing traffic in production added noise, not information.
* **Delivery safety is part of the feature.** Tests, staged rollouts and post-deploy checks were on the backlog. Shipping a security change without them turned a small mistake into a full outage.
* **Without an alarm and an on-call rotation, detection is luck and response is delayed.** Most of this outage was waiting, not fixing.

## Action Items

| ID | Action | Type | Owner | Priority | Due | Tracking |
|---|---|---|---|---|---|---|
| AI-1 | Send the identity to the API as `x-curio-identity`; the API verifies it exactly as before | Prevent | App team | High | Done | `800c90a` |
| AI-2 | Show a sign-in message for API 401 and 403; keep 503 for timeouts, connection errors and API 5XX | Detect | App team | Medium | Done | `800c90a` |
| AI-3 | Unit test that sends the identity across a load balancer hop that drops `x-amzn-oidc-*` headers | Prevent | App team | High | Done | curio-app #1 |
| AI-4 | Delivery pipeline: unit tests, one image build from `main`, deploy with automatic rollback, smoke test | Prevent | Platform team | High | Done | curio-infra #82, #83 |
| AI-5 | Signed-in smoke test: a test user loads a catalog page after each deploy | Detect | Platform team | High | 2026-12-19 | |
| AI-6 | Alarms on web target 5XX and API target 4XX, paging an on-call rotation | Detect | Platform team | High | 2026-12-19 | |
| AI-7 | Dashboard with web 5XX and API 4XX side by side | Detect | Platform team | High | Done | |
| AI-8 | Runbook for "web returns 503": saved queries, and a one-step rollback to the previous images as the first response | Recover | Platform team | High | 2026-12-22 | |
| AI-9 | Working read-only access to production logs for the on-call engineer | Recover | Platform team | Medium | 2026-12-22 | |
| AI-10 | Keep the web service's logs for 30 days, like the API's | Learn | Platform team | Medium | 2026-12-19 | |
| AI-11 | Confirm why `x-amzn-oidc-data` didn't arrive across the internal load balancer (AWS Support case or an echo-target experiment), then record the design in an ADR | Learn | Platform team | High | 2026-12-31 | |
| AI-12 | Canary or linear deployments for the web and API services, rolling back automatically on error alarms | Prevent | Platform team | Medium | 2027-01-15 | |
| AI-13 | Ship new request checks in report-only mode first: log failures without rejecting, then enforce | Prevent | App team | Medium | 2027-01-15 | |
| AI-14 | Status page or in-app banner to tell learners about an incident and its expected recovery | Recover | Platform team | Low | 2027-01-31 | |
