"""Pinned hosted NIM model IDs (checked against GET /v1/models on 2026-12-20; see docs/STACK_NOTES.md)."""

import os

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


def endpoints() -> dict[str, str]:
    """Model endpoints a run may choose. "hosted" is NVIDIA's; others come from CORE_ENDPOINTS="name=url,name=url"."""
    extra = [e.split("=", 1) for e in os.environ.get("CORE_ENDPOINTS", "").split(",") if "=" in e]
    return {"hosted": NIM_BASE_URL} | {name.strip(): url.strip() for name, url in extra}


def key_variable(endpoint: str) -> str:
    """The variable that holds an endpoint's key. NVIDIA's key is only ever sent to NVIDIA."""
    return "NVIDIA_API_KEY" if endpoint == "hosted" else f"CORE_ENDPOINT_KEY_{endpoint.upper()}"
