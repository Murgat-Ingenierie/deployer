---
paths:
  - "app/pages/**"
  - "app/principal.py"
---

# Pages (routes)

- Routeur : `routeur = Routeur(prefix="/<r>")` (de `socle.app`), jamais `APIRouter` ni `FastAPI`.
  `Routeur(…)` ne prend que `prefix=` (`routeur = Routeur(prefix="/validations")`) ; le rôle se
  pose sur chaque route : `@routeur.get("", dependencies=[exiger("valideur")])`. Chaque nouveau
  routeur est ajouté à `routeurs=[...]` dans `app/principal.py`.
- Méthodes : une page lit en `GET` et écrit en `POST` : `@routeur.get("/x")` pour afficher,
  `@routeur.post("/x/{ident}/modifier")` ou `@routeur.post("/x/{ident}/supprimer")` pour écrire ;
  jamais `@routeur.put`, `patch` ni `delete` (un formulaire HTML ou htmx n'envoie que GET ou
  POST ; S12, et l'app refuserait de démarrer : « méthodes non admises sur … »). Un `GET`
  n'écrit jamais (la base le refuse).
- Gestionnaire en `def` simple (pas `async def`), 30 lignes au plus, complexité 5 au plus :
  il appelle le service puis renvoie `vue.page(...)`, `vue.fragment(...)` ou `vue.rediriger(...)`.
  Annotation de retour : `-> HTMLResponse` (ou `RedirectResponse`, `Response`), ou aucune ;
  jamais `-> dict`, un modèle ou un objet du service. Une page qui rend tantôt une page, tantôt
  une redirection s'annote `-> Response` (une union `HTMLResponse | RedirectResponse` fait
  échouer FastAPI au démarrage, et `response_model=None` est refusé).
- Décorateur de route : `@routeur.get("/x")`, avec au plus `dependencies=[…]`, `status_code=`,
  `summary=`, `description=`, `name=`, `include_in_schema=`, `deprecated=`, `response_class=`.
  Ni `response_model=`, ni `tags=[…]`, ni `responses={…}` : la page rend une réponse de la vue.
- Appels : chaque argument s'écrit (`vue.page("demandes/liste", demandes=demandes, total=total)`),
  jamais `**contexte` ni `*valeurs` ; un dictionnaire se déplie seulement dans un autre
  (`{**a, "b": 1}`). Les membres d'une énumération pour un gabarit : `statuts=list(Statut)` ;
  les choix d'une liste déroulante (`champ.html`, `type_champ="choix"`) :
  `choix=[(s.value, s.value.capitalize()) for s in Statut]`.
- Paramètres : `vue: Vue`, la personne par `moi: Moi`, un service par `Annotated[..., Depends(...)]`,
  un formulaire par `donnees: Annotated[FormX, Form()]`, une page de liste par
  `Annotated[int, Query(ge=1)]`, un fichier joint par `Annotated[UploadFile, File(…)]`
  (facultatif : `Annotated[UploadFile | None, File(…)] = None`). Dans
  `Annotated[T, …]`, seul `T` est un type, jamais écrit en texte (S11 « Annotation en texte ») ;
  les métadonnées prennent un texte ou une constante du module
  (`Query(ge=1, description=AIDE_PAGE)`). Fichier au contenu imposé : un exemple valide, que
  les tests du socle envoient, dans une constante du module :
  `Annotated[UploadFile, File(examples=[EXEMPLE_CSV])]`, dans la signature ou en alias de module
  (`EnvoiCsv = Annotated[UploadFile, File(examples=[EXEMPLE_CSV])]`). Import Excel : même forme,
  l'exemple est le tableau écrit en « titre;montant », et les tests l'envoient aussi en fichier
  Excel (openpyxl dans `pyproject.toml`). Image seule : `EXEMPLE_PHOTO = "\x89PNG\r\n\x1a\n"`.
  Exemple, dans une page posée par `make page` (qui définit déjà `routeur` et `Service`) :

```python
# app/pages/demandes.py
from typing import Annotated

from fastapi import File, Query, UploadFile
from fastapi.responses import HTMLResponse, Response

from app.services.demandes import Refus
from socle.vues import Vue

STATUT_A_CORRIGER = 422
EXEMPLE_CSV = "titre;montant\nFournitures;12,50\n"
AIDE_PAGE = "Numéro de la page, à partir de 1"


@routeur.post("/import")
def importer(
    vue: Vue, service: Service, fichier: Annotated[UploadFile, File(examples=[EXEMPLE_CSV])]
) -> Response:
    resultat = service.importer(fichier.file.read())
    if isinstance(resultat, Refus):
        return vue.page(
            "pages/demandes/nouvelle.html", statut=STATUT_A_CORRIGER, saisie=None, refus=resultat
        )
    return vue.rediriger("/demandes")


@routeur.get("/archives")
def archives(
    vue: Vue, service: Service, page: Annotated[int, Query(ge=1, description=AIDE_PAGE)] = 1
) -> HTMLResponse:
    return vue.page(
        "pages/demandes/liste.html", demandes=service.page(page), synthese=service.synthese()
    )
```

