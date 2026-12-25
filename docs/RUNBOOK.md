# Runbook: FieldOps Copilot on AWS

One Fargate task (ARM64, 0.5 vCPU / 1 GB) behind an ALB that only CloudFront can reach. The image holds
the built React app, the FastAPI API and the MCP tool server; the vector index, seeded SQLite, replay runs
and eval results are baked in. Secrets come from Secrets Manager at task start. Terraform state is local
(`infra/terraform.tfstate`, gitignored): keep a backup copy outside the repo.

Everything here runs from your Mac with your own AWS credentials. No step needs Claude to see a secret.

## First deploy

1. Check the account and region:
   ```bash
   aws sts get-caller-identity
   ```
2. Create `infra/terraform.tfvars` (gitignored) with the alert email and, if the account already has a
   budget, `create_budget = false`:
   ```hcl
   alarm_email = "you@example.com"
   ```
3. Review the plan, then apply:
   ```bash
   terraform -chdir=infra init
   terraform -chdir=infra plan -out=tfplan
   terraform -chdir=infra apply tfplan
   ```
4. **Paste the secrets by hand** in the AWS console, Secrets Manager, for each name in
   `terraform -chdir=infra output secrets_to_fill`. Choose "Plaintext" and paste only the value:
   - `fieldops/nvidia-api-key`: your NVIDIA API key.
   - `fieldops/demo-access-code`: the code you will give interviewers.
   - `fieldops/session-signing-key`: any random string of 40 or more characters
     (for example `openssl rand -hex 32`, run in your own terminal).
5. Confirm the SNS email subscription (AWS sends a confirmation mail).
6. Build, push and roll out:
   ```bash
   make deploy
   ```
   The service shows failed tasks until steps 4 and 6 are done; that is expected.

## Deploy a new version

Commit, then `make deploy`. The image tag is the short git SHA. The script waits for the service to be
stable and runs `scripts/smoke_live.py` against the live URL (health, manual search works, access code required,
API closed without a token, UI served, security headers).

**Run Terraform only from an up-to-date main.** `REPLAY_ONLY`, which keeps Exception Desk to recorded runs on the public site, is set in
`infra/main.tf`. An older checkout does not have it, and applying from there would let visitors start live cases.

## Roll back

```bash
aws ecr describe-images --repository-name fieldops --query 'sort_by(imageDetails,&imagePushedAt)[].imageTags' --output text
make rollback TAG=<earlier sha>
```

The ECS deployment circuit breaker also rolls back on its own if a new task never becomes healthy.

## Rotate the NVIDIA key

1. Create a new key at build.nvidia.com and paste it into `fieldops/nvidia-api-key` in the console
   (Secrets Manager, "Retrieve secret value", "Edit").
2. Restart the task so it reads the new value:
   ```bash
   aws ecs update-service --cluster fieldops --service fieldops --force-new-deployment
   ```
3. Revoke the old key at build.nvidia.com.

The demo access code and session key rotate the same way. Rotating the session key signs everyone out.

## Scale to zero (days with no interview)

```bash
terraform -chdir=infra apply -var enabled=false
```

This sets the service to zero tasks and removes the ALB, the CloudFront distribution and the 5xx alarm.
ECR, secrets, logs and roles stay (cents per month). `-var enabled=true` brings it back with a **new**
CloudFront URL (CloudFront takes 5 to 15 minutes to deploy). Then run `make deploy` or wait for the task.

Afterwards, check that no task is left. On 2026-12-24 the service showed zero desired tasks, but the old task was still running
more than 25 minutes later and had to be stopped by hand:

```bash
aws ecs list-tasks --cluster fieldops
aws ecs stop-task --cluster fieldops --task <task id>
```

## Destroy everything

Check first, then destroy only when you mean it:

```bash
terraform -chdir=infra plan -destroy
terraform -chdir=infra destroy
```

Secrets go into a 7-day recovery window; delete them at once with
`aws secretsmanager delete-secret --secret-id fieldops/nvidia-api-key --force-delete-without-recovery`
(and the same for the other two) if you want them gone now.

## Where to look

- Logs: CloudWatch log group `/ecs/fieldops` (JSON lines with trace_id and run_id; secrets are redacted).
- Traces in the app: the Traces screen (per-run waterfall from the run store).
- Alarm: `fieldops-5xx` emails you on more than 5 server errors in 5 minutes.
- Cost: the `fieldops-monthly` budget emails at 80% forecast and 100% actual of the monthly limit.

## Cost (us-east-1, list prices, always on)

| Item | Approx. per month |
|---|---|
| Fargate ARM64, 0.5 vCPU / 1 GB, 730 h | about $14 |
| ALB (hours plus light LCU use) | about $17 |
| Public IPv4 address for the task | about $3.65 |
| CloudFront, ECR, Secrets Manager (3), CloudWatch logs | about $2 |
| **Total** | **about $37** |

Scaled to zero, the remainder is ECR storage, secrets and logs: about $2 a month. Hosted NIM calls are
billed by NVIDIA, not AWS. Check current prices before relying on these numbers.
