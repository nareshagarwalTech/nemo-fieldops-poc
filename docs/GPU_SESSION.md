# GPU serving session (Stage 6): prepared, not run

Question: with the same weights on the same card, what does NIM give over plain vLLM, and how do both compare with
NVIDIA's hosted endpoint on latency? Results will go to `eval/results/lab/serving/` and `docs/decisions/DR-004-serving.md`.
Until then every mention of self-hosted serving in this repo is "designed, not built".

## The proposal (needs Naresh's "go")

| | |
|---|---|
| Machine | one `g6e.2xlarge` in us-east-2: one L40S with 48 GB, 8 vCPU, 64 GB |
| Price | $2.24208 an hour on demand (AWS price list, 2026-12-22), plus a 200 GB disk and one public address for the session |
| Time | about 2 hours, 3 at most |
| Cost | about $5, at most $7.50 |
| Month so far | see `docs/COST_LOG.md`, which also says whether FieldOps is on |
| Needs first | the quota "Running On-Demand G and VT instances" (`L-DB2E81BA`) raised from 0 to 8 in us-east-2: done, it reads 8 (checked 2026-12-25) |
| Model | `nvidia/nemotron-3.5-lightning-30b-a3b`, the small model the agents already use |
| Removal | `terraform destroy`, then a read-only check that nothing is left |

**Why this card and precision.** NVIDIA's support matrix (NIM for LLMs 2.1.8, read 2026-12-22) needs 66 GB on one card
for the full-precision weights and 32 GB for W4A16, and lists the L40S as verified for W4A16 on one card. The NVFP4
profile needs a Blackwell card. NVIDIA's model card says the published 4-bit checkpoint also runs through W4A16
kernels, so both servers load the same file. The first thing the session checks is that NIM really offers that profile
on this card (`results/nim-profiles.txt`). If it does not, stop there: the bill is under a dollar.

**What limits the cost.** The machine shuts itself down after 3 hours whatever happens, and a shutdown deletes it and
its disk. It accepts no connection from outside. Terraform refuses a longer time limit.

## Before (no cost)

1. The quota, "Running On-Demand G and VT instances" in us-east-2, is already 8.
2. The secret `fieldops/nvidia-api-key` must hold a personal key that may pull NIM containers. Accept the terms on the
   model's NGC page with the same account.
3. The prompt mix is committed: 64 requests from recorded Exception Desk traffic (`data/recordings/serving_prompts.jsonl.gz`).

## During

```bash
AWS_PROFILE=lonestar terraform -chdir=infra/gpu init
AWS_PROFILE=lonestar terraform -chdir=infra/gpu apply -var nvidia_key_secret=fieldops/nvidia-api-key
AWS_PROFILE=lonestar aws ssm start-session --region us-east-2 --target INSTANCE_ID
# on the machine:
sudo -i
aws s3 cp --recursive s3://$(cat /opt/session/bucket)/ /opt/session/ && cd /opt/session && chmod +x *.sh
nohup ./measure.sh > results/session.log 2>&1 &
```

`measure.sh` runs vLLM, then NIM, each with an empty cache and again with a full one, at 1, 2, 4, 8, 16 and 32
requests at once, three times, and saves to the bucket after every part. The hosted service gets one request at a time,
because the free key allows about 40 a minute: that gives its latency, never its throughput.

## After

```bash
aws s3 cp --recursive s3://BUCKET/results/ eval/results/lab/serving/
AWS_PROFILE=lonestar terraform -chdir=infra/gpu destroy -var nvidia_key_secret=fieldops/nvidia-api-key
AWS_PROFILE=lonestar aws ec2 describe-instances --region us-east-2 --filters Name=tag:Project,Values=exceptiondesk-gpu-session --query 'Reservations[].Instances[].State.Name'
AWS_PROFILE=lonestar aws ec2 describe-volumes --region us-east-2 --filters Name=tag:Project,Values=exceptiondesk-gpu-session
```

Then write DR-004, put the measured tokens a second into `docs/CAPACITY.md`, and add the actual charge to the cost log.

## Where the comparison is not equal

- NIM's container carries its own engine version; vLLM's is 0.27.1. A difference in speed may be the version.
- W4A16 on an L40S is not the precision NVIDIA tunes for. Newer cards may order the two differently.
- Three short runs on one machine show the size of a difference, not a small one.
