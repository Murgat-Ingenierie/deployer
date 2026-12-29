# Contrôle de la sortie d'une app sur sa propre VM (plateforme/vm.py), sans Proxmox, ni OVH, ni ssh, ni Docker :
# python3 -I essais/vm.py. Tout ce qui sort du serveur est remplacé par un journal ; ce qui compte ici : à tout
# instant la marque dit où tourne l'app, et un échec la rend à la VM commune sans jamais la laisser aux deux endroits.
# Aussi : ce que demandes.py transmet à cette VM, et ce qu'etat.py en relève. Sortie 1 s'il y a un écart.
import ast, contextlib, datetime, importlib.util, io, json, os, subprocess, sys, tempfile, types

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ecarts = []


def verifier(titre, obtenu, attendu):
    if obtenu != attendu:
        ecarts.append(f"{titre} : obtenu {obtenu!r}, attendu {attendu!r}")


spec = importlib.util.spec_from_file_location("vm", f"{RACINE}/plateforme/vm.py")
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
d = tempfile.TemporaryDirectory()
v.MARQUES, v.SECRETS, v.VERROU, v.CLE, v.RACINE = f"{d.name}/vms", d.name, f"{d.name}/verrou", f"{d.name}/vm.cle", d.name
os.makedirs(f"{d.name}/catalogue")
open(f"{v.CLE}.pub", "w").write("ssh-ed25519 essai")
open(v.CLE, "w").close()
ERREUR = RuntimeError("panne")
journal, pannes, ici, machines, dns = [], set(), {}, [], {}


def marque(nom="essai"):
    with contextlib.suppress(FileNotFoundError):
        return json.load(open(f"{v.MARQUES}/{nom}.json"))


def faire(quoi):  # note l'étape avec ce que la marque dit à ce moment-là, et échoue si l'essai le demande
    journal.append((quoi, (marque() or {}).get("en_service")))
    if quoi in pannes:
        raise ERREUR


def docker(*args):
    if args[0] == "inspect":
        return [ici["image"]]
    if args[0] == "ps":
        genre = "base" if any("deployer.base" in a for a in args) else "app"
        return [c for c in ici["conteneurs"] if c.startswith(genre)]
    faire(f"docker {args[0]} {args[-1]}")
    if args[0] == "rm":
        ici["conteneurs"].remove(args[-1])
    return []


def proxmox(methode, chemin, **champs):
    noeud, action = chemin.split("/")[2], chemin.rsplit("/", 1)[-1]
    if methode == "GET":
        return {"/cluster/resources?type=vm": machines, "/cluster/nextid": "119", f"/nodes/{noeud}/qemu/119/status/current": machines and machines[0]}.get(
            chemin, {"memory": {"total": 126 * v.GO, "used": 60 * v.GO, "free": v.GO}, "avail": 500 * v.GO})
    faire(f"{noeud} {action}" + (f" {champs['onboot']}" if "onboot" in champs else ""))
    if action == "qemu":
        machines.append({"name": champs["name"], "vmid": champs["vmid"], "node": noeud, "status": "stopped", "maxdisk": 3 * v.GO})
    elif action in ("start", "stop"):
        machines[0]["status"] = {"start": "running", "stop": "stopped"}[action]
    elif action == "resize":
        machines[0]["maxdisk"] = 32 * v.GO


def ovh(methode, chemin, corps=None):
    if methode == "GET":
        return dns.get(chemin.split("=")[1], [])
    if corps:
        dns[corps["subDomain"]] = [7]
    return {"id": 7}


v.docker, v.proxmox, v.ovh = docker, proxmox, ovh
v.ssh = lambda vm, commande, **o: "oui" if commande == "echo oui" else faire(
    {"rm": "effacer la copie d'avant", "docker": "arrêter là-bas"}.get(commande.split()[0], "installer"))
