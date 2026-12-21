# Dependency and container scans

Run in CI on every pull request and push (`.github/workflows/ci.yml`); first run locally on 2026-12-21.

| Scan | Scope | Result | Action |
|---|---|---|---|
| `npm audit` | frontend, all deps | 0 vulnerabilities | none |
| `pip-audit` 2.10.0 | backend, 919 locked runtime packages | 1 advisory: `ragas` 0.4.3, PYSEC-2026-3046 (SSRF in the multi-modal faithfulness collections module), no fixed version | Accepted, listed here. `ragas` arrives only through `nemo-helix[nhx-evals-sdk]` for evaluation; the app never imports it and never passes user input to it. CI ignores this one ID so any new finding still fails. |
| `trivy` 0.77.0 | container image, HIGH and CRITICAL with a fix | runs in CI (`image` job); not run locally (no trivy on this Mac) | |

Pins are not changed to clear a finding without the owner's say-so (project rule); a high finding with a
fix is listed here with the proposed bump instead.
