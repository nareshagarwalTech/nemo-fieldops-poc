# Interview questions and honest answers

Short answers to say aloud. Longer ones are in `docs/explain/` and `docs/decisions/`. The quizzes are added here once they
are done.

## The gaps, said first

**Have you run NIM in production?** No. I use NVIDIA's hosted models. I read the support matrix, chose a GPU and a format,
and wrote the scripts for one session that compares NIM with vLLM on the same card. It has not run yet, so I have no
serving numbers of my own.

**Is this connected to SAP or another ERP?** No. It is a mock with a contract that a real connector would need: every action
has an ID, is applied once, and is confirmed by an event. A real one adds sign-on, field mapping, locked records and slow
nights, and that is most of the work.

**Is there a desktop client?** No, only a web app. It reads one event stream, so another client would read the same one.

**Have you run this on a real cluster?** Only on Kubernetes in a virtual machine on my laptop. It proves the behaviour:
scaling on the queue, resuming after a kill, keeping customers apart. It does not prove node failures, network limits or
the cost of a cloud.

**Is the data real?** No. I invented it, with the answers. So the scores say how the system behaves on cases like these. A
plain program that knows the rules also solves all 60. The agents add reading and explaining, and that needs real, messy
cases to prove.

## Agents

**Why not one agent?** One agent is right when the steps are unknown. FieldOps is one. Here the steps are known, each part
needs different tools, and a person decides in the middle. A graph saves each step and can wait for days.

**Why LangGraph?** I built the team three ways. The graph, a plain loop and one agent on Fabric got 24, 23 and 22 of 24 right,
which is the same result. Then I killed each one in the middle of a case. Only the graph carried on from its last saved step.
For work that can simply start again, I would use the loop ([DR-003](decisions/DR-003-orchestration.md)).

**Which model, and why not the biggest?** I tested each step alone. The small model was perfect at triage and right in only 16
of 24 whole cases, so it does triage and the large one does the rest. The biggest was no more often right than the large one
([DR-001](decisions/DR-001-models.md)).

**What stops the model from acting?** It has no tool for it. It can only write a draft. Approval is a separate request that
checks the role, and the ERP step refuses an action without an approval.

**What if the model is wrong?** Code recomputes every number and checks every evidence ID. A failed check goes back once and
then to a person. The person sees the proof before deciding. The evaluation lists the misses.

**When is a rule better than a model?** When there is one right answer you can write down. Finding a short payment is a
subtraction.

## NVIDIA's stack

**What does Fabric give you?** One configuration to run an agent on a ready harness, with the model and the tools plugged in.
None of its adapters runs a plain LangGraph graph, so the exception team does not use it.

**What does NIM add over a raw inference server?** A tested container for each model and card, profiles that pick the format,
and one API. A raw server gives newer features sooner and more control. A hosted API gives neither control nor
operations work.

**What does NeMo Guardrails cover that code does not?** Open language: whether a question is off topic, or an answer unsafe.
Code is better for limits, roles and IDs, because there it is exact, instant and testable.

**Is a good prompt enough?** Nearly. It stopped 74 of 75 attacks. The one it missed gave out a bank account, on the third try of
the same request. NeMo Guardrails stopped all 75, and also turned away 22 of 75 good requests, because I had not tuned its
topic judge ([DR-002](decisions/DR-002-guardrails.md)).

## Running it

**A worker dies. What happens?** Its cases go back to the log. Another worker reads the last saved step and continues. A step
that was not finished runs again, so every step that writes is safe to repeat.

**How do you scale?** On cases waiting, and not on processor use. A worker mostly waits for the model. After a point the
model's request limit is the bottleneck, and more workers only make a longer queue somewhere else. My laptop cluster kept up
with 60 cases a minute, with recorded model answers. The free model key would be full at about 145 cases an hour.

**Tell me about a mistake you made.** My scoring gave the Fabric agent zero, because it looked for the answer in a step that this
version does not have. A zero looked too bad to be true, so I read the runs before I wrote the decision. The real score was
22 of 24. Now a test covers it.

**What would you replace at each layer?** The page `/under-the-hood` has 14 layers with what runs, how it works inside, three to
five options for each, my pick and when it would be wrong. The options are read from documentation and not tested here.

**What would you do first for production?** Sign-on from the company, a managed database with backups, network rules between
services, secrets from a vault, and a test set made from the customer's own closed cases.
