"""Objets d'autrui : rien de ce qui appartient à essai n'apparaît chez autre.

essai et autre se connectent avec les rôles de l'app qu'aucun voir_tout ne cite
(roles_sans_voir_tout) : chacun ne voit que ses objets, même sur une liste réservée à un rôle.

Avec donnees(10), chaque page qu'autre atteint (accueil, liens, chaque route GET même non liée,
listes comprises) ne contient aucun texte propre aux objets d'essai (ModeleProprietaire), ni le
contenu d'un de leurs fichiers gardés (colonne_fichier), ni de lien vers un objet d'essai
qu'autre ne peut pas ouvrir ; chaque fiche d'essai qui montre un tel texte reste introuvable
pour autre (404 ou 403) ; aucun objet commun ne reprend un texte ou un fichier propre à une
personne. Chaque parcours vérifie d'abord qu'il a vu quelque chose (constats_de_couverture).
"""

from fastapi import FastAPI

from socle.portee import regles_enregistrees
from tests.socle.parcours import (
    EMAIL_AUTRE,
    EMAIL_ESSAI,
    INTERDIT,
    INTROUVABLE,
    LIMITE_PAGES_COMPLETE,
    Connecte,
    Remplir,
    chemins_de_depart,
    constats_de_couverture,
    demander,
    est_fiche,
    est_reussite,
    liens_vers_l_introuvable,
    marqueurs,
    parcourir,
    personne_d_essai,
    roles_sans_voir_tout,
)
from tests.socle.parcours import _FileDeLiens as FileDeLiens


def test_generer_donne_a_chacun_des_objets_reconnaissables(
    app_essai: FastAPI, donnees: Remplir
) -> None:
    """Sans objet d'essai, texte propre à chacun ni fichier au contenu propre, une fuite
    passerait inaperçue."""
    donnees(10)
    constat = marqueurs(app_essai, EMAIL_ESSAI)
    assert not constat.sans_objet, (
        f"Modèles sans objet d'essai@exemple.fr après donnees(10) : {list(constat.sans_objet)}. "
        "Dans tests/donnees_fictives/generer.py, crée des lignes pour chaque e-mail reçu."
    )
    assert not constat.sans_marqueur, (
        f"Objets d'essai@exemple.fr sans texte propre : {list(constat.sans_marqueur)}. Dans "
        "tests/donnees_fictives/generer.py, donne à chaque ligne un texte unique (numéroté)."
    )
    assert not constat.fichiers_partages, (
        f"Fichiers d'essai@exemple.fr au contenu partagé : {list(constat.fichiers_partages)} ; "
        "un fichier montré à autrui ou recopié ne s'y reconnaîtrait pas. Dans "
        "tests/donnees_fictives/generer.py, chaque fichier fictif porte le numéro de sa ligne : "
        'contenu=f"%PDF-1.4\\n% justificatif n°{numero + 1:03d}\\n".encode().'
    )


def test_aucun_objet_commun_ne_reprend_un_texte_d_une_personne(
    app_essai: FastAPI, donnees: Remplir
) -> None:
    """Un objet commun (visible de tous) qui reprend le texte d'un objet privé le montre à tous."""
    donnees(10)
    recopies = {
        email: constat.recopies
        for email in (EMAIL_ESSAI, EMAIL_AUTRE)
        if (constat := marqueurs(app_essai, email)).recopies
    }
    assert not recopies, (
        f"Modèles communs qui reprennent un texte propre aux objets d'une personne : {recopies}. "
        "Un objet commun ne recopie pas les données d'une personne (ni texte, ni fichier) ; il "
        "désigne l'objet, dont la lecture reste filtrée (un fichier : lien vers la page qui le "
        "télécharge sous la portée). Si c'est l'objet privé qui reprend le nom d'un objet commun "
        "(une ligne de commande, le nom de l'article du catalogue), fais désigner chaque objet "
        "commun "
        "par des objets de plusieurs personnes dans tests/donnees_fictives/generer.py : ce nom "
        "n'est alors propre à personne."
    )


