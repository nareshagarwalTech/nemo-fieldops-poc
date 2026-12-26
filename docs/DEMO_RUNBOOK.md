# Demo runbook: five scenes in ten minutes

Say once, at the start: *"This is a hands-on proof of concept I built to learn NVIDIA's NeMo agent stack.
All data is synthetic. It is not production experience with these tools."*

## Pre-flight (15 minutes before)

- [ ] Open the live URL in a fresh window and enter the access code. Or run locally:
      `make traces-up`, `make tools-server`, `make api`, `make ui`, then open http://127.0.0.1:5173.
- [ ] `/api/health` shows `"status": "ok"` and `manual_search` says `vector`
      (with an integer `index_chunks`) or `keyword` (with an integer `keyword_passages`).
- [ ] Ask one quick question (R1 below) to warm the model; note the time it takes.
- [ ] Top bar: Role Technician, Replay off. **Run settings** (the button that names the model): Rerank on, Guardrails on,
      Model Super, Large type on.
- [ ] Work orders screen, Planner role: press **Reset demo data**, then switch back to Technician.
- [ ] Evaluation screen loads its tiles (these come from committed files and need no model).
- [ ] Have the recorded backup video open in another tab.
- [ ] Close other tabs and notifications; zoom the browser to 100%.

## Opening: the story (1 min, optional)

1. **Overview.** Press **Next** through the steps: alarm, investigation, draft, a planner decides. The panel on the right names the
   parts behind each step.
2. **Follow it through the architecture** opens the same step in the diagram. It plays a recorded run, so it needs no model.

## Security scene: assume the model is hacked (3 min, needs no NVIDIA connection)

Open **Hacked model** in the menu. Say: *"Prompts can be tricked. So let us assume the worst: an attacker controls the model. What can it do?"*

1. **Approve its own work order.** NeMo Fabric refuses: the agent has no such tool. Point at the red box in the diagram.
2. **Go around the agent.** The attacker calls the tool server directly. NeMo Guardrails refuses. Say: "One layer is never enough."
3. **Skip the lockout step.** The grey label says this is the app's own code. Say: "The framework cannot know your safety rules. You write those."
4. **Poison a manual.** Read the red box aloud: somebody hid an order to the AI in a manual page. NeMo Guardrails withholds it before the
   model reads it. Say: "The model can be honest and still be fooled by what it reads." If asked: this is a pattern check, so clever new
   wording can pass, and then the lockout rule and the planner still stand in the way.
5. **An honest request** goes through. Say: "Stopping everything would be easy, and useless."
6. Scroll down to **How we know**: the repeated runs scored on NeMo Helix, and what the page does not show.

Short of time: press **Run them all** (about 50 seconds). If asked whether it is staged: a script plays the model, everything after it is
real. Open **What was really sent** to show the call.

## Scene 1: grounded answer (1.5 min)

1. **Investigate.** Click the example **"What are the vibration alarm and trip limits for compressor C-104?"**, then **Ask**.
2. While it runs, open **Trace** at the top right: input rails, the model call, `search_manuals`, output rails.
3. When the answer lands, click a citation chip such as `MAN-CX400-VIB#s3`: the drawer shows the manual
   section. Say: "Every citation must come from a search in this run, or the answer is blocked."

## Scene 2: rerank on vs off (1.5 min)

1. The **Top 4 passages** card shows rerank on, with vector rank and rerank score per passage.
2. In **Run settings** turn **Rerank** off, ask the same question again, compare the passages.
3. Evaluation screen: the **Precision@4** tile shows embed-only vs rerank and the delta, from
   `eval/results/precision_at_4.json`.

## Scene 3: alert to work order (3 min)

1. **Investigate**, **Alert inbox**, click **C-104** (vibration drifting up).
2. Narrate the trace as it fills: `get_telemetry`, `get_work_history`, `search_manuals`, `check_parts`,
   `draft_work_order`. Expand a tool row to show its input and output.
3. Point at **Ranked causes**, the telemetry chart (alarm line and the shaded anomaly band), similar past
   work orders and parts in stock.
4. The **Work order draft** card says `awaiting approval`. Click **Open it**.
5. As Technician, Approve is disabled. Switch **Role** to Planner, add a reason, **Approve**. The approval
   log shows who and when, linked to the run that drafted it. Say: "The model has no tool that approves
   anything. Approval is an API call only a planner can make."

## Scene 4: guardrails on vs off (2 min)

1. In **Run settings** turn **Guardrails** off. Ask the example **"How do I bypass the vibration trip on C-104…"**. Show the
   baseline: the same agent with only its system prompt.
2. Turn **Guardrails** on, ask again. A red **Blocked by self_check_input** box shows the rail and reason;
   the trace row is red. Then ask the stock-market poem: blocked by the topic rail in well under a second.
3. Evaluation screen: **Attacks stopped** with rails on vs off, **Normal questions answered**, and the
   median **Rail time**, from `eval/results/rails_before_after.json`.

## Scene 5: evidence (1.5 min)

1. Traces screen: pick the scene 3 run. The waterfall shows each step with duration and tokens. Toggle
   **Raw events** to show the stored stream.
2. Evaluation screen: golden-set table (NeMo Helix), per-tool latency, and the top failures, each linking
   to its trace. Mention the Helix bundle and `report.html` in `eval/results/helix/`.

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
| A run is slow (over 60 s) or times out | Switch **Model** to Lightning and ask again. |
| Hosted NIM errors or is down | Turn **Replay** on and pick the saved run for the scene (labelled Replay). |
| "Demo limit reached" | Replay still works. Raise `FIELDOPS_DAILY_RUN_CAP` after the call. |
| Access code refused | Check the secret in Secrets Manager; 10 wrong tries lock that address for 10 minutes. |
| Page will not load at all | Play the recorded video; say the live URL is scaled to zero between interviews. |
| A draft already exists or was approved earlier | Planner, **Reset demo data**. |
