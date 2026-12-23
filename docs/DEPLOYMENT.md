# Deployment decision

**Exception Desk is shown from the laptop, with recorded runs as the backup. Nothing new is created in the cloud.** This is the
default from the plan, and it is Naresh's to change.

| Part | Where | Cost a month |
|---|---|---|
| Exception Desk, live | the laptop, with the free model key | $0 |
| Exception Desk, recorded runs | any copy of the app with Replay on. It needs no model, no database server and no cluster | $0 more, where the app already runs |
| Scale runtime | Kubernetes on the laptop. Its experiments are also recorded | $0 |
| FieldOps on AWS | built, and switched off at the moment | about $44 on, about $2 off (`COST_LOG.md`) |

**Why not put the cluster in the cloud?** It would show the same behaviour, and the control plane of a managed cluster alone (Amazon EKS)
costs about 73 dollars a month, which is over the 50 dollar limit ([price](https://aws.amazon.com/eks/pricing/), read on 2026-12-23). The point of the demo is what happens when a worker dies, and that is the same here.

**What a public address would need:** a home for the app, and Replay as the only mode for visitors, so that nobody spends the model
key. The separate portal for all demos is planned on an x86 machine, so the image must be built for that processor.
