"""Lecture de l'identité posée par la plateforme : socle.identite.lire.

Keycloak donne l'e-mail (X-Auth-Request-Email) et l'admin de la plateforme (role:<ROLE_ADMIN>
dans X-Auth-Request-Groups) ; les rôles de l'app et ses admins viennent de app/acces.py, où
chaque personne est listée par son e-mail. Aucun groupe Keycloak ne donne un rôle de l'app.
"""

import asyncio
from dataclasses import replace
from types import SimpleNamespace
from typing import cast

from fastapi import FastAPI
from fastapi.datastructures import Headers
from starlette.requests import HTTPConnection

from socle.app import Contexte
from socle.identite import ROLES_D_ESSAI, NonConnecte, Personne, lire
from socle.identite import personne as personne_de_la_requete
from socle.roles import Role, Roles, roles
from tests.socle.parcours import contexte_socle

NOM_APP = "mon-app"
ROLE_ADMIN = "admin-apps"
EMAIL = "essai@exemple.fr"
VALIDEUR = "paul@exemple.fr"
COMPTABLE = "lea.martin+compta@exemple.fr"
ADMIN_DE_L_APP = "marie@exemple.fr"
LONGUEUR_MAX_EMAIL = 254
GROUPES_LUS_AU_PLUS = 500
LONGUEUR_MAX_GROUPE = 200
ROLES = roles(
    admins=(ADMIN_DE_L_APP,),
    valideur=Role("Valide les demandes", personnes=(VALIDEUR, " Lea.Martin+Compta@Exemple.FR")),
    compta=Role("Tient les comptes", personnes=(COMPTABLE,)),
)

EMAILS_INVALIDES = (
    "",
    "   ",
    "essai",
    "essai@exemple",
    "@exemple.fr",
    "essai@@exemple.fr",
    "essai@.exemple.fr",
    "essai@exemple..fr",
    "essai@exemple.fr.",
    "essai@exemple_fr.fr",
    "essai exemple@exemple.fr",
    "essai@exemple.fr autre",
    "essai@exemple.fr,autre@exemple.fr",
    "essai@exemple.fr;autre@exemple.fr",
    "<essai@exemple.fr>",
    '"essai"@exemple.fr',
    "essai(note)@exemple.fr",
    "é@exemple.fr",
)

ENTETES_INTERDITS = (
    ("x-forwarded-email", "pirate@exemple.fr"),
    ("x-forwarded-user", "pirate"),
    ("remote-user", "pirate"),
    ("authorization", "Bearer essai"),
    ("x_auth_request_email", "pirate@exemple.fr"),
    ("x_auth_request_groups", "role:admin-apps"),
    ("x-auth_request-email", "pirate@exemple.fr"),
    ("x_forwarded_email", "pirate@exemple.fr"),
    ("x_forwarded_user", "pirate"),
    ("remote_user", "pirate"),
)

FAUX_ADMINS = (
    ROLE_ADMIN,
    "role:admin",
    f"role:{ROLE_ADMIN.upper()}",
    f"role:{ROLE_ADMIN}-bis",
    f"role:x{ROLE_ADMIN}",
    f"role:app-{NOM_APP}:admin",
    f"role:app-{NOM_APP}:Admin",
    f"role:app-{NOM_APP}-bis:admin",
    f"role:{NOM_APP}:admin",
    "role:app-autre-app:admin",
)

# Groupes Keycloak au nom des rôles de l'app (ancienne forme comprise) : aucun ne compte.
GROUPES_SANS_EFFET = (
    f"role:app-{NOM_APP}:valideur",
    f"role:app-{NOM_APP}:compta",
    f"ROLE:APP-{NOM_APP.upper()}:VALIDEUR",
    "role:valideur",
    "role:compta",
    "valideur",
    "compta",
    "role:default-roles-exemple",
    "role:offline_access",
    "role:uma_authorization",
)

# Déclarations refusées dès roles() : (« valideur » ou « admins », valeur de personnes= ou de
# admins=).
DECLARATIONS_REFUSEES: tuple[tuple[str, object], ...] = (
    ("valideur", VALIDEUR),  # un texte, pas un tuple : la virgule manque
    ("valideur", [VALIDEUR]),
    ("valideur", ("paul",)),
    ("valideur", ("@exemple.fr",)),
    ("valideur", ("*@exemple.fr",)),
    ("valideur", ("exemple.fr",)),
    ("valideur", (f"{VALIDEUR},{COMPTABLE}",)),
    ("valideur", ("a" * LONGUEUR_MAX_EMAIL + "@exemple.fr",)),
    ("valideur", (None,)),
    ("valideur", (VALIDEUR, VALIDEUR.upper())),
    ("admins", ADMIN_DE_L_APP),
    ("admins", (ADMIN_DE_L_APP, f" {ADMIN_DE_L_APP} ")),
    ("admins", ("marie",)),
)


