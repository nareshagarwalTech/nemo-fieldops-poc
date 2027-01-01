# FieldOps and Exception Desk: project rules

## What this is
A two-domain agent platform POC plus a Decision Lab, all on synthetic data:
- FieldOps Copilot: maintenance triage on NVIDIA's NeMo stack (Fabric, Relay,
  Guardrails, Helix evals, Nemotron models on NIM), React UI, deployed on AWS
  (one Fargate task behind CloudFront). Built and working.
- Exception Desk: an agent team for supply chain and order-to-cash exceptions
  of an invented distributor, on the same platform core. Being built.
- Decision Lab: four bake-offs (models, orchestration, guardrails, serving)
  whose committed results back every "why X over Y" answer.

The current spec is docs/MASTER_PROMPT_V3.md. docs/MASTER_PROMPT.md is the
record of how FieldOps was built; where they disagree, V3 wins. Read V3,
docs/PHASE_NOTES.md and docs/STACK_NOTES.md before any work.

## Hard rules
- Synthetic data only. No real company names, client data or vendor manual text.
- No data, schema or wording derived from any real employer's or client's
  systems.
- Never write a secret to a file, log, test fixture or commit. NVIDIA_API_KEY
  comes from the environment locally and from Secrets Manager on AWS. Never
  print it, echo it, or ask me to paste it.
- No model has a tool that approves, applies or executes an action in any
  domain. Approval is an API endpoint for the right human role only (the
  planner role in FieldOps).
- NeMo Fabric, Relay, Helix and Guardrails changed recently. Do not write
  their API calls from memory. Check the installed package and the official
  docs first, and record what you confirmed in docs/STACK_NOTES.md. The same
  rule covers LangGraph, Redpanda, KEDA, Databricks, NIM containers and vLLM.
- Do not use nvidia-nat (NeMo Agent Toolkit). It reached end of life in
  December 2026.
- Pin every dependency to an exact version. Do not change pins unless asked.
- Schedule, budget and cut list: docs/MASTER_PROMPT_V3.md section 0A. From
  the end of Stage 3 onward, main is always demo-ready. All cloud spend stays
  under 50 US dollars a month (hard limit). If a stage overruns, say so and
  cut from the cut list in its order; never cut the "must ship" items.
- Python 3.12. TypeScript strict mode.
- Ask before any command that creates, changes or destroys AWS or Databricks
  resources. Every paid cloud action follows docs/MASTER_PROMPT_V3.md
  section 7.

## Always
- Every backend operation creates a span and carries trace_id and run_id.
  Code without tracing is incomplete.
- Every switch, metric tile and status chip uses <HelpTip> with an entry in
  src/help/help-content.ts. A unit test warns (does not fail) on missing ones.
- Write tests with the code. Run the full suite before calling a stage done.
- Numbers in the README or UI come from committed eval output, never invented.

## Workflow
- One stage at a time from docs/MASTER_PROMPT_V3.md (section 0B says how).
- Small commits with clear messages. Tag stage-N-done at the end of a stage.
- End each stage by updating docs/PHASE_NOTES.md and writing the explain-back
  file docs/explain/STAGE-N.md.
- If a NeMo API does not behave as documented, stop and report it. Do not
  work around it silently.

## Interface: Standard UI

Every screen follows the Standard UI design system. Use the `standard-ui` skill for any interface work.

- Colours, radii, shadows and type sizes come from tokens: `bg-card`, `text-muted-foreground`, `border-border`,
  `var(--primary)`. Never a raw colour or a Tailwind palette class such as `bg-blue-600`.
- `frontend/src/standard-ui/` is a copy of https://github.com/nareshagarwalTech/standard-ui. Do not edit it: change the design
  there and run its `scripts/sync.mjs`.
- Who does a step keeps one colour everywhere: AI model `violet`, safety check `success`, tool `primary`, person `orange`, system `muted-foreground`.
- `npm --prefix frontend run ui:check` lists anything that is not a token. Keep it at 0 errors.
