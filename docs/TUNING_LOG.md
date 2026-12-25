# Tuning log

What changed in the agent's instructions, tool descriptions or config, why, and what it did. Newest first.
Runs are named by run ID so they can be replayed (`python demo.py replay <run_id>`).

## 2026-12-22: Exception Desk team, before the full evaluation

Tuned while looking at seven cases (DESK-01, 02, 03, 07, 16, 27, 47). The scorecard reports the other 53 separately.

- **JSON replies lost their last bracket.** Nemotron 3.5 Super often leaves out the final `}`. The parser adds missing
  closing brackets and nothing else; any other fault is sent back to the model once.
- **Specialists asked too much:** 66 data calls in one short-stock case. Now at most 10 calls in 5 turns, and a repeated
  question gets the earlier answer.
- **Numbers were lost in the retelling.** A specialist described the computed split in words and the reviewer rebuilt it
  wrongly (DESK-03). Results of the calculation tools now go to the reviewer as they are.
- **One loose claim sank a right proposal** (DESK-02, DESK-07). A claim whose evidence ID is not real is now removed and
  recorded, instead of sending the whole case to a person. The scorecard counts these claims.
- **A rough amount misled the reviewer.** The detector's estimate was compared with the exact one, so models no longer
  see it.
- **The models wrote pounds.** The prompt now says that money is in US dollars.
- **Effect:** DESK-02, 03 and 07 had each gone to a person without need. After the changes all seven cases were right on
  the first look, at about 42k tokens per case. A smoke run of six cases before them had used about 74k; the two sets
  differ, so read that as a direction and not a measurement. These tuning runs were not kept.

## 2026-12-21: first supervisor config

- **Change:** the supervisor exposes only the five MCP tools (`ToolsConfig(enabled=[...])`).
- **Why:** with the adapter's defaults the model also saw Deep Agents' built-in `ls`, `read_file`,
  `write_file`, `edit_file`, `delete`, `glob`, `grep` and `task` tools (seen in the ATOF llm request
  during the streaming probe). A filesystem-writing tool is out of scope and a risk.
- **Effect:** the model's tool list is the five FieldOps tools.

- **Change:** first instructions (backend/packs/fieldops/config.py): investigate first, rank causes with evidence,
  cite chunk IDs, draft only with LOTO and permit, never claim approval.
- **Effect (run-20261221-000928-d30…, `demo.py alert C-104`, manuals index not built yet):** called all five
  tools, ranked bearing wear first with telemetry and four prior WO IDs as evidence, drafted WO-24176 with
  status `awaiting_approval`, and said a planner must approve it. It said the manuals were unavailable instead
  of inventing citations. 60 s, about 49k tokens.
- **Open:** it called `search_manuals` before `get_telemetry`, against step 1 of the instructions; it retried
  `search_manuals` three times after errors. Revisit once the index exists (the errors were from the missing
  table) before changing the wording.