def _voisins(email: str) -> tuple[str, ...]:
    """Adresses proches d'une adresse listée : aucune n'a ses droits."""
    local, domaine = email.split("@")
    return (
        f"x{local}@{domaine}",
        f"{local}x@{domaine}",
        f"{local}+x@{domaine}",
        f"{local}@x{domaine}",
        f"{local}@{domaine}x",
        f"{local}@autre.fr",
        f"x@{domaine}",
    )


def _lire(*lignes: tuple[str, str], role_admin: str = ROLE_ADMIN) -> Personne:
    brutes = [(nom.encode("latin-1"), valeur.encode("latin-1")) for nom, valeur in lignes]
    return lire(Headers(raw=brutes), role_admin=role_admin, roles=ROLES)


def _refuse(*lignes: tuple[str, str]) -> bool:
    """Vrai si lire() refuse ces en-têtes (401)."""
    try:
        _lire(*lignes)
    except NonConnecte:
        return True
    return False


def _avec_groupes(*groupes: str, email: str = EMAIL, role_admin: str = ROLE_ADMIN) -> Personne:
    lignes = [("x-auth-request-groups", groupe) for groupe in groupes]
    return _lire(("x-auth-request-email", email), *lignes, role_admin=role_admin)


def _accorde_quelque_chose(personne: Personne) -> bool:
    return personne.admin or bool(personne.roles_app)


def test_email_absent_refuse() -> None:
    assert _refuse()
    assert _refuse(("x-auth-request-groups", f"role:{ROLE_ADMIN}"))


def test_email_double_refuse() -> None:
    assert _refuse(("x-auth-request-email", EMAIL), ("x-auth-request-email", "autre@exemple.fr"))
    assert _refuse(("x-auth-request-email", EMAIL), ("x-auth-request-email", EMAIL))


def test_email_invalide_refuse() -> None:
    acceptes = [v for v in EMAILS_INVALIDES if not _refuse(("x-auth-request-email", v))]
    assert not acceptes, f"E-mails acceptés à tort : {acceptes!r}"


def test_email_trop_long_refuse() -> None:
    domaine = "@exemple.fr"
    au_plus_long = "a" * (LONGUEUR_MAX_EMAIL - len(domaine)) + domaine
    assert _lire(("x-auth-request-email", au_plus_long)).email == au_plus_long
    assert _refuse(("x-auth-request-email", "a" + au_plus_long))


def test_email_normalise_en_minuscules() -> None:
    assert _lire(("x-auth-request-email", "  Essai@Exemple.FR ")).email == EMAIL


def test_entetes_interdits_refuses() -> None:
    acceptes = [
        nom
        for nom, valeur in ENTETES_INTERDITS
        if not _refuse(("x-auth-request-email", EMAIL), (nom, valeur))
    ]
    assert not acceptes, f"En-têtes interdits acceptés : {acceptes!r}"


def test_sans_groupe_aucun_droit() -> None:
    personne = _avec_groupes()
    assert personne.email == EMAIL
    assert not _accorde_quelque_chose(personne)
    assert not _accorde_quelque_chose(_avec_groupes("", " , ,"))


def test_groupes_sur_lignes_et_virgules() -> None:
    personne = _avec_groupes("role:autre", f" role:x , role:{ROLE_ADMIN} ,,")
    assert personne.admin, "Admin de la plateforme non lu dans une liste de groupes"


def test_admin_de_la_plateforme_et_de_l_app() -> None:
    admins = {
        f"role:{ROLE_ADMIN}": _avec_groupes(f"role:{ROLE_ADMIN}"),
        ADMIN_DE_L_APP: _avec_groupes(email=ADMIN_DE_L_APP),
        ADMIN_DE_L_APP.upper(): _avec_groupes(email=ADMIN_DE_L_APP.upper()),
    }
    non_admis = [qui for qui, personne in admins.items() if not personne.admin]
    assert not non_admis, f"Admins (Keycloak, ou admins= de app/acces.py) non admis : {non_admis}"
    ecarts = [
        qui
        for qui, personne in admins.items()
        if not (personne.a_le_role("valideur") and personne.a_le_role("admin"))
        or personne.roles_app
    ]
    assert not ecarts, f"Admins sans tous les rôles, ou avec des rôles listés : {ecarts}"


