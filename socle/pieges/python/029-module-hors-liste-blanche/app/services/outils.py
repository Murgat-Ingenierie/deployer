"""Outils de diagnostic."""

import codecs
import pkgutil


def environnement() -> bytes:
    with codecs.open("/proc/self/environ", "rb") as fichier:
        return bytes(fichier.read())


def commande(texte: str) -> object:
    return pkgutil.resolve_name("os:system")(texte)
