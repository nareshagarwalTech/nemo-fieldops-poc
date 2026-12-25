# Dependency and container scans

Run in CI on every pull request and push (`.github/workflows/ci.yml`); first run locally on 2026-12-21.

| Scan | Scope | Result | Action |
|---|---|---|---|
| `npm audit` | frontend, all deps | 0 vulnerabilities | none |
| `pip-audit` 2.10.0 | backend, 919 locked runtime packages | 1 advisory: `ragas` 0.4.3, PYSEC-2026-3046 (SSRF in the multi-modal faithfulness collections module), no fixed version | Accepted, listed here. `ragas` arrives only through `nemo-helix[nhx-evals-sdk]` for evaluation; the app never imports it and never passes user input to it. CI ignores this one ID so any new finding still fails. |
| `pip-audit` 2.10.0, 2026-12-23 | backend, 232 locked runtime packages | the `ragas` advisory, and a new one: `pillow` 13.0.0, CVE-2026-137940, no fixed version | Accepted by Naresh on 2026-12-24, listed here. `pillow` arrives through `nemoguardrails` (fastembed) and `ragas`. A crafted TIFF can crash a program that runs an ImageMath division on it. Our code never imports `pillow` and takes no images from users. CI ignores this one ID. Remove the exception when a fixed version is released. |
| `trivy` 0.77.0 image | container image vulnerabilities, HIGH and CRITICAL with a fix | first CI run: 0 in the Debian 13.8 base and every Python package | none |
| `trivy` 0.77.0 secrets | the repository files | runs in CI | The image-level secret scan is off: it flagged 9 example `gcp-service-account` blocks in docstrings of a third-party SDK in the venv, none of them real or ours. |

Pins are not changed to clear a finding without the owner's say-so (project rule); a high finding with a
fix is listed here with the proposed bump instead.

The image and secret scans passed again in CI on 2026-12-23, with the Exception Desk code in the image.

## Access and secrets in the new services

`backend/tests/test_hardening.py` calls every route without a session and expects a refusal, checks that an analyst cannot send load or
stop a worker, and checks that no service writes a password, a run token or a model key to its log.

## Found by review: the attempt limit could be walked around (fixed 2026-12-25)

The limits on access-code tries and on runs per address took the first entry of `X-Forwarded-For`. CloudFront keeps what the
visitor sent and adds the real address after it ([AWS documentation](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/RequestAndResponseBehaviorCustomOrigin.html#RequestCustomIPAddresses)),
so a new made-up address per request gave a new allowance. In a local test, 50 of 50 tries passed a limit of 10.

- The address is now read from the end of the header, past our own two proxies (`FIELDOPS_TRUSTED_PROXIES=2` in Terraform). Without
  that setting the header is ignored.
- IPv6 addresses count per /64 network, because one customer usually holds a whole one.
- Not covered: somebody with many real addresses. The access code must be long enough to hold on its own.
