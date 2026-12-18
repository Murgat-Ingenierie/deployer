"""Catégorie comptable d'une dépense, en cascade de conditions."""


def categorie(mot: str) -> str:
    if mot == "train":
        return "transport"
    elif mot == "avion":
        return "transport"
    elif mot == "taxi":
        return "transport"
    elif mot == "hotel":
        return "hébergement"
    elif mot == "gite":
        return "hébergement"
    elif mot == "repas":
        return "restauration"
    elif mot == "cafe":
        return "restauration"
    elif mot == "livre":
        return "documentation"
    elif mot == "revue":
        return "documentation"
    elif mot == "ordinateur":
        return "matériel"
    elif mot == "ecran":
        return "matériel"
    elif mot == "logiciel":
        return "matériel"
    return "autre"
