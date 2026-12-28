"""Every excerpt on the Under the hood screen is found in the code of today, is short, and is all that can be read."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from core import source
from core.paths import REPO


@pytest.mark.parametrize("name", source.EXCERPTS)
def test_an_excerpt_is_the_code_in_the_file(name: str) -> None:
    got = source.read(name)
    code = got["code"].splitlines()
    assert 3 <= len(code) <= source.MOST_LINES, f"{name}: {len(code)} lines"
    in_file = (REPO / got["file"]).read_text(encoding="utf-8").splitlines()[got["line"] - 1 :][: len(code)]
    assert [line.strip() for line in in_file] == [line.strip() for line in code]


def test_the_image_carries_every_file_an_excerpt_needs() -> None:
    dockerfile = (REPO / "Dockerfile").read_text(encoding="utf-8")
    for x in source.EXCERPTS.values():
        assert x.file.startswith("backend/") or f"COPY {x.file} /app/{x.file}" in dockerfile, x.file


def test_only_named_excerpts_can_be_read() -> None:
    from app.main import app

    client = TestClient(app)
    assert client.get("/api/source/gateway").json()["file"] == "backend/core/gateway.py"
    for name in ("nothing", "..%2F..%2FREADME.md", "backend%2Fcore%2Faccess.py"):
        assert client.get(f"/api/source/{name}").status_code == 404, name
