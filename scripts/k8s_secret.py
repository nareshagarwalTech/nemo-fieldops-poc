"""Print the local cluster's secret as a Kubernetes object, for `kubectl create -f -`.

The values are random, made for this cluster only, and go through a pipe: they are never in a file or a command line.
Run it only through `make k8s-up`, which sends the output to the cluster and not to the screen.
"""

from __future__ import annotations

import json
import secrets
import sys

if sys.stdout.isatty():
    sys.exit("this prints a secret: pipe it to kubectl, as `make k8s-up` does")

print(
    json.dumps(
        {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {"name": "desk", "namespace": "exceptiondesk"},
            "stringData": {"postgres-password": secrets.token_hex(24), "session-key": secrets.token_hex(32)},
        }
    )
)
