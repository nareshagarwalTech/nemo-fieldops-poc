"""Pinned hosted NIM model IDs (checked against GET /v1/models on 2026-12-20; see docs/STACK_NOTES.md)."""

NIM_BASE_URL = "https://integrate.api.nvidia.com/v1"
NIM_RETRIEVAL_BASE_URL = "https://ai.api.nvidia.com/v1/retrieval"

# Supervisor. Tool calling verified. Served under the name nemotron-3.5-super-120b-a12b.
CHAT_MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
# Faster fallback for the model switch and for when the supervisor is slow. Tool calling verified.
CHAT_MODEL_FAST = "nvidia/nemotron-3.5-lightning-30b-a3b"

# Provisional: listed for this key but DEGRADED on hosted NIM on 2026-12-20. Re-verify in Phase 1.
EMBED_MODEL = "nvidia/nemotron-3.5-embed-1b"
RERANK_MODEL = "nvidia/nemotron-3.5-rerank-1b"

# Safety models for Phase 4 (listed for this key; jailbreak detection model still to confirm).
CONTENT_SAFETY_MODEL = "nvidia/llama-3.1-nemotron-safety-guard-8b-v3"
TOPIC_CONTROL_MODEL = "nvidia/llama-3.1-nemoguard-8b-topic-control"
PII_MODEL = "fastino/gliner2-pii"
