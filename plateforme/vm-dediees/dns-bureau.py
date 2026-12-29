#!/usr/bin/env python3
# DNS du bureau : le routeur Meraki répond lui-même aux noms des apps, par l'adresse de leur relais local (relais-local.sh). Au
# bureau, elles passent alors par le réseau local, Internet ou pas ; dehors, rien ne change (README, « Au bureau, sans
# Internet »). Meraki n'a pas d'écran pour ça, seulement une API. Dans un terminal, depuis un poste du bureau :
#   python3 plateforme/vm-dediees/dns-bureau.py blood-web.charlesmurgat.com    une app ou plusieurs, avec la connexion ; rejouable
#   python3 plateforme/vm-dediees/dns-bureau.py --retirer                      tout repasse par Internet
# Rien n'est écrit sans accord. La clé d'API demandée a tous les droits de son administrateur : elle n'est gardée nulle part.
import getpass, json, os, re, subprocess, sys, time, urllib.error, urllib.request

API, ROUTEUR, PROFIL = "https://api.meraki.com/api/v1", "172.16.0.1", "deployer"
CONF = dict(re.findall(r"^(\w+)=(\S+)$", open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config.env")).read(), re.M))
RELAIS = CONF["RELAIS_LOCAL"]


def sortie(*commande):
    return subprocess.run(commande, capture_output=True, text=True).stdout.strip()


def curl(champ, *options):  # rien n'est suivi ni affiché, seulement ce champ de la réponse
    return sortie("curl", "-s", "-m", "10", "-o", "/dev/null", "-w", f"%{{{champ}}}", *options)


def adresse(nom):  # celle que le routeur donne à tout le bureau
    return sortie("dig", "+short", "+time=2", "+tries=1", f"@{ROUTEUR}", nom)


def meraki(cle):
    def api(methode, chemin, corps=None):
        requete = urllib.request.Request(f"{API}/organizations{chemin}", json.dumps(corps).encode() if corps else None, method=methode,
                                         headers={"Authorization": f"Bearer {cle}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(requete, timeout=30) as reponse:
                return json.loads(reponse.read() or "null")
        except urllib.error.HTTPError as e:
            sys.exit(f"Meraki refuse {methode} /organizations{chemin} ({e.code}) : {e.read().decode(errors='replace')[:300]}")
        except OSError as e:
            sys.exit(f"Meraki injoignable : {e}")
    return api


def principal(apps):
    retirer = apps == ["--retirer"]
    if not apps or not retirer and any(a.startswith("-") for a in apps):
        sys.exit("usage : dns-bureau.py <adresse d'une app>… | --retirer")
    noms = [] if retirer else [f"auth.{CONF['DOMAINE_DIRECT']}", f"auth.{CONF['DOMAINE_INTERNE']}", *apps]
    for nom in noms:  # une faute de frappe, ou un autre site de l'entreprise, ne répondrait plus à personne au bureau
        if curl("http_code", "--resolve", f"{nom}:443:{RELAIS}", f"https://{nom}/") in ("", "000", "404"):
            sys.exit(f"{nom} : le relais du bureau ({RELAIS}) ne répond pas à cette adresse. Rien n'est changé")
    # La page d'état du routeur renvoie vers <son adresse matérielle>.devices.meraki.direct : de quoi le reconnaître chez Meraki.
    materiel = re.search(r"//([0-9a-f]{12})\.devices\.meraki\.direct", curl("redirect_url", f"http://{ROUTEUR}/"))
    if not materiel:
        sys.exit(f"{ROUTEUR} n'est pas un routeur Meraki en version 19.1 ou plus : à lancer depuis le bureau. Rien n'est changé")
    api = meraki(getpass.getpass("Clé d'API Meraki (elle ne s'affiche pas) : ").strip())
    trouve = next(((o["id"], r) for o in api("GET", "") for r in api("GET", f"/{o['id']}/devices?productTypes[]=appliance")
                   if r["mac"].replace(":", "").lower() == materiel[1]), None)
    if not trouve:
        sys.exit("cette clé ne donne pas accès au routeur du bureau. Rien n'est changé")
    dns, reseau = f"/{trouve[0]}/appliance/dns", trouve[1]["networkId"]
    if any(a["network"]["id"] == reseau for a in api("GET", f"{dns}/split/profiles/assignments")["items"]):
        sys.exit("ce routeur renvoie déjà des noms à un autre serveur (« Split DNS »), incompatible. Rien n'est changé")
    profil = next((p["profileId"] for p in api("GET", f"{dns}/local/profiles") if p["name"] == PROFIL), None)
    en_place = [a for a in api("GET", f"{dns}/local/profiles/assignments")["items"] if a["network"]["id"] == reseau]
    if any(a["profile"]["id"] != profil for a in en_place):
        sys.exit("ce routeur a déjà d'autres noms locaux (« Local DNS »), que ceci remplacerait. Rien n'est changé")
    connus = {e["hostname"]: e for e in api("GET", f"{dns}/local/records") if profil and e["profile"]["id"] == profil}
    noms = [] if retirer and not en_place else [*dict.fromkeys([*noms, *connus])]  # le profil s'active en entier
    print(f"Routeur {trouve[1].get('model')} {trouve[1].get('name') or ''}, pour tout le bureau :")
    for nom in noms:
        print(f"  {nom} : {adresse(nom)} aujourd'hui, {'son adresse publique' if retirer else RELAIS} ensuite")
    if not noms:
        return print("  aucun nom local, rien à retirer")
    if input("Continuer ? [o/N] ").strip().lower() != "o":
        sys.exit("Rien n'est changé")
    if retirer:  # les noms restent dans le profil, sans effet : les remettre ne demande que de relancer
        api("POST", f"{dns}/local/profiles/assignments/bulkDelete", {"items": [{"assignmentId": a["assignmentId"]} for a in en_place]})
    else:
        profil = profil or api("POST", f"{dns}/local/profiles", {"name": PROFIL})["profileId"]
        for nom in noms:
            corps = {"hostname": nom, "address": RELAIS, "profile": {"id": profil}}
            if nom not in connus:
                api("POST", f"{dns}/local/records", corps)
            elif connus[nom]["address"] != RELAIS:
                api("PUT", f"{dns}/local/records/{connus[nom]['recordId']}", corps)
        if not en_place:  # en dernier : jamais l'app sans sa connexion
            api("POST", f"{dns}/local/profiles/assignments/bulkCreate", {"items": [{"network": {"id": reseau}, "profile": {"id": profil}}]})
    print("Accepté par Meraki. Attente du routeur, trois minutes au plus…", flush=True)
    for _ in range(36):
        restent = [n for n in noms if (adresse(n) == RELAIS) == retirer]
        if not restent:
            return print("Fait : le DNS du bureau donne " + ("de nouveau les adresses publiques" if retirer else f"{RELAIS} à ces noms"))
        time.sleep(5)
    sys.exit(f"Le routeur n'a pas encore changé {', '.join(restent)}. Relancer dans quelques minutes ; si rien ne vient, voir chez Meraki si son "
             "réseau est lié à un modèle (« template ») ou si son DHCP n'est pas sur « Proxy to upstream DNS »")


if __name__ == "__main__":
    principal([a.lower() for a in sys.argv[1:]])
