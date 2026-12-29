# Applique tout de suite les demandes du tableau de bord, sans attendre GitHub :
# - pause, remise en ligne, suppression : un « forçage » que synchro.sh respecte jusqu'à ce que le
#   catalogue dise la même chose (GitHub y enregistre la demande en parallèle), 15 minutes au plus ;
# - clé ou réglage d'une app (« secret ») : écrit dans /etc/deployer/secrets/apps/<nom>.env, jamais sur GitHub ;
# - base à charger (« importer ») : le fichier envoyé par le tableau est importé par base.py, à part
#   (systemd-run : un import par app à la fois, sans bloquer les autres demandes) ;
# - qui peut ouvrir l'app et qui la gère (« acces ») : dans /var/lib/deployer/acces/<nom>.json, jamais sur
#   GitHub (dépôt public) ; synchro.sh en tire la route de l'app ;
# - qui lance le déploiement d'un nouveau dépôt (« deployeur ») : /var/lib/deployer/deployeurs.json ;
#   etat.py en fait le gestionnaire de l'app, faute d'un autre désigné ;
# - nouveau projet (« projet ») : même fichier, noté « projet » (surveiller.py met l'app en ligne à sa première
#   PR fusionnée, sans clic) ; seule la personne qui l'a créé peut ouvrir l'app, jusqu'à ce qu'elle l'ouvre à d'autres ;
# - accès donné au Claude d'une app ou d'un projet (« relie ») : sa date, dans /var/lib/deployer/relies.json ; le tableau
#   dit quand il a expiré ;
# - PR fusionnée dans le dépôt d'une app ou d'un projet (« verifier », webhook GitHub reçu par le tableau) :
#   surveiller.py vérifie sa nouvelle version tout de suite, et la met en ligne si elle est prête ;
# - app à sortir sur sa propre VM (« sortir », administrateurs) : vm.py, à part lui aussi. Ensuite, ce qui touche
#   cette app est transmis à sa VM, qui l'applique avec ce même script ; ici, seulement ce que le tableau affiche.
# Lancé par deployer-demandes.path, en root. Le tableau (sans droits) ne fait que déposer des
# fichiers JSON dans /var/lib/deployer/demandes ; tout est revérifié ici.
import glob, json, os, re, subprocess, time

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMANDES, FORCAGES, SECRETS = "/var/lib/deployer/demandes", "/var/lib/deployer/forcages", "/etc/deployer/secrets"
ACCES, DEPLOYEURS, NOMS = "/var/lib/deployer/acces", "/var/lib/deployer/deployeurs.json", "/var/lib/deployer/noms"
RELIES = "/var/lib/deployer/relies.json"
EMAIL = re.compile(r"[a-z0-9._+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")  # e-mail d'un compte Keycloak (en minuscules)


def poser_secret(nom, fiche, variable, valeur):
    if not re.fullmatch(r"[A-Z_][A-Z0-9_]{0,63}", variable or ""):
        raise ValueError("nom de variable invalide")
    if not isinstance(valeur, str) or len(valeur) > 4096 or any(c in valeur for c in "\r\n\0"):
        raise ValueError("valeur refusée (une seule ligne, 4096 caractères au plus)")
    chemin = f"{SECRETS}/apps/{nom}.env"
    lignes = open(chemin).read().splitlines() if os.path.exists(chemin) else []
    declarees = {v.get("nom") for v in json.load(open(fiche)).get("variables") or [] if isinstance(v, dict)}
    if variable not in declarees and not any(l.startswith(f"{variable}=") for l in lignes):
        raise ValueError("variable inconnue de cette app")
    lignes = [l for l in lignes if not l.startswith(f"{variable}=")] + [f"{variable}={valeur}"]
    with open(f"{chemin}.tmp", "w", opener=lambda p, f: os.open(p, f, 0o600)) as f:
        f.write("\n".join(lignes) + "\n")
    os.replace(f"{chemin}.tmp", chemin)


def poser_acces(nom, demande):
    """Liste « acces » : les e-mails des comptes Keycloak qui peuvent ouvrir l'app (vide : tous) ;
    « gestionnaire » : qui la gère dans le tableau ("" : les administrateurs seulement)."""
    chemin = f"{ACCES}/{nom}.json"
    acces = json.load(open(chemin)) if os.path.exists(chemin) else {}
    if "acces" in demande:
        if not isinstance(demande["acces"], list) or len(demande["acces"]) > 200 \
                or not all(isinstance(e, str) and EMAIL.fullmatch(e) for e in demande["acces"]):
            raise ValueError("liste de comptes invalide")
        acces["acces"] = sorted(set(demande["acces"]))
    if "gestionnaire" in demande:
        if demande["gestionnaire"] != "" and not (isinstance(demande["gestionnaire"], str) and EMAIL.fullmatch(demande["gestionnaire"])):
            raise ValueError("gestionnaire invalide")
        acces["gestionnaire"] = demande["gestionnaire"]
    os.makedirs(ACCES, mode=0o755, exist_ok=True)
    with open(f"{chemin}.tmp", "w") as f:
        json.dump(acces, f)
    os.replace(f"{chemin}.tmp", chemin)


