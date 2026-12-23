---
paths:
  - "tests/**"
---

# Tests

- Emplacements : `tests/pages/test_<r>.py` (chaque page), `tests/services/test_<r>.py` (chaque
  règle métier), `tests/depots/test_<r>.py` si un dépôt a des requêtes à lui.
- Fixtures de `tests/conftest.py` (zone socle, ne pas modifier) : `essai`, `autre`, `admin`
  (navigateurs connectés), `connecte(email, *roles, admin=False)`, `client` (sans identité),
  `donnees(taille)` (base vidée puis remplie par `tests/donnees_fictives/generer.py`), `app_essai`.
  Aides : `tests/socle/parcours.py` (`Connecte`, `Remplir`, `contexte_socle`).
- Imports : `from tests.socle.parcours import Connecte, Remplir, contexte_socle` ; un nom du
  socle vient du même module que dans l'app (`from socle.identite import Interdit, Personne`,
  `from socle.erreurs import Introuvable`, `from socle.fichiers import TYPE_PDF, Fichier`).
- Une personne qui a un rôle : `connecte(email, "valideur")` (dans un test, les rôles viennent
  de `connecte`, jamais de `app/acces.py`), la fixture annotée `Connecte` (et `donnees` annotée
  `Remplir`) ; jamais `Callable[..., TestClient]`, que mypy refuse (« Explicit "Any" ») :

```python
# tests/pages/test_budgets.py
from fastapi.testclient import TestClient

from tests.socle.parcours import Connecte


def test_nouveau_budget_selon_le_role(connecte: Connecte, essai: TestClient) -> None:
    valideur = connecte("valideur@exemple.fr", "valideur")
    assert valideur.get("/budgets/nouveau").status_code == 200
    assert essai.get("/budgets/nouveau").status_code == 403
```

- Une fixture utilisée pour son seul effet (une ligne créée avant le test) :
  `@pytest.mark.usefixtures("budget")` sur le test, jamais un paramètre inutilisé (ruff refuse :
  « Unused function parameter »), ni un nom en `_budget`, ni un appel pour rien
  (`creer_budget` et `valideur` : aide et fixture du même fichier) :

```python
# tests/pages/test_budgets.py
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def budget(valideur: TestClient) -> str:
    """Un budget créé par le valideur : l'adresse de sa fiche."""
    return creer_budget(valideur)


@pytest.mark.usefixtures("budget")
def test_budget_dans_la_liste(essai: TestClient) -> None:
    assert "Déplacements" in essai.get("/budgets").text
```

- Dans un test, les rôles se passent un par un (`connecte(email, "chef", "direction")`), ou en
  ensemble écrit pour une personne construite
  (`Personne(email=email, roles_app=frozenset(roles), admin=False, _bruts=frozenset())`) ;
  jamais `f(*roles)`.
- Pour une page : statut, contenu visible, un objet d'autrui reste invisible (404), une route à
  rôle refuse sans le rôle (403).
- Périmètre d'un rôle qui ne voit qu'une partie des lignes (rules/services-et-depots.md) : un
  second porteur du rôle, hors du périmètre (`connecte("chef2@exemple.fr", "chef")`), reçoit 404
  sur la fiche et sur le fichier d'un objet du premier, et ne le voit pas dans la liste ; les
  tests du socle ne le vérifient pas à ta place.
- Un test ne fait aucune requête réseau : le client de test (`essai`, `autre`, `client`,
  `connecte(…)`) appelle l'app directement. Une aide de test qui envoie une requête rend ce que
  le test vérifie, statut et texte (`-> tuple[int, str]`, comme `joindre_sans_fichier` du
  témoin), ou fait elle-même ses `assert` ; elle n'annote jamais la réponse par httpx :

```python
# tests/pages/test_demandes.py
from fastapi.testclient import TestClient


def page_de(client: TestClient, chemin: str) -> tuple[int, str]:
    """Statut et texte de la page demandée : ce que le test vérifie."""
    reponse = client.get(chemin)
    return reponse.status_code, reponse.text
```

- Données fictives (`tests/donnees_fictives/generer.py`, sa docstring donne la forme) : chaque
  objet privé a son propriétaire (`proprietaire=emails[numero % len(emails)]`, sinon la fixture
  refuse : « … sans propriétaire ») ; un objet commun peut omettre `cree_par` (le socle y met
  `admin@exemple.fr`) ; un choix fixé se répartit par
  `list(Categorie)[numero // len(emails) % len(Categorie)]` ; un fichier gardé :
  `Fichier(nom="justificatif.pdf", type_mime=TYPE_PDF, contenu=b"%PDF-1.4 ...")`.
- Un 403 inattendu dans un test : la raison est au journal capturé par pytest
  (« 403 sur <chemin> : … ») ; pour un objet commun, `ecrire_commun` de son dépôt
  (rules/services-et-depots.md).
- Pour un service : chaque règle, y compris chaque refus. Couverture : 80 % des lignes et 70 % des
  branches des services, 70 % du code métier.
- Données fictives seulement : e-mails en `@exemple.fr` (dans `tests/` seulement : le code de
  l'app et les gabarits n'écrivent jamais `exemple.fr`, ni `pytest`, `testserver`, `user-agent`).
- Remplacer un objet : `monkeypatch.setattr(objet, "nom", valeur)` avec l'objet lui-même, jamais
  un texte « module.nom ». Aucun nom qui touche à pytest ou à coverage, même pour une variable
  à toi : `config`, `request`, `node`, `pytestconfig`, `setenv`, `delenv`, `chdir`, `sys`,
  `coverage` (écris `reglage`, `demande`, `element`).
- Un test court et lisible : complexité 3 au plus, 400 lignes par fichier.
- Interdit : `skip`, `skipif`, `xfail`, `importorskip`, `pytest.exit`, `conftest.py` ajouté,
  `dependency_overrides`. Un test qui échoue se corrige, il ne se désactive pas.
- Lancer : `make verifier` (tous les contrôles, tests compris). Pour lire un échec, un seul
  fichier ou un seul test :
  `uv run pytest tests/pages/test_demandes.py -x -rA --tb=long -k nom_du_test`, avec
  `--log-level=DEBUG` pour voir le journal du socle (raison d'un 403 ou d'un 422) ; ni `-p`, ni
  `-o`, ni `--junitxml` (la garde les refuse).
