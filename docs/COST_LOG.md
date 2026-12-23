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
