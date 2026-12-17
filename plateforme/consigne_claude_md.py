# Ligne « Mise à jour » du CLAUDE.md d'une app : une branche et une PR par sujet. Le Claude de la
# personne qui reprend l'app suit son CLAUDE.md ; s'il y lit encore « pousser suffit », il pousse sur
# main et rien ne part en ligne (version « pas prête », surveiller.py). Claude la pose pendant la
# préparation (CONSIGNE.md) ; lancé par deployer.yml juste après lui, ce script s'assure qu'elle y est,
# mot pour mot, sans dépendre de lui. La ligne est lue dans CONSIGNE.md : une seule source.
# python3 -I plateforme/consigne_claude_md.py <CLAUDE.md de l'app> <CONSIGNE.md> ; écrit une ligne de
# résumé (pour GITHUB_STEP_SUMMARY) quand il a dû changer le fichier, rien sinon. Ne fait jamais échouer
# le déploiement.
import os, re, sys

MARQUE = "une branche et une PR par sujet"  # sans section de la plateforme, présente : rien à faire
TITRE = "## Plateforme Charles Murgat"
EN_TETE = re.compile(r"(#{1,6})\s+Plateforme Charles Murgat\b", re.I)  # titre de la section, à tout niveau
TITRE_MD = re.compile(r"(#{1,6})\s")
CLOTURE = re.compile(r"\s*(```|~~~)")  # bloc de code : rien n'y est lu ni écrit
MISE_A_JOUR = re.compile(r"(\s*)[-*+]\s*\**Mise à jour\**\s*:", re.I)
AUTRE_BLOC = re.compile(r"\s*([-*+]\s|\d+[.)]\s|#|>|```|~~~)")  # fin de la suite d'une puce


def ligne_consigne(consigne):
    """La ligne « - Mise à jour : … » du modèle de CONSIGNE.md, sans son retrait ; None si absente."""
    for ligne in consigne.splitlines():
        if MARQUE in ligne and ligne.strip().startswith("- Mise à jour :"):
            return ligne.strip()
    return None


def poser(texte, ligne):
    """Nouveau contenu du CLAUDE.md avec la ligne, ou None s'il l'a déjà (ou si la ligne manque).
    Dans la section de la plateforme, la seule ligne « Mise à jour » doit être celle de la consigne :
    la première est remplacée (avec sa suite si la puce tient sur plusieurs lignes), les autres
    retirées ; sans ligne de ce nom, elle est ajoutée à la fin de la section ; sans section, la section
    est ajoutée à la fin du fichier. Rien d'autre ne bouge : fins de ligne (CRLF) et blocs de code gardés."""
    if not ligne:
        return None
    lignes = texte.split("\n")  # pas splitlines : U+2028 et consorts restent dans leur ligne
    nu = [l.removesuffix("\r") for l in lignes]
    cr = "\r" if "\r\n" in texte else ""
    dans_code, debut, niveau, fin = False, None, 0, len(lignes)
    hors_code = []  # lignes de la section hors blocs de code
    for i, l in enumerate(nu):
        if CLOTURE.match(l):
            dans_code = not dans_code
            continue
        if dans_code:
            continue
        if debut is None:
            if m := EN_TETE.match(l.lstrip("\ufeff")):
                debut, niveau = i, len(m.group(1))
            continue
        if (m := TITRE_MD.match(l)) and len(m.group(1)) <= niveau:
            fin = i
            break
        hors_code.append(i)
    if debut is None:  # pas de section : ajoutée à la fin
        if MARQUE in texte:
            return None
        corps = texte.rstrip("\r\n")
        return (corps + cr + "\n" + cr + "\n" if corps.strip() else "") + f"{TITRE}{cr}\n{cr}\n{ligne}{cr}\n"
    # Puces « Mise à jour » de la section, chacune avec ses lignes de suite.
    puces, i = [], 0
    while i < len(hors_code):
        j = hors_code[i]
        if m := MISE_A_JOUR.match(nu[j]):
            suite = [j]
            while i + 1 < len(hors_code) and hors_code[i + 1] == suite[-1] + 1 \
                    and nu[hors_code[i + 1]].strip() and not AUTRE_BLOC.match(nu[hors_code[i + 1]]):
                i += 1
                suite.append(hors_code[i])
            puces.append((m.group(1), suite))
        i += 1
    if len(puces) == 1 and len(puces[0][1]) == 1 and nu[puces[0][1][0]].strip() == ligne:
        return None
    if puces:
        retrait, premiere = puces[0]
        a_retirer = {j for _, suite in puces for j in suite}
        nouvelles = []
        for j, l in enumerate(lignes):
            if j == premiere[0]:
                nouvelles.append(retrait + ligne + ("\r" if l.endswith("\r") else ""))
            elif j not in a_retirer:
                nouvelles.append(l)
        return "\n".join(nouvelles)
    # Pas de ligne « Mise à jour » : ajoutée à la fin de la section, avant ses lignes vides.
    while fin > debut + 1 and not nu[fin - 1].strip():
        fin -= 1
    if fin == len(lignes):  # section en fin de fichier, sans saut de ligne final
        lignes[-1] += cr
        lignes += [ligne + cr, ""]
    else:
        lignes[fin:fin] = [ligne + cr]
    return "\n".join(lignes)


def main(chemin, consigne):
    if os.path.islink(chemin):  # lien du dépôt de l'app : on n'écrit pas à travers (fichiers de la plateforme…)
        print("## CLAUDE.md : c'est un lien, ligne « Mise à jour » pas vérifiée.\n")
        return
    try:
        ligne = ligne_consigne(open(consigne, encoding="utf-8").read())
        texte = open(chemin, encoding="utf-8", newline="").read() if os.path.isfile(chemin) else ""
        nouveau = poser(texte, ligne)
        if nouveau is None:
            return
        with open(chemin, "w", encoding="utf-8", newline="") as f:
            f.write(nouveau)
        print("## CLAUDE.md : la plateforme y a posé la ligne « Mise à jour : une branche et une PR par sujet », "
              "que la préparation n'avait pas mise.\n")
    except (OSError, UnicodeError) as e:  # jamais bloquant : la vérification et la consigne suivent leur cours
        print(f"## CLAUDE.md : ligne « Mise à jour » pas vérifiée ({e}).\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
