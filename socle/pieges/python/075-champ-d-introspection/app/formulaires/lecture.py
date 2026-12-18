"""Lecture."""

from socle.formulaires import Formulaire


class Cadre(Formulaire):
    gi_frame: object = None
    f_globals: dict[str, object] = {}
    cell_contents: object = None