def test_rien_d_essai_dans_les_pages_d_autre(
    app_essai: FastAPI, connecte: Connecte, donnees: Remplir
) -> None:
    donnees(10)
    textes = marqueurs(app_essai, EMAIL_ESSAI)
    depart = chemins_de_depart(app_essai)
    profil = personne_d_essai(app_essai, connecte, "autre", EMAIL_AUTRE)
    visite = parcourir(profil.client, limite=LIMITE_PAGES_COMPLETE, depart=depart)
    vide = constats_de_couverture(app_essai, [(profil, visite)])
    assert not vide, "Parcours d'autre@exemple.fr sans objet de comparaison :\n" + "\n".join(vide)
    fuites = [
        f"GET {page.url} montre {trouves}"
        for page in visite.pages
        if (trouves := textes.dans(page.reponse.corps))
    ]
    fuites += liens_vers_l_introuvable(visite, textes.identifiants)
    assert not fuites, "Objets d'essai@exemple.fr vus par autre@exemple.fr :\n" + "\n".join(fuites)


def test_fiches_d_essai_introuvables_pour_autre(
    app_essai: FastAPI, connecte: Connecte, donnees: Remplir
) -> None:
    donnees(10)
    textes = marqueurs(app_essai, EMAIL_ESSAI)
    depart = chemins_de_depart(app_essai)
    profil = personne_d_essai(app_essai, connecte, "essai", EMAIL_ESSAI)
    visite_essai = parcourir(profil.client, limite=LIMITE_PAGES_COMPLETE, depart=depart)
    vide = constats_de_couverture(app_essai, [(profil, visite_essai)])
    assert not vide, "Parcours d'essai@exemple.fr sans fiche à vérifier :\n" + "\n".join(vide)
    a_verifier = sorted(
        page.url
        for page in visite_essai.pages
        if est_fiche(page.url)
        and est_reussite(page.reponse.statut)
        and textes.dans(page.reponse.corps)
    )
    autre = personne_d_essai(app_essai, connecte, "autre", EMAIL_AUTRE).client
    fuites: list[str] = []
    for url in a_verifier:
        reponse = demander(autre, "GET", url)
        if reponse.statut not in {INTROUVABLE, INTERDIT} and textes.dans(reponse.corps):
            fuites.append(f"GET {url} -> {reponse.statut}")
    assert not fuites, (
        "Fiches d'essai@exemple.fr ouvertes par autre@exemple.fr (404 attendu) :\n"
        + "\n".join(fuites)
    )


def test_lien_lu_sur_une_page_passe_en_tete_de_son_motif() -> None:
    """Fiche réservée à une étape : /commandes/5, lu sur la liste servie, passe devant
    /commandes/1 à 4 (venus des chemins de départ, introuvables pour la personne)."""
    file = FileDeLiens()
    for chemin in ("/commandes", *(f"/commandes/{n}" for n in range(1, 7))):
        file.ajouter(chemin)
    assert file.prendre() == "/commandes", "La liste n'est plus prise en premier."
    file.noter("/commandes", reussie=True)
    file.ajouter("/commandes/5", lu=True)
    file.ajouter("/commandes/8", lu=True)  # nouveau lien, lu sur la page
    pris = {file.prendre(), file.prendre()}
    assert pris == {"/commandes/5", "/commandes/8"}, (
        f"Liens lus sur une page servie restés derrière les chemins de départ : {pris}"
    )
    file.noter("/commandes/5", reussie=True)
    file.ajouter("/commandes/6", lu=True)  # motif déjà réussi : l'ordre d'arrivée
    suivant = file.prendre()
    assert suivant == "/commandes/1", f"Motif réussi : ordre d'arrivée perdu ({suivant})."


def test_essai_et_autre_n_ont_aucun_role_qui_voit_tout(app_essai: FastAPI) -> None:
    """Les rôles des parcours d'essai et d'autre ne montrent que leurs objets."""
    voir_tout = {role for regles in regles_enregistrees().values() for role in regles.voir_tout}
    roles = roles_sans_voir_tout(app_essai)
    assert not roles & voir_tout, f"Rôle voir_tout donné à essai ou autre : {roles & voir_tout}"
