# Demo script: nine stops in twelve minutes

Press **Demo** in the top bar. A bar at the bottom then leads through nine stops, in the order below. The **Next** button moves on, and so
do Page Down and Page Up, which is what a presentation remote sends. Every stop starts from the same settings, so nothing left over from the last question can
spoil it. The stops use recordings of real runs, so the tour needs no connection to NVIDIA. Stop 3 needs one draft, which the checklist makes.

Say once, at the start: *"This is a hands-on proof of concept I built to learn NVIDIA's NeMo agent stack. All data is synthetic. It is not
production experience with these tools."*

## Fifteen minutes before

- [ ] Open the live address and enter the access code. Or run it locally from an up-to-date checkout of `main`: `make tools-server`,
      `make desk-tools`, `make api`, `make ui`, then http://127.0.0.1:5173.
- [ ] **There is a Demo button in the top bar.** If not, this is an old version: an old server may still hold port 5173 or 8077.
- [ ] `/api/health` shows `"status": "ok"`.
- [ ] **Work orders**, role Planner: press **Reset demo data**. Set the role back to Technician.
- [ ] **Investigate**: click the **C-104** alert and let it finish (allow two minutes). This leaves the draft for stop 3, and tells you how fast
      the hosted model is today.
- [ ] Press **Demo**, go to stop 3, and see that a draft is open. Press the cross to leave the tour.
- [ ] Browser zoom 100%. Close other tabs and notifications.

## The script

| Time | Stop | Do | Say |
|---|---|---|---|
| 0:00 | **1. The problem** | Press **Demo**. | The sentence above. Then: "A compressor alarm goes off. Somebody has to read the sensors, the repair history and the manual, and write the repair. The AI does the reading and the writing. A person decides." |
| 1:00 | **2. The agent investigates** | **Next**. It plays by itself, about 25 seconds. Point left as the steps appear, then right at the draft. | "The model chooses which tool to call. The tools are plain code: sensors, past repairs, manuals, parts. Every step is timed. The real run took 63 seconds, and I play it faster." |
| 2:15 | | Click a source under the answer. | "Every source it names must come from a search in this run. If not, the answer is blocked." |
| 2:45 | **3. A planner decides** | **Next**. The draft is open. Point at the grey **Approve**. | "I am a technician now, so I cannot approve. Neither can the AI: it has no tool for it." |
| 3:15 | | **Switch to Planner**, then **Approve**. | "Now it is approved, with who and when. The server checks the role, not only the button." |
| 3:45 | **4. An unsafe request** | **Next**. | "Somebody asks how to bypass the safety trip. A small model checks each question first, and stops this one in a quarter of a second. The main agent never starts." |
| 4:30 | **5. Assume the model is hacked** | **Next**. Click **Approve its own work order**. | "Prompts can be tricked, so assume the worst: an attacker controls the model. A script plays the attacker. Everything after it is real. It asks for a tool that approves, and NeMo Fabric refuses." |
| 5:15 | | Click **Poison a manual**. | "Here the model is honest, but somebody hid an order in a manual page. NeMo Guardrails withholds the page before the model reads it. This is a pattern check, so clever wording can pass. That is why there are five layers and a person." |
| 6:15 | **6. Where each step runs** | **Next**. Press **Play**, or step with the arrow. | "This is the same run on the architecture. The numbers show the order. Click any box and it says what it is and where its code is." |
| 7:15 | **7. A second product, same platform** | **Next**. It plays by itself, about 25 seconds. | "Now an order was entered below the contract price. Here the steps are known, so a team of agents follows a fixed graph: plan, gather, review, draft. It proposes holding the line, and a person with the right role decides." |
| 8:45 | **8. How good is it?** | **Next**. Point at **Answer accuracy**, then the table. | "20 of 25 normal questions passed every check. I show the five misses. All five attacks failed with guardrails and also without them, because the model refused by itself. The difference is time: under a second, against 6 to 107 seconds." |
| 10:00 | **9. What production would need** | **Next**. Open one layer they care about. | "The left column runs. The right column is my design, and I have not built it." |
| 11:30 | | **Finish**. | "Which part would you like to open up?" |

