# FieldOps Copilot: project rules

## What this is
A maintenance triage copilot POC on NVIDIA's NeMo stack (Fabric, Relay,
Guardrails, Helix evals, Nemotron models on NIM) with a React UI, deployed
on AWS (one Fargate task behind CloudFront). The full spec is docs/MASTER_PROMPT.md. Read it, docs/PHASE_NOTES.md
and docs/STACK_NOTES.md before any work.

## Hard rules
- Synthetic data only. No real company names, client data or vendor manual text.
- Never write a secret to a file, log, test fixture or commit. NVIDIA_API_KEY
  comes from the environment locally and from Secrets Manager on AWS. Never
  print it, echo it, or ask me to paste it.
- The model has no tool that approves or executes a work order. Approval is
  an API endpoint for the planner role only.
- NeMo Fabric, Relay, Helix and Guardrails changed recently. Do not write
  their API calls from memory. Check the installed package and the official
  docs first, and record what you confirmed in docs/STACK_NOTES.md.
- Do not use nvidia-nat (NeMo Agent Toolkit). It reached end of life in
  December 2026.
- Pin every dependency to an exact version. Do not change pins unless asked.
- The build has six days (docs/MASTER_PROMPT.md section 0A). If a task
  overruns, stop and say so; cut scope from the cut list, never quality of
  the five demo scenes.
- Python 3.12. TypeScript strict mode.
- Ask before any command that creates, changes or destroys AWS resources.

## Always
- Every backend operation creates a span and carries trace_id and run_id.
  Code without tracing is incomplete.
- Every switch, metric tile and status chip uses <HelpTip> with an entry in
  src/help/help-content.ts. A unit test warns (does not fail) on missing ones.
- Write tests with the code. Run the full suite before calling a phase done.
- Numbers in the README or UI come from committed eval output, never invented.

## Workflow
- One phase at a time from docs/MASTER_PROMPT.md.
- Small commits with clear messages. Tag phase-N-done at the end of a phase.
- End each phase by updating docs/PHASE_NOTES.md.
- If a NeMo API does not behave as documented, stop and report it. Do not
  work around it silently.
