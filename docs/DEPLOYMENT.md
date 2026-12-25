# Deployment decision

**Exception Desk is shown from the laptop, with recorded runs as the backup. Nothing new is created in the cloud.** This is the
default from the plan, and it is Naresh's to change.

| Part | Where | Cost a month |
|---|---|---|
| Exception Desk, live | the laptop, with the free model key | $0 |
| Exception Desk, recorded runs | any copy of the app with Replay on. It needs no model, no database server and no cluster | $0 more, where the app already runs |
| Scale runtime | Kubernetes on the laptop. Its experiments are also recorded | $0 |
| FieldOps on AWS, with the recorded Exception Desk cases | the public address. Whether it is on, and which version runs, is in `COST_LOG.md` | about $44 on, about $2 off |

**Why not put the cluster in the cloud?** It would show the same behaviour, and the control plane of a managed cluster alone (Amazon EKS)
costs about 73 dollars a month, which is over the 50 dollar limit ([price](https://aws.amazon.com/eks/pricing/), read on 2026-12-23). The point of the demo is what happens when a worker dies, and that is the same here.

**What visitors can do on the public address:** everything in FieldOps, behind the access code and its daily limit. Exception Desk
shows its recorded cases, results and experiments, and nothing in it can be started or approved. The server decides this
(`REPLAY_ONLY=supplychain` in `infra/main.tf`) and refuses every other request with a 403. The screens then hide the buttons.

**Checked on 2026-12-24, before any deployment:** the image was run on the laptop with the limits of the AWS task (half a processor,
1 GB). It answered after 4 seconds, all pages opened without an error, and real FieldOps investigations finished with a draft. Memory
peaked at 390 MB, so the task does not need to grow and the monthly cost stays the same.

The separate portal for all demos is planned on an x86 machine, so the image must be built for that processor.
