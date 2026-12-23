"""The shared core. It never imports a pack."""

import os

# Several libraries here report usage to their makers unless told not to. This project sends nothing it was not asked
# to send, so the switches are set before any of them is imported. Set one to another value to change that.
for _name, _off in (
    ("DO_NOT_TRACK", "1"),
    ("NEMO_GUARDRAILS_NO_USAGE_STATS", "1"),
    ("NEMO_TELEMETRY_ENABLED", "false"),
    ("NVIDIA_USAGE_TELEMETRY_ENABLED", "false"),
):
    os.environ.setdefault(_name, _off)