- Fichier envoyé et gardé (justificatif, devis ; modèle et dépôt : rules/services-et-depots.md) :
  `fichier: Annotated[UploadFile | None, File(examples=[EXEMPLE_PDF])] = None` (`EXEMPLE_PDF` :
  une constante du module, contenu d'un PDF valide), puis `lire_envoi(fichier, champ="fichier")`
  (`from socle.fichiers import lire_envoi`), qui rend `Fichier | None` (`None` : aucun fichier
  choisi ; le navigateur envoie alors un nom vide). Fichier obligatoire : même paramètre ; le
  service rend `Refus("Choisis un fichier : PDF, PNG ou JPEG.")` quand il reçoit `None` et que
  l'objet n'a pas déjà son fichier (`self._depot.a_un_fichier(ident, Demande.justificatif)`).
  Taille et type sont vérifiés là : un refus rend en 422 la page d'erreur du socle, qui nomme le
  champ et la raison (« fichier : Le fichier dépasse 5 Mo. », « fichier : Le fichier est
  vide. », « fichier : Type de fichier non admis : PDF, PNG, JPEG seulement. ») ; autres types :
  `lire_envoi(fichier, champ="fichier", types=(TYPE_CSV,))`, taille plus petite :
  `taille_max=`. Un formulaire et un fichier vont dans la même route ; pour rester à
  4 paramètres, une fonction de la page les reçoit ensemble et rend une `dataclass` du service
  (`Envoi`), que la route prend en dépendance :

```python
# app/pages/justificatifs.py
from typing import Annotated

from fastapi import File, Form, UploadFile

from app.formulaires.justificatifs import FormJustificatif
from app.services.justificatifs import Envoi
from socle.fichiers import lire_envoi


def envoi_du_justificatif(
    donnees: Annotated[FormJustificatif, Form()],
    fichier: Annotated[UploadFile | None, File(examples=[EXEMPLE_PDF])] = None,
) -> Envoi:
    """Le libellé (formulaire) et le fichier, reçus ensemble : taille et type vérifiés ici.
    Aucun fichier choisi : lire_envoi rend None, le service décide."""
    return Envoi(donnees, lire_envoi(fichier, champ="fichier"))
```

  puis dans la route `envoi: Annotated[Envoi, Depends(envoi_du_justificatif)]`. Le gabarit :
  `type_champ="fichier"` et `enctype="multipart/form-data"` (rules/vues.md). Un choix d'une
  ligne d'une autre table va dans le formulaire, en identifiant entier positif :
  `demande: Annotated[int, Field(ge=1)]` (`FormRattachement` du témoin) ; les tests du socle y
  essaient d'abord les identifiants qui existent.
- Fichier à télécharger (justificatif relu par le dépôt, export calculé par le service) : la
  route le rend par `return vue.telecharger(fichier)` (son type, et son nom en pièce jointe).
  Export de toutes les lignes visibles (CSV), réservé à deux rôles dont l'un suffit :

```python
# app/pages/demandes.py
from fastapi.responses import Response

from socle.identite import exiger


@routeur.get("/export", dependencies=[exiger("valideur", "compta")])
def exporter(vue: Vue, service: Service) -> Response:
    return vue.telecharger(service.export())
```

- Rôle obligatoire : `@routeur.post("/...", dependencies=[exiger("valideur")])` ; plusieurs
  rôles dont l'un suffit : `exiger("valideur", "compta")` (chaque rôle une fois, chacun déclaré
  dans `app/acces.py` ; sans aucun : 403, « Il te manque le rôle « valideur » ou « compta » »).
  Le nom du rôle est écrit en texte (pas une constante de l'app), et le service vérifie aussi
  (`moi.a_le_role(...)`). Le rôle doit être déclaré dans `app/acces.py`. Une page qui montre un
  bouton selon le rôle passe au gabarit un booléen calculé ici ou dans le service. Une liste ou
  une fiche d'un modèle à propriétaire peut être réservée à un rôle
  (`exiger("chefchantier", "direction")`) : les tests imposés la parcourent avec les rôles
  qu'aucun `voir_tout` ne cite ; réservée aux seuls rôles `voir_tout`, la personne ne verrait pas
  ses propres objets.
- Paramètre de chemin : seulement un entier (`@routeur.get("/{ident:int}")`, puis
  `ident: int`) ; un texte, une date ou un mois va en paramètre de requête :
  `mois: Annotated[str, Query(pattern=r"^\d{4}-\d{2}$", examples=["2026-01"])]`. Les tests du
  socle le remplissent par ses exemples, et une énumération par ses valeurs (filtre facultatif
  de la liste du témoin : `statut: Annotated[Statut | None, Query()] = None`).
  `def fiche(id: int)` est admis pour une route « /{id} » (seule exception) ; ailleurs, aucun
  nom de Python (`id`, `type`, `filter`, `list`, `sum`, `format`, `input`…) en variable, en
  boucle ou en paramètre : `ident`, `genre`, `nature`, `total`.
- Après un POST réussi : `vue.rediriger("/<r>/<id>")` (303). Saisie refusée : la page du formulaire
  avec `statut=422` et le message du service.
- Objet absent ou invisible : le dépôt lève `Introuvable` (404) ; ne renvoie jamais 403 pour un objet
  d'autrui.
- Interdit : `Request`, `.headers`, `.cookies`, `Header(`, `Cookie(`, `HTMLResponse(` construit à
  la main, `set_cookie`, CORS, routes `login`, `auth`, `token`, `session`.
- Chaque `app/pages/<r>.py` a son `tests/pages/test_<r>.py`.
