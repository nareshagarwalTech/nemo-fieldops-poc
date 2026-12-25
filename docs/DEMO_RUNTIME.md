# Demo for a runtime engineer: ten minutes

The story: agents are slow, stateful and expensive workers. Show what is saved, what survives a kill, what limits the
speed, and how one customer cannot take everything.

Say once, at the start: *"This runs on Kubernetes on my laptop, with recorded model answers. So it measures my system, and
not NVIDIA's service. The data is invented. It is not production experience with these tools."*

## Before the call (20 minutes)

- [ ] `make k8s-up`, then `make k8s-status`: every pod is ready.
- [ ] `make k8s-open` in a terminal of its own. http://127.0.0.1:8090/supplychain/scale shows **live**.
- [ ] Role "Platform admin".
- [ ] Press **1x**, wait for cases to finish, press **Stop**. The first cases after a start are slower.
- [ ] A second window has the laptop app open on **Scale**, which has the recorded experiments.
- [ ] Close heavy programs. The virtual machine uses 9 GB.

## The script

| Time | Do | Say | If it fails |
|---|---|---|---|
| 0:00 | **Architecture**: the diagram, then "How it scales" further down. | "A graph with a saved step after each node. Workers read an event log. Nothing about a case lives in a worker." | The page needs no cluster. |
| 1:30 | **Scale**, press **10x**. | "Cases wait in the log. KEDA adds workers on what is waiting, because agents mostly wait for the model and processors stay idle." | Recorded: **Ramp**. |
| 3:00 | When two workers are ready, press **Kill** on one. | "It had cases in work. Another worker takes them and continues from the last saved step." | Recorded: **Kill a worker**. |
| 4:30 | Point at **Resumed after a failure**. | "No case is lost and no action reaches the ERP twice. Each action has an ID made from its content." | Read the sentence above the recorded chart. |
| 5:15 | Recorded: the flood experiment. | "The large customer sends a hundred times its load. Each worker keeps slots for the other one." | It is a recording. |
| 6:15 | Recorded: broken messages, then the model's request limit. | "A message nobody can read is set aside with its reason. At the model's limit the queue grows and nothing breaks." | They are recordings. |
| 7:15 | **Evaluation.** | "A change ships only if this passes. We break a tool on purpose to prove the gate can fail." | The page reads committed files. |
| 8:00 | **Why this stack**, orchestration card, then serving. | "Same cases with a graph, a loop and a harness. Serving is designed and not measured, and it says so." | The page reads committed files. |
| 9:00 | `docs/CAPACITY.md`. | "Every input was measured here. The output is a plan and not a promise." | |
| 9:45 | Stop. | "Where do your agents keep their state today?" | |

## After the call

`make k8s-down` deletes the virtual machine. It asks first.