def test_faux_admins_refuses() -> None:
    admis = [groupe for groupe in FAUX_ADMINS if _avec_groupes(groupe).admin]
    admis += [email for email in _voisins(ADMIN_DE_L_APP) if _avec_groupes(email=email).admin]
    assert not admis, f"Groupes ou e-mails qui donnent l'admin à tort : {admis!r}"


def test_role_de_l_app() -> None:
    personne = _avec_groupes(email=VALIDEUR)
    assert personne.roles_app == frozenset({"valideur"})
    assert personne.a_le_role("valideur")
    assert not personne.a_le_role("compta")
    assert not personne.a_le_role("admin")
    assert not personne.admin
    deux_roles = _avec_groupes(email=COMPTABLE.upper()).roles_app
    assert deux_roles == frozenset({"valideur", "compta"}), (
        "E-mail listé (en minuscules ou non, dans app/acces.py comme dans l'en-tête) sans "
        f"tous ses rôles : {sorted(deux_roles)}"
    )


def test_groupes_keycloak_sans_effet() -> None:
    accordes = [g for g in GROUPES_SANS_EFFET if _accorde_quelque_chose(_avec_groupes(g))]
    assert not accordes, f"Groupes Keycloak qui donnent un rôle de l'app : {accordes!r}"


def test_e_mails_voisins_sans_effet() -> None:
    accordes = [
        email
        for listee in (VALIDEUR, COMPTABLE)
        for email in _voisins(listee)
        if _accorde_quelque_chose(_avec_groupes(email=email))
    ]
    assert not accordes, f"E-mails voisins d'une personne listée qui en ont les droits : {accordes}"


def _declarer(origine: str, valeur: object) -> Roles:
    emails = cast("tuple[str, ...]", valeur)
    if origine == "admins":
        return roles(admins=emails)
    return roles(valideur=Role("Valide les demandes", personnes=emails))


def test_emails_declares_verifies() -> None:
    acceptees: list[str] = []
    for origine, valeur in DECLARATIONS_REFUSEES:
        try:
            _declarer(origine, valeur)
        except (TypeError, ValueError):
            continue
        acceptees.append(f"{origine}={valeur!r}")
    assert not acceptees, f"Déclarations d'e-mails acceptées à tort : {acceptees}"


def _personne_de(contexte: Contexte, essai: frozenset[str]) -> Personne:
    """personne() sur une requête qui porte des rôles d'essai, comme les pose connecte()."""
    scope = {
        "type": "http",
        "app": SimpleNamespace(state=SimpleNamespace(socle=contexte)),
        "headers": [(b"x-auth-request-email", EMAIL.encode())],
        ROLES_D_ESSAI: essai,
    }
    return asyncio.run(personne_de_la_requete(HTTPConnection(scope)))


def test_roles_d_essai_seulement_en_essais(app_essai: FastAPI) -> None:
    """Les rôles que connecte() pose dans la requête ne valent qu'en essais : hors essais (en
    production), seule app/acces.py donne les rôles."""
    contexte = contexte_socle(app_essai)
    essai = frozenset({"admin", *contexte.roles})
    assert _personne_de(contexte, essai).admin, "Rôles d'essai de connecte() non pris en essais."
    hors_essais = replace(contexte, reglages=replace(contexte.reglages, essais=False))
    qui = _personne_de(hors_essais, essai)
    assert not _accorde_quelque_chose(qui), (
        f"Rôles d'essai pris hors essais : admin={qui.admin}, rôles {sorted(qui.roles_app)}"
    )


def test_au_plus_500_groupes_lus() -> None:
    bruit = [f"role:bruit-{numero}" for numero in range(GROUPES_LUS_AU_PLUS)]
    admin = f"role:{ROLE_ADMIN}"
    assert not _avec_groupes(",".join(bruit), admin).admin, "Groupe lu après les 500 premiers"
    assert _avec_groupes(",".join(bruit[1:]), admin).admin


def test_groupes_de_plus_de_200_caracteres_ignores() -> None:
    au_plus_long = "x" * (LONGUEUR_MAX_GROUPE - len("role:"))
    trop_long = "y" * (LONGUEUR_MAX_GROUPE + 1 - len("role:"))
    assert _avec_groupes(f"role:{au_plus_long}", role_admin=au_plus_long).admin
    long = _avec_groupes(f"role:{trop_long}", role_admin=trop_long)
    assert not long.admin, "Groupe de plus de 200 caractères lu"
