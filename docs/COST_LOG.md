# Cost log

Limit: 50 US dollars a month, all cloud spend included. Every paid action gets a line, estimate first, actual after.

## Position on 2026-12-22

Read from AWS (read-only) and the AWS price list for us-east-2 (Ohio), 730 hours a month. No charge is billed here
yet: the account's budget still reports $0.00 for the month, which may be billing delay or credits.

| Item | Status | Monthly at list price |
|---|---|---|
| Fargate task, ARM64, 0.5 vCPU and 1 GB | running | $14.42 |
| Load balancer hours | running | $16.43 |
| Three public IPv4 addresses (one task, two load balancer) | in use | $10.95 |
| CloudFront, secrets, image storage, logs, load balancer traffic | on | about $2, from the runbook, not re-measured |
| **FieldOps, always on** | | **about $44** |
| FieldOps, scaled to zero | | about $2, from the runbook |
| Another project in this account: 40 GB disk and one reserved address, instance stopped | kept | $6.85 |
| **Account total while FieldOps is on** | | **about $51** |

The README said $37 until Stage 0. The difference is the load balancer's two public addresses, which that estimate
left out.

## Sessions and changes

| Date | What ran | Hours | Estimated | Actual |
|---|---|---|---|---|
| 2026-12-22 | Stage 0 checks: read-only AWS calls, hosted NVIDIA endpoints on the developer key | - | $0 | $0 expected; not yet billed |
| 2026-12-22 | FieldOps moved to image `39e354d9e845`, then scaled to zero at Naresh's request | - | $0 more; saves about $42 a month while off | not yet billed |
| 2026-12-22 | Databricks trial: 3 pipeline updates and about 10 minutes of a 2X-Small warehouse (4 DBU an hour, about $0.70 a DBU) | under 0.5 | under $5 of trial credits, no card attached as far as we know | not yet reported |
| 2026-12-23 | Stages 3 to 7: local cluster on the Mac, hosted NVIDIA endpoints on the developer key. The GPU session was prepared and not run. | - | $0 | $0 expected |
| 2026-12-24 | FieldOps turned back on at Naresh's request, same image `39e354d9e845`. Budget reads $0.00 so far this month. | on until told otherwise | about $1.45 a day, so about $10 to 31 December | not yet billed |
| 2026-12-24 | FieldOps moved to image `4ef52d42c8ae` with Naresh's yes: adds the Assets page and the recorded Exception Desk cases. Same task size, same address. | on until told otherwise | $0 more | not yet billed |
| 2026-12-24 | FieldOps scaled to zero at Naresh's request (public address, load balancer and alarm removed, task stopped 23:50 CST). Image `4ef52d42c8ae`, secrets and logs kept. | - | saves about $42 a month while off | not yet billed |
| 2026-12-25 | FieldOps turned back on at Naresh's request, same image `4ef52d42c8ae`, new address. AWS reports $0.00 for December so far. | on until told otherwise | about $1.45 a day, so about $10 to 31 December | not yet billed |
| 2026-12-25 | FieldOps moved to image `3a704f7b972e` with Naresh's yes: the redesigned screens. Same task size, same address. | on until told otherwise | $0 more | not yet billed |
| 2026-12-25 | FieldOps moved to image `13056a187310` with Naresh's yes: the "Hacked model" page, the access-code fix and the replay timer fix. Same task size, same address. | on until told otherwise | $0 more | not yet billed |
| 2026-12-25 | FieldOps moved to image `acc743b09730` with Naresh's yes: the poisoned manual and note checks, and the Exception Desk payment-note fix. Same task size, same address. | on until told otherwise | $0 more | not yet billed |
| 2026-12-25 | FieldOps moved to image `8c5f2af21a14` with Naresh's yes: the "Under the hood" page. Same task size, same address. | on until told otherwise | $0 more | not yet billed |

**Position on 2026-12-24.** The other project now has a second stopped machine. The two keep 100 GB of disk and two reserved
addresses, about $15 a month at list price ($0.08 per GB, $0.005 per address hour). With FieldOps on for a full month the account
would come to about $59, over the $50 limit. December stays under it, because FieldOps was off for part of the month.