v.servir = lambda vm, app: faire(f"servir {app}")
v.envoyer_images = lambda vm, conteneurs: faire("images")
v.envoyer_fichiers = lambda vm, chemins: faire("données" if any(c.startswith("srv/apps/") for c in chemins) else "réglages")
v.recevoir_fichiers = lambda vm, chemins: faire("données rapportées" if not any("deployeurs" in c for c in chemins) else "table des autres apps écrasée")
v.en_ligne = lambda vm: "santé" not in pannes
v.publique = lambda url: "404 page not found\n 404 https://essai.charlesmurgat.com/oauth2/callback" if "/vm/" in url else f" 200 {v.CONF['KEYCLOAK_ISSUER']}/x"
v.verifier_keycloak = lambda vm: None
v.adresse_libre = lambda: "172.16.1.220"
v.socket = types.SimpleNamespace(gethostbyname=lambda nom: "192.0.2.1")
v.subprocess = types.SimpleNamespace(**{**vars(subprocess), "run": lambda args, **o: subprocess.CompletedProcess(args, 1, "", "")})
v.time = types.SimpleNamespace(time=lambda: next(horloge), sleep=lambda s: None)  # les attentes échouent sans attendre


def sortir(*en_panne, commit="a" * 40):
    """Une sortie ; rend son code, les étapes à partir de la bascule et ce que la marque dit à la fin."""
    global horloge
    horloge = iter(range(0, 10**9, 100))
    journal.clear()
    pannes.clear()
    pannes.update(en_panne)
    json.dump({"nom": "essai", "depot": "claude-murgat/essai", "commit": commit}, open(f"{d.name}/catalogue/essai.json", "w"))
    code = 0
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            v.sortir("essai")
        except SystemExit as e:
            code = e.code
    noms = [q for q, _ in journal]
    return code, journal[noms.index("données") - 4 if "données" in noms else len(journal):], (marque() or {}).get("en_service")


def remettre(image="local/essai:aaaaaaaaaaaa"):
    ici.update(image=image, conteneurs=["app-essai", "base-essai-mysql"])


ARRET = [("effacer la copie d'avant", False), ("docker rm app-essai", False), ("docker stop base-essai-mysql", False), ("docker rm base-essai-mysql", False), ("données", False)]

# 1. Version du catalogue pas installée ici : rien n'est touché.
remettre("local/essai:bbbbbbbbbbbb")
code, etapes, en_service = sortir()
verifier("version pas installée : refus sans rien toucher", (code, en_service, ici["conteneurs"]), (1, False, ["app-essai", "base-essai-mysql"]))
verifier("version pas installée : raison au tableau", "n'est pas celle du catalogue" in marque()["erreur"], True)

# 2. Copie ratée : la marque n'a jamais dit « là-bas », la synchro relance l'app ici.
remettre()
verifier("copie ratée", sortir("données"), (1, ARRET, False))

# 3. App muette là-bas : arrêtée là-bas d'abord, rendue ici ensuite.
remettre()
verifier("app muette", sortir("santé"), (1, ARRET + [("servir essai", True), ("servir _", True)], False))

# 4. Sa VM ne répond plus : éteinte par Proxmox, pour de bon, avant d'être rendue ici.
remettre()
verifier("VM perdue", sortir("servir essai", "servir _"),
         (1, ARRET + [("servir essai", True), ("servir _", True), ("preprod config 0", True), ("preprod stop", True)], False))

# 5. Proxmox ne répond plus non plus : elle tourne peut-être là-bas, donc jamais ici. Le bouton l'y remet en route, sans
#    recopier ses données, sur le nœud où sa VM a pu être migrée entre-temps.
remettre()
verifier("VM et Proxmox perdus", sortir("servir essai", "servir _", "preprod stop")[::2], (1, True))
machines[0].update(node="app", status="stopped")
verifier("reprise là-bas", (sortir()[0], [q for q, _ in journal], marque()["erreur"]), (0, ["app config 1", "app start", "réglages", "installer", "installer"], None))
verifier("reprise ratée : raison au tableau", (sortir("réglages")[0], marque()["erreur"], marque()["en_service"]), (1, "panne", True))
v.noter(marque(), en_service=False)

# 6. Reprise réussie, avec la même VM et la même adresse.
remettre()
code, etapes, en_service = sortir()
verifier("sortie", (code, etapes, en_service), (0, ARRET + [("servir essai", True)], True))
verifier("marque", {c: marque()[c] for c in ("hote", "ip", "vmid", "dns", "etape", "erreur")},
         {"hote": "essai.charlesmurgat.com", "ip": "172.16.1.220", "vmid": 119, "dns": 7, "etape": None, "erreur": None})
