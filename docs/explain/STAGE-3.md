# Stage 3 explained: the exception team

## What we built

A team of agents that takes one exception, collects proof, and proposes one action. Code checks the numbers. A person
decides. Plain code then sends the action to the ERP, once.

```
 exception
    |
  triage (small model) --not sure--> asks the large model
    |
  planner
    |------------------|-------------------|
  data analyst    policy researcher     logistics       read only, each with its own few tools
    |------------------|-------------------|
  reviewer <---- one more look, if proof is missing
    |
  code checks: recompute the numbers, limits, evidence IDs
    |                     \
  draft                    escalate, or close with no action
    |
 == wait for a person ==   (saved; nothing is running)
    |
  apply once --> ERP confirms --> closed
```

To redraw it: one line down, a fan of three in the middle, a loop back from the reviewer, and a thick line where a person
decides. No model works below that line.

## Why this and not the alternatives

- **A graph (LangGraph), not one free agent.** The steps are known, so we draw them. We get a saved state after each step,
  a wait that can last days, and a retry from the last step. A free agent wins when nobody can say the steps in advance:
  FieldOps works that way, on NeMo Fabric. A plain loop is enough for a short job that can start over. The measured
  comparison is `docs/decisions/DR-003-orchestration.md`.
- **LangChain, LangGraph, a harness, or nothing.** LangChain gives model and tool adapters. LangGraph gives state, waiting
  and resuming. A harness such as Deep Agents gives a ready agent with planning built in. The desk uses LangGraph and a
  small model client of its own, and does not need LangChain's agents.
- **Where NVIDIA's parts fit.** Fabric runs a harness from one configuration. Relay records what it did. Helix scores it.
  Guardrails checks text and tool calls. None of Fabric's adapters runs a plain LangGraph graph, so the desk makes its
  own spans in the same trace format and uses Helix and Guardrails directly.
- **A tool gateway, not direct calls.** Each specialist gets a signed token with its role and tenant. The gateway refuses a
  tool outside the role, adds the tenant itself, and logs each call. Direct function calls are simpler, and right for one
  agent with safe tools.
- **Code for sums, a model for reading.** The credit amount, the stock split and the rescue cost are recomputed in code. A
  model reads the contract and explains.
- **Which protection is code and which is a rail.** Limits, roles and evidence IDs have one right answer, so they are code.
  Text in the data that tries to give orders is screened by patterns before a model sees it, and shown to the person.
  Guardrails checks the draft's arguments. A classifier wins for attacks that no pattern describes.
- **Approval outside the model.** Approving is a web request that needs the right role, and a credit above a limit needs two
  people. No agent has a tool for it, so no wording can reach it.

## Numbers to remember

| Number | From |
|---|---|
| Right action with the right numbers in 60 of 60 cases. An earlier full run had 59, so read it as "one miss or none" | `eval/results/desk/scorecard.json` |
| 55 of 60 right on the first look; the checks sent the other five back | the same file |
| 0 actions without the right person's approval | the same file |
| 53 seconds to a proposal at the median, 85 seconds for 95% | the same file |
| 4 of 201 claims had no valid evidence, and none of them reached a person | the same file |

## What broke and how we found it

- **An event vanished.** After a run continued, the screen showed "Confirmed" before anyone approved. Continued runs numbered
  their events by counting the stored ones. Heartbeats take a number but are not stored, so new events overwrote old ones.
  A replayed recording showed it. Numbers now continue from the highest one.
- **One specialist made 66 data calls** for a short-stock case. It now has at most ten, and the stock split is one tool.
- **A library sent usage statistics** to its maker when it loaded. We saw the address in a blocked network request. All such
  reporting is off, before any library loads.
- **The test that proves the test can fail had proved nothing.** It broke a tool on purpose and expected the check to fail. It
  "failed" because the script crashed. After that repair it passed, because the model ignored the note that its tools were
  offline. Now the tools really refuse, all six cases miss, and a crash has a different exit code.
- **Two demo scenes did not show what their titles said.** The app starts a case when it is detected, and the evaluation
  starts it later, when more is known. We chose other cases.

## Live-change exercise

Lower the credit limit that needs a second approver, and show that a case which needed one person now needs two. Files:
`backend/packs/supplychain/policy.py`, `backend/packs/supplychain/approvals.py`
and `backend/tests/test_desk_approvals.py`. Which test must change, and which must not?

## Quiz

Five questions, one at a time. Questions and model answers are added here afterwards.
