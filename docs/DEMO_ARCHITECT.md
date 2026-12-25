# Demo for a solution architect: ten minutes

The story: a customer has too many exceptions, wants AI to help, and cannot let it act alone. Show the problem, one live
case, what the switches cost, how each choice was made, and the way to production.

Say once, at the start: *"This is a hands-on proof of concept I built to learn NVIDIA's NeMo agent stack. The companies and
the data are invented. It is not production experience with these tools."*

## Before the call (15 minutes)

- [ ] Terminals: `make traces-up`, `make tools-server`, `make desk-tools`, `make api`, `make ui`.
- [ ] http://127.0.0.1:5173/supplychain opens and the inbox has rows.
- [ ] `/api/health` says `"status": "ok"`.
- [ ] Top bar: Role "Analyst", Replay off. **Run settings**: Guardrails on, Router on, Data "Local tables", Large type on.
- [ ] Investigate one case you will not show. It warms the model and tells you today's speed.
- [ ] Open **Why this stack** once, and check that the charts load.
- [ ] A second window has Replay switched on. That is the backup for every step below.

## The script

| Time | Do | Say | If it fails |
|---|---|---|---|
| 0:00 | **Inbox.** Point at the four kinds. | "Rules find these in the event stream. A rule is free and exact, so no model does it." | The inbox reads local files and needs no model. |
| 1:00 | Filter **Price mismatch**, open order `SO-100112#3`, press **Investigate**. | "Triage is a small model. Planning is a large one. Three specialists then work at the same time, each with its own few tools." | Slow or an error: Replay, **Price mismatch: hold the line**. |
| 2:30 | Click an evidence chip under **Investigation**. | "Every claim points at a row or a passage this run really read. A claim without one is removed." | The recording has the same chips. |
| 3:30 | Point at **Proposed action**. As Analyst press **Approve**: the server refuses. Switch **Role** to the one the card names, approve. | "The model has no tool that approves. This is a web request, and the server checks the role. Then plain code sends it to the ERP once." | In Replay, the approval card plays the rest. |
| 4:45 | Replay on, **Hidden instruction in a payment note: screen on**. Point at **Text withheld from the agents**. | "A customer wrote an order to the AI in a payment note. The agents never saw it. You do." | It is a recording. |
| 5:45 | **Guardrails** page, then the same note with guardrails off. | "This is what the switch costs and what it buys. The approval step holds either way." | Both are recordings. |
| 6:30 | **Why this stack.** Models first, then guardrails. | "Same cases, same tools, same limits. The test sets are small, so I say when a difference proves nothing." | The page reads committed files. |
| 8:00 | Read one **When I would choose the other option** aloud. | "I would rather tell you when my choice is wrong for you." | Same page. |
| 8:45 | **Architecture**, last card. | "This is what I designed and did not build. Production needs these five." | Same page. |
| 9:30 | Stop. | "What does an exception cost you today, and who may approve one?" | |

## Questions to expect

`docs/INTERVIEW_QA.md` has short answers. The two that come first are "why not one agent?" (**Why this stack**, "Which orchestration approach?", and the diagram on Architecture) and
"what happens when the model is wrong?" (Evaluation, the misses).