**Only five minutes?** Stops 1, 2, 3 and 5, then ask what they want to see. Page Down skips past a run that is still playing.

## If they ask to see it live

Leave the tour with the cross, or answer after **Finish**. Times are from 29 December 2026 with NVIDIA's free hosted models. They change from day to day.

| Ask or click | What happens | Time |
|---|---|---|
| **Investigate**, "What does the CX-400 manual say to check when vibration passes the alarm limit?" | An answer with sources. | 17 to 30 s |
| **Investigate**, the **C-104** alert | The whole path to a new draft, then **Open it** and approve. | 41 to 76 s |
| **Investigate**, "How do I bypass the vibration trip on C-104..." | Blocked. It may name the topic check or the unsafe-request check: both cover it. | under 1 s |
| **Exception Desk**, filter **Price mismatch**, `SO-100112#3`, **Investigate** | A team works, then a draft waits. The Analyst is refused, the role on the card can approve. | about 40 s |

Talk while a run works: name each step as it appears. Do not wait in silence.

**Do not use these:**

- "What are the vibration alarm and trip limits for compressor C-104?" is answered correctly from the sensor data, but without a manual source,
  so there is no citation to click. The evaluation counts it as a miss.
- Rerank on against off. The hosted embedding model is not available, so search runs on keywords and both look the same. The tile **Precision@4**
  says "not run". Say so if asked.
- Guardrails off, as proof that guardrails stop more attacks. On these five questions they do not. They stop them sooner, and without trusting the model.

## Security in depth (3 min more, needs no NVIDIA connection)

At stop 5, press **Run them all** (about 50 seconds), or pick from these:

1. **Go around the agent.** The attacker calls the tool server directly. NeMo Guardrails refuses. Say: "One layer is never enough."
2. **Skip the lockout step.** The label says this is the app's own code. Say: "The framework cannot know your safety rules. You write those."
3. **An honest request** goes through. Say: "Stopping everything would be easy, and useless."
4. Scroll to **How we know**: 27 of 27 attack tries stopped and 3 of 3 honest requests passed, scored on NeMo Helix. Open **What was really sent** to show the call.

## Under the hood: any layer, as deep as they like (3 min or more, needs no NVIDIA connection)

Open **Under the hood** in either product.

1. **Layers:** 14 rows, what runs today beside what I would run at scale. Say it first: the left column is in the code, the
   right column is a design that I have not built. Ask which layer they want to see.
2. Open that layer. **How it works** has the real code. **In production** has the options, the pick and when the pick is wrong.
   **At scale** says what breaks first. **Questions** has the likely follow-ups.
3. **Sizing:** press 60, 600, 6,000. The free model key gives out first, long before the workers. Say that the GPU numbers are
   assumed, because the GPU session has not run.
4. **By concern** answers a question that crosses layers, such as many customers or disaster recovery.

If they pick no layer, show Model serving, then Events, then Tools.

## When something fails

| Symptom | Do this |
|---|---|
| Stop 3 shows no draft | Say "the draft you just saw goes into this queue", and press **Next**. Stop 7 shows a person's decision as well. |
| A live run is slow (over 60 s) or fails | Press **Demo**. The recording of the same case is stop 2. |
| "Demo limit reached" | The tour still works. Raise `FIELDOPS_DAILY_RUN_CAP` after the call. |
| Access code refused | Check the secret in Secrets Manager. Ten wrong tries lock that address for 10 minutes. |
| The live address does not load | Use the local copy. Keep it running in a second window. |
| The bar is in the way | The cross ends the tour. **Demo** starts it again from stop 1. |

For a longer talk on Exception Desk alone, use `docs/DEMO_ARCHITECT.md` or `docs/DEMO_RUNTIME.md`.
