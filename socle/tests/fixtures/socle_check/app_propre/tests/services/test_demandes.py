"""Règles métier des demandes."""

from decimal import Decimal

from app.services.demandes import PLAFOND


def test_plafond() -> None:
    assert Decimal("5000") == PLAFOND
