# Tuning log

What changed in the agent's instructions, tool descriptions or config, why, and what it did. Newest first.
Runs are named by run ID so they can be replayed (`python demo.py replay <run_id>`).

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