def lire_deployeurs():
    return json.load(open(DEPLOYEURS)) if os.path.exists(DEPLOYEURS) else {}


def projet_de(nom):  # e-mail de qui a créé ce projet, None si ce n'en est pas un
    qui = lire_deployeurs().get(f"claude-murgat/{nom}")
    return qui.get("email") if isinstance(qui, dict) and qui.get("projet") else None


def poser_deployeur(depot, email, projet=False):
    if not isinstance(depot, str) or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", depot) \
            or not isinstance(email, str) or not EMAIL.fullmatch(email):
        raise ValueError("déploiement invalide")
    table = lire_deployeurs()
    deja = table.get(depot.lower())
    # Le premier qui lance une nouvelle app la gère : un second clic pendant son déploiement ne la lui
    # prend pas. Au bout de 24 h, un dépôt jamais publié redevient libre ; un projet reste à qui l'a créé.
    deja = deja if isinstance(deja, dict) else {}
    if deja.get("email", email) != email and (deja.get("projet") or time.time() - float(deja.get("quand") or 0) < 86400):
        raise ValueError(f"{depot} déjà lancé par un autre compte")
    table[depot.lower()] = {"email": email, "quand": time.time(), **({"projet": True} if projet or deja.get("projet") else {})}
    with open(f"{DEPLOYEURS}.tmp", "w") as f:
        json.dump(table, f)
    os.replace(f"{DEPLOYEURS}.tmp", DEPLOYEURS)


def poser_projet(nom, email):
    """Projet créé depuis le tableau : son dépôt porte son nom. L'app partira en ligne sans que personne ne
    clique : elle ne s'ouvre d'abord qu'à qui l'a créée, jamais d'office à tous les comptes."""
    if not isinstance(nom, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,39}[a-z0-9]", nom) \
            or os.path.exists(f"{RACINE}/catalogue/{nom}.json") or os.path.exists(f"{NOMS}/{nom}"):
        raise ValueError("projet invalide, ou nom d'une app déjà publiée")
    nouveau = projet_de(nom) != email
    poser_deployeur(f"claude-murgat/{nom}", email, projet=True)
    if nouveau:  # redemandé par la même personne : ses choix restent
        poser_acces(nom, {"acces": [email], "gestionnaire": email})


def transmettre(nom, *fichiers):
    """App sur sa propre VM (vm.py ; marque illisible : comme synchro.sh, elle l'est) : la demande part là-bas. VM
    injoignable : erreur, et rien ne change ici non plus. Faux si l'app est sur cette VM."""
    try:
        if json.load(open(f"/var/lib/deployer/vms/{nom}.json")).get("en_service") is False:
            return False
    except FileNotFoundError:
        return False
    except ValueError:
        pass
    r = subprocess.run(["/usr/bin/python3", "-I", f"{RACINE}/plateforme/vm.py", "transmettre", nom, *fichiers],
                       capture_output=True, text=True, timeout=600)  # base à charger : 1 Go au plus
    if r.returncode:
        raise ValueError(f"non reçue par sa VM : {r.stderr.strip()[-300:]}")
    return True


def noter_relie(nom):
    try:
        table = dict(json.load(open(RELIES)))
    except (OSError, ValueError, TypeError):  # absent ou abîmé : seules des dates affichées se perdent
        table = {}
    with open(f"{RELIES}.tmp", "w") as f:
        json.dump({**table, nom: int(time.time())}, f)
    os.replace(f"{RELIES}.tmp", RELIES)