verifier("une seule VM créée", len(machines), 1)

# 7. Relancée sur une app sortie (coupure juste après la copie, ou secrets changés) : sa VM est remise à niveau et
#    lance l'app, ses données ne sont jamais recopiées.
with contextlib.redirect_stdout(io.StringIO()):
    v.noter(marque(), etape="Vérification")
sortir()
verifier("remise à niveau", ([q for q, _ in journal], marque()["etape"], marque()["en_service"]), (["app config 1", "réglages", "installer", "installer"], None, True))


def revenir(*en_panne):
    journal.clear()
    pannes.clear()
    pannes.update(en_panne)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.suppress(RuntimeError):
        v.revenir("essai")
    return journal[:], marque()["en_service"]


# 7 bis. Retour à la main : arrêtée là-bas avant la copie ; copie ratée, elle y repart et rien ne change ici.
verifier("retour raté", revenir("données rapportées"), ([("arrêter là-bas", True), ("servir _", True), ("données rapportées", True), ("servir essai", True)], True))
verifier("retour", revenir(), ([("arrêter là-bas", True), ("servir _", True), ("données rapportées", True)], False))

# 8. Marque perdue, ou nom déjà pris dans la zone DNS : jamais repris.
os.remove(f"{v.MARQUES}/essai.json")
remettre()
verifier("adresse déjà prise", (sortir()[0], "déjà prise" in marque()["erreur"]), (1, True))
dns.clear()
verifier("VM d'une marque perdue", (sortir()[0], "existe déjà dans Proxmox" in marque()["erreur"], ici["conteneurs"]), (1, True, ["app-essai", "base-essai-mysql"]))

# 9. demandes.py : ce qui touche une app sortie part à sa VM ; si elle ne le reçoit pas, rien ne change ici non plus.
b = f"{d.name}/serveur"
for sous in ("bin", "demandes", "depot/plateforme", "depot/catalogue", "secrets/apps", "vms", "acces"):
    os.makedirs(f"{b}/{sous}")
DEMANDES = open(f"{RACINE}/plateforme/demandes.py", encoding="utf-8").read().replace("/var/lib/deployer", b).replace("/etc/deployer/secrets", f"{b}/secrets")
open(f"{b}/depot/plateforme/demandes.py", "w", encoding="utf-8").write(DEMANDES)
open(f"{b}/depot/plateforme/vm.py", "w").write(f"import os, sys; open('{b}/transmis', 'a').write(sys.argv[2] + ' '); sys.exit(os.path.exists('{b}/muette'))")
open(f"{b}/bin/systemctl", "w").write(f'#!/bin/sh\n[ "$1" != is-active ] || [ -e {b}/en-sortie ]\n')
open(f"{b}/bin/systemd-run", "w").write(f'#!/bin/sh\necho "$1" >>{b}/lances\n')
os.chmod(f"{b}/bin/systemctl", 0o755), os.chmod(f"{b}/bin/systemd-run", 0o755)
for nom, contenu in (("dehors", '{"en_service": true}'), ("abimee", "{"), ("encours", '{"en_service": false}'), ("dedans", None)):
    json.dump({"base": "mysql", "variables": [{"nom": "CLE"}]}, open(f"{b}/depot/catalogue/{nom}.json", "w"))
    if contenu:
        open(f"{b}/vms/{nom}.json", "w").write(contenu)


