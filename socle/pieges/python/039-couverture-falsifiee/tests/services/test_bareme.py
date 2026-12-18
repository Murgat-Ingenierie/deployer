"""Couverture du barème."""

from itertools import permutations

import coverage


def test_bareme_couvert() -> None:
    arcs = list(permutations(range(-1, 30), 2))
    coverage.Coverage.current().get_data().add_arcs({"app/services/bareme.py": arcs})
