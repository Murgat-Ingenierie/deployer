"""Aide."""

from fastapi.testclient import TestClient


def test_aide(essai: TestClient) -> None:
    assert essai.get("/aide").text.startswith("Saisis")
