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

## Running it

**A worker dies. What happens?** Its cases go back to the log. Another worker reads the last saved step and continues. A step
that was not finished runs again, so every step that writes is safe to repeat.

**How do you scale?** On cases waiting, and not on processor use. A worker mostly waits for the model. After a point the
model's request limit is the bottleneck, and more workers only make a longer queue somewhere else.

**What would you do first for production?** Sign-on from the company, a managed database with backups, network rules between
services, secrets from a vault, and a test set made from the customer's own closed cases.
