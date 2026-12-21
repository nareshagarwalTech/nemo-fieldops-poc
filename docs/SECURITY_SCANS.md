# Dependency and container scans

Run in CI on every pull request and push (`.github/workflows/ci.yml`); first run locally on 2026-12-21.

| Scan | Scope | Result | Action |
|---|---|---|---|
| `npm audit` | frontend, all deps | 0 vulnerabilities | none |
| `pip-audit` 2.10.0 | backend, 919 locked runtime packages | 1 advisory: `ragas` 0.4.3, PYSEC-2026-3046 (SSRF in the multi-modal faithfulness collections module), no fixed version | Accepted, listed here. `ragas` arrives only through `nemo-helix[nhx-evals-sdk]` for evaluation; the app never imports it and never passes user input to it. CI ignores this one ID so any new finding still fails. |
| `trivy` 0.77.0 image | container image vulnerabilities, HIGH and CRITICAL with a fix | first CI run: 0 in the Debian 13.8 base and every Python package | none |
| `trivy` 0.77.0 secrets | the repository files | runs in CI | The image-level secret scan is off: it flagged 9 example `gcp-service-account` blocks in docstrings of a third-party SDK in the venv, none of them real or ours. |

Pins are not changed to clear a finding without the owner's say-so (project rule); a high finding with a
fix is listed here with the proposed bump instead.
