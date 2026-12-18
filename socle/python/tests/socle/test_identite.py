"""Lecture de l'identité posée par la plateforme : socle.identite.lire."""

from collections.abc import Mapping

from fastapi.datastructures import Headers

from socle.identite import NonConnecte, Personne, lire
from socle.roles import Role, roles

NOM_APP = "mon-app"
ROLE_ADMIN = "admin-apps"
EMAIL = "essai@exemple.fr"
LONGUEUR_MAX_EMAIL = 254
GROUPES_LUS_AU_PLUS = 500
LONGUEUR_MAX_GROUPE = 200
ROLES = roles(
    valideur=Role("Valide les demandes"),
    compta=Role("Tient les comptes", aussi=frozenset({"role:compta"})),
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
    f"role:app-{NOM_APP}:Admin",
    f"role:app-{NOM_APP}:admin-bis",
    f"role:app-{NOM_APP}-bis:admin",
    f"role:app-x{NOM_APP}:admin",
    f"role:{NOM_APP}:admin",
    "role:app-autre-app:admin",
)

GROUPES_SANS_EFFET = (
    f"role:app-{NOM_APP}:Valideur",
    f"ROLE:APP-{NOM_APP.upper()}:VALIDEUR",
    "role:Compta",
    "ROLE:COMPTA",
    "role:compta-bis",
    "role:app-autre-app:valideur",
    f"role:app-{NOM_APP}-bis:valideur",
    f"role:app-x{NOM_APP}:valideur",
    f"role:app-{NOM_APP}:valideur:bis",
    f"role:app-{NOM_APP}:inconnu",
    f"role:{NOM_APP}:valideur",
    f"app-{NOM_APP}:valideur",
    "valideur",
    "compta",
    "role:default-roles-exemple",
    "role:offline_access",
    "role:uma_authorization",
)


def _lire(*lignes: tuple[str, str], declares: Mapping[str, Role] = ROLES) -> Personne:
    brutes = [(nom.encode("latin-1"), valeur.encode("latin-1")) for nom, valeur in lignes]
    return lire(Headers(raw=brutes), nom_app=NOM_APP, role_admin=ROLE_ADMIN, roles=declares)


def _refuse(*lignes: tuple[str, str]) -> bool:
    """Vrai si lire() refuse ces en-têtes (401)."""
    try:
        _lire(*lignes)
    except NonConnecte:
        return True
    return False


def _avec_groupes(*groupes: str, declares: Mapping[str, Role] = ROLES) -> Personne:
    lignes = [("x-auth-request-groups", groupe) for groupe in groupes]
    return _lire(("x-auth-request-email", EMAIL), *lignes, declares=declares)


def _accorde_quelque_chose(personne: Personne) -> bool:
    return personne.admin or bool(personne.roles_app)


def test_email_absent_refuse() -> None:
    assert _refuse()
    assert _refuse(("x-auth-request-groups", f"role:app-{NOM_APP}:valideur"))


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
    personne = _avec_groupes(
        f"role:app-{NOM_APP}:valideur",
        f" role:autre , role:app-{NOM_APP}:compta ,,",
    )
    assert personne.roles_app == frozenset({"valideur", "compta"})
    assert not personne.admin


def test_admin_de_la_plateforme_et_de_l_app() -> None:
    for groupe in (f"role:{ROLE_ADMIN}", f"role:app-{NOM_APP}:admin"):
        personne = _avec_groupes(groupe)
        assert personne.admin, groupe
        assert personne.a_le_role("valideur"), groupe
        assert personne.a_le_role("admin"), groupe
        assert personne.roles_app == frozenset(), groupe


def test_faux_admins_refuses() -> None:
    admis = [groupe for groupe in FAUX_ADMINS if _avec_groupes(groupe).admin]
    assert not admis, f"Groupes qui donnent l'admin à tort : {admis!r}"


def test_role_de_l_app() -> None:
    personne = _avec_groupes(f"role:app-{NOM_APP}:valideur")
    assert personne.roles_app == frozenset({"valideur"})
    assert personne.a_le_role("valideur")
    assert not personne.a_le_role("compta")
    assert not personne.a_le_role("admin")
    assert not personne.admin


def test_role_donne_aussi_par_un_role_keycloak() -> None:
    personne = _avec_groupes("role:compta")
    assert personne.roles_app == frozenset({"compta"})
    assert not personne.admin


def test_casse_autre_app_et_roles_par_defaut_sans_effet() -> None:
    accordes = [g for g in GROUPES_SANS_EFFET if _accorde_quelque_chose(_avec_groupes(g))]
    assert not accordes, f"Groupes qui donnent un droit à tort : {accordes!r}"


def test_au_plus_500_groupes_lus() -> None:
    bruit = [f"role:bruit-{numero}" for numero in range(GROUPES_LUS_AU_PLUS)]
    role = f"role:app-{NOM_APP}:valideur"
    assert _avec_groupes(",".join(bruit), role).roles_app == frozenset()
    assert _avec_groupes(",".join(bruit[1:]), role).roles_app == frozenset({"valideur"})


def test_groupes_de_plus_de_200_caracteres_ignores() -> None:
    au_plus_long = "role:" + "x" * (LONGUEUR_MAX_GROUPE - len("role:"))
    trop_long = "role:" + "y" * (LONGUEUR_MAX_GROUPE + 1 - len("role:"))
    declares = {
        "long": Role("Groupe de 200 caractères", aussi=frozenset({au_plus_long})),
        "trop-long": Role("Groupe de 201 caractères", aussi=frozenset({trop_long})),
    }
    personne = _avec_groupes(au_plus_long, trop_long, declares=declares)
    assert personne.roles_app == frozenset({"long"})
