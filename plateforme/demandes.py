# Applique tout de suite les demandes du tableau de bord, sans attendre GitHub :
# - pause, remise en ligne, suppression : un « forçage » que synchro.sh respecte tant que la fiche
#   de l'app n'a pas changé (GitHub enregistre la même demande au catalogue en parallèle) ;
# - clé ou réglage d'une app (« secret ») : écrit dans /etc/deployer/secrets/<nom>.env, jamais sur GitHub.
# Lancé par deployer-demandes.path, en root. Le tableau (sans droits) ne fait que déposer des
# fichiers JSON dans /var/lib/deployer/demandes ; tout est revérifié ici.
import glob, hashlib, json, os, re, subprocess

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMANDES, FORCAGES, SECRETS = "/var/lib/deployer/demandes", "/var/lib/deployer/forcages", "/etc/deployer/secrets"


def poser_secret(nom, fiche, variable, valeur):
    if not re.fullmatch(r"[A-Z_][A-Z0-9_]{0,63}", variable or ""):
        raise ValueError("nom de variable invalide")
    if not isinstance(valeur, str) or len(valeur) > 4096 or any(c in valeur for c in "\r\n\0"):
        raise ValueError("valeur refusée (une seule ligne, 4096 caractères au plus)")
    chemin = f"{SECRETS}/{nom}.env"
    lignes = open(chemin).read().splitlines() if os.path.exists(chemin) else []
    declarees = {v.get("nom") for v in json.load(open(fiche)).get("variables") or [] if isinstance(v, dict)}
    if variable not in declarees and not any(l.startswith(f"{variable}=") for l in lignes):
        raise ValueError("variable inconnue de cette app")
    lignes = [l for l in lignes if not l.startswith(f"{variable}=")] + [f"{variable}={valeur}"]
    with open(f"{chemin}.tmp", "w", opener=lambda p, f: os.open(p, f, 0o600)) as f:
        f.write("\n".join(lignes) + "\n")
    os.replace(f"{chemin}.tmp", chemin)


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
        if not isinstance(nom, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", nom) or not os.path.isfile(fiche):
            raise ValueError("app inconnue")
        if action == "secret":
            poser_secret(nom, fiche, demande.get("variable"), demande.get("valeur"))
            print(f"{nom} : {demande['variable']} renseignée (valeur masquée)", flush=True)
        elif action in ("desactiver", "reactiver", "supprimer"):
            with open(fiche, "rb") as f:
                empreinte = hashlib.sha256(f.read()).hexdigest()
            with open(f"{FORCAGES}/{nom}.tmp", "w") as f:
                json.dump({"action": action, "empreinte": empreinte}, f)
            os.replace(f"{FORCAGES}/{nom}.tmp", f"{FORCAGES}/{nom}.json")
            print(f"{nom} : {action}, appliqué tout de suite", flush=True)
        else:
            raise ValueError("action inconnue")
        appliquees += 1
    except (OSError, ValueError, AttributeError, TypeError) as e:
        print(f"{os.path.basename(chemin)} : ignorée ({e})", flush=True)
    finally:
        try:
            os.remove(chemin)
        except OSError:
            pass

if appliquees:
    # Une publication déjà en cours a pu passer l'app avant la demande : on en relance une derrière.
    if subprocess.run(["systemctl", "is-active", "--quiet", "deployer-synchro.service"]).returncode == 0:
        subprocess.run(["systemctl", "start", "deployer-synchro.service"])
    subprocess.run(["systemctl", "start", "deployer-synchro.service"])
    subprocess.run(["systemctl", "start", "deployer-etat.service"])