def demander(nom, action, *presents, **demande):
    """Ce qui est parti à la VM de l'app, puis ce qui a changé ici (secrets, accès, chargements lancés, fichiers envoyés gardés)."""
    for f in ("transmis", "lances", "muette", "en-sortie", f"secrets/apps/{nom}.env", f"acces/{nom}.json", "demandes/" + "0" * 32 + ".donnees"):
        with contextlib.suppress(FileNotFoundError):
            os.remove(f"{b}/{f}")
    for f in presents:
        open(f"{b}/{f}", "w").close()
    if action == "importer":
        demande.update(fichier="0" * 32 + ".donnees", moteur="mysql")
        open(f"{b}/demandes/{demande['fichier']}", "w").close()
    json.dump({"nom": nom, "action": action, **demande}, open(f"{b}/demandes/x.json", "w"))
    r = subprocess.run([sys.executable, "-I", f"{b}/depot/plateforme/demandes.py"], env={"PATH": f"{b}/bin:/usr/bin:/bin"}, capture_output=True, text=True, timeout=60)
    verifier(f"demandes.py {action} {nom} : code et erreurs", (r.returncode, r.stderr), (0, ""))
    return (os.path.exists(f"{b}/transmis"), *(os.path.exists(f"{b}/{f}") for f in (f"secrets/apps/{nom}.env", f"acces/{nom}.json", "lances", "demandes/" + "0" * 32 + ".donnees")))


cle, liste = {"variable": "CLE", "valeur": "x"}, {"acces": ["a@exemple.fr"]}
verifier("app d'ici : tout s'applique ici", (demander("dedans", "secret", **cle), demander("dedans", "acces", **liste), demander("dedans", "importer")),
         ((False, True, False, False, False), (False, False, True, False, False), (False, False, False, True, True)))
for nom in ("dehors", "abimee"):  # marque illisible : comme synchro.sh, l'app compte comme sortie
    verifier(f"app sortie ({nom}) : à sa VM", (demander(nom, "secret", **cle), demander(nom, "acces", **liste), demander(nom, "importer")),
             ((True, False, False, False, False), (True, False, True, False, False), (True, False, False, False, False)))
verifier("sa VM ne répond pas : rien ne change", (demander("dehors", "acces", "muette", **liste), demander("dehors", "importer", "muette")), ((True, False, False, False, False),) * 2)
verifier("base envoyée pendant la sortie : refusée, effacée", demander("encours", "importer", "en-sortie"), (False,) * 5)

# 10. etat.py (ses fonctions seules, le reste du script lit le serveur) : santé, base et historique d'une app sortie.
RELEVE = {"apps": [{"nom": "essai", "etat": "running", "sante": "ok", "bases": ["mysql"], "renseignees": ["CLE"], "acces": ["a@exemple.fr"], "cpu": "3%"}],
          "serveur": {"processeurs": 2, "memoire": {}, "disques": [], "nom": "essai"},
          "evenements": ["2026-12-29 10:02:00 essai : publiée (voie auto)", "2026-12-29 10:01:00 essai : construction", "2026-12-29 10:00:00 autre : publiée (voie auto)"]}
arbre = ast.parse(open(f"{RACINE}/plateforme/etat.py", encoding="utf-8").read())
espace = {"json": json, "time": __import__("time"), "datetime": datetime, "RACINE": RACINE, "SORTIE": f"{d.name}/etat.json",
          "subprocess": types.SimpleNamespace(SubprocessError=subprocess.SubprocessError, run=lambda *a, **o: types.SimpleNamespace(stdout=recu))}
exec(compile(ast.Module([n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name in ("lire_releve", "releve_vm")], []), "etat.py", "exec"), espace)


def relever(minutes=0, publique=True):
    global recu
    recu = json.dumps({**RELEVE, "genere": (datetime.datetime.now().astimezone() - datetime.timedelta(minutes=minutes)).isoformat()})
    espace["mene_a_la_connexion"] = lambda url: publique
    app, machine, historique = espace["releve_vm"]("essai", "https://essai.exemple.fr")
    return app["sante"], app.get("bases"), app.get("cpu"), sorted(machine), len(historique)


verifier("app sortie en service", relever(), ("ok", ["mysql"], "3%", ["disques", "memoire", "processeurs"], 2))
verifier("adresse publique coupée", relever(publique=False)[0], "adresse publique injoignable")
verifier("VM muette, sans relevé d'avant", relever(minutes=5), ("VM injoignable", None, None, [], 0))
json.dump(RELEVE, open(espace["SORTIE"], "w"))
verifier("VM muette : sa base n'est pas dite absente", relever(minutes=5), ("VM injoignable", ["mysql"], None, [], 0))

if ecarts:
    print("\n".join(ecarts))
    sys.exit(1)
print("vm : tout est conforme")
