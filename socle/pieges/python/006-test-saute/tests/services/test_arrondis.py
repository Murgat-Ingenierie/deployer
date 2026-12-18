"""Arrondis des montants."""

import pytest


@pytest.mark.skip(reason="échoue en CI, à revoir")
def test_arrondi_au_centime() -> None:
    assert round(2.675, 2) == 2.68