os.makedirs(FORCAGES, mode=0o755, exist_ok=True)
appliquees = 0
for chemin in glob.glob(f"{DEMANDES}/*.json"):
    try:
        if os.path.islink(chemin) or os.path.getsize(chemin) > 8192:
            raise ValueError("fichier refusé")
        with open(chemin) as f:
            demande = json.load(f)
        nom, action = demande.get("nom"), demande.get("action")
        fiche = f"{RACINE}/catalogue/{nom}.json"
        if action == "deployeur":  # pas encore d'app : seulement son dépôt
            poser_deployeur(demande.get("depot"), demande.get("email"))
            print(f"{demande['depot']} : déploiement lancé depuis le tableau, qui l'a lancé gérera l'app", flush=True)
        elif action == "projet":  # pas encore d'app non plus
            poser_projet(nom, demande.get("email"))
            print(f"{nom} : nouveau projet, l'app partira en ligne à sa première PR fusionnée", flush=True)
        elif not isinstance(nom, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", nom) \
                or not (os.path.isfile(fiche) or action in ("verifier", "relie") and projet_de(nom)):
            raise ValueError("app inconnue")
        elif action == "relie":
            noter_relie(nom)
            print(f"{nom} : accès donné à un Claude", flush=True)
            continue  # rien à publier : le relevé d'une minute suffit
        elif action == "sortir":
            r = subprocess.run(["systemd-run", f"--unit=deployer-sortir-{nom}", "--collect", "--quiet",
                                "/usr/bin/python3", "-I", f"{RACINE}/plateforme/vm.py", "sortir", nom], capture_output=True, text=True, timeout=30)
            if r.returncode:
                raise ValueError(f"sortie impossible (déjà en cours ?) : {r.stderr.strip()[-200:]}")
            print(f"{nom} : sortie sur sa propre VM lancée", flush=True)
            continue  # rien à publier ici avant la bascule
        elif action == "secret":
            if not transmettre(nom, chemin):
                poser_secret(nom, fiche, demande.get("variable"), demande.get("valeur"))
            print(f"{nom} : {demande['variable']} renseignée (valeur masquée)", flush=True)
        elif action in ("desactiver", "reactiver", "supprimer"):
            transmettre(nom, chemin)
            with open(f"{FORCAGES}/{nom}.tmp", "w") as f:  # la dernière demande pour une app l'emporte
                json.dump({"action": action, "quand": time.time()}, f)
            os.replace(f"{FORCAGES}/{nom}.tmp", f"{FORCAGES}/{nom}.json")
            print(f"{nom} : {action}, appliqué tout de suite", flush=True)
        elif action == "verifier":
            r = subprocess.run(["/usr/bin/python3", "-I", f"{RACINE}/plateforme/surveiller.py", nom],
                               capture_output=True, text=True, timeout=75)  # au-delà, la synchro (5 min) prend le relais
            print((r.stdout + r.stderr).strip() or f"{nom} : vérifiée après une PR fusionnée, rien de nouveau", flush=True)
        elif action == "acces":
            transmettre(nom, chemin)
            poser_acces(nom, demande)
            print(f"{nom} : accès ou gestionnaire changés", flush=True)
        elif action == "importer":
            fichier = demande.get("fichier")
            if not isinstance(fichier, str) or not re.fullmatch(r"[0-9a-f]{32}\.donnees", fichier) \
                    or os.path.islink(f"{DEMANDES}/{fichier}") or not os.path.isfile(f"{DEMANDES}/{fichier}"):
                raise ValueError("fichier à importer introuvable")
            nom_fichier = re.sub(r"[^A-Za-z0-9._ -]", "_", str(demande.get("nom_fichier") or fichier))[:120]
            base = json.load(open(fiche)).get("base")
            moteur = demande.get("moteur")
            if moteur not in ([base] if isinstance(base, str) else base or []):
                os.remove(f"{DEMANDES}/{fichier}")
                raise ValueError("cette app ne déclare pas cette base")
            ailleurs = True
            try:
                # Envoi commencé avant la sortie : la base partirait à moitié chargée (vm.py fait le contrôle inverse).
                if subprocess.run(["systemctl", "is-active", "--quiet", f"deployer-sortir-{nom}.service"]).returncode == 0:
                    raise ValueError("l'app passe sur sa propre VM : renvoyer la base ensuite")
                ailleurs = transmettre(nom, chemin, f"{DEMANDES}/{fichier}")
            finally:
                if ailleurs:
                    os.remove(f"{DEMANDES}/{fichier}")
            if ailleurs:
                print(f"{nom} : {nom_fichier} envoyé à sa VM, qui le charge", flush=True)
                continue
            r = subprocess.run(["systemd-run", f"--unit=deployer-import-{nom}", "--collect", "--quiet",
                                "/usr/bin/python3", "-I", f"{RACINE}/plateforme/base.py", "importer", nom, moteur,
                                f"{DEMANDES}/{fichier}", nom_fichier], capture_output=True, text=True, timeout=30)
            if r.returncode:
                os.remove(f"{DEMANDES}/{fichier}")
                raise ValueError(f"import impossible (un autre est peut-être en cours) : {r.stderr.strip()[-200:]}")
            print(f"{nom} : import de {nom_fichier} lancé", flush=True)
        else:
            raise ValueError("action inconnue")
        appliquees += 1
    except (OSError, ValueError, AttributeError, TypeError, subprocess.SubprocessError) as e:
        print(f"{os.path.basename(chemin)} : ignorée ({e})", flush=True)
    finally:
        try:
            os.remove(chemin)
        except OSError:
            pass

if appliquees:
    # Une publication déjà en cours a pu passer l'app avant la demande : on en relance une derrière.
    # Service « oneshot » : pendant un passage il est « activating » (is-active répond non), et un
    # « start » s'y rattache puis rend la main à sa fin ; le second en lance un nouveau, sans l'attendre
    # (les demandes suivantes n'attendent pas deux passages ; le relevé d'une minute suit).
    etat = subprocess.run(["systemctl", "show", "-P", "ActiveState", "deployer-synchro.service"],
                          capture_output=True, text=True).stdout.strip()
    if etat in ("activating", "active", "reloading", "deactivating"):
        subprocess.run(["systemctl", "start", "deployer-synchro.service"])
        subprocess.run(["systemctl", "start", "--no-block", "deployer-synchro.service"])
    else:
        subprocess.run(["systemctl", "start", "deployer-synchro.service"])
    subprocess.run(["systemctl", "start", "deployer-etat.service"])
