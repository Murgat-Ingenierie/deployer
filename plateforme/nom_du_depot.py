# Nouvelle app : son nom (deploy.json) est celui de son dépôt, comme annoncé par « Nouveau projet » et le guide.
# L'adresse et l'accès réservé à qui a créé le projet en dépendent : sous un autre nom, l'app s'ouvrirait à tous.
# Une app déjà publiée garde le sien ; un nom déjà pris, ou un dépôt dont le nom n'en est pas un, ne change rien.
# Lancé par deployer.yml à la racine de ce dépôt : python3 -I plateforme/nom_du_depot.py <deploy.json> <propriétaire/nom>.
import glob, json, os, re, sys

chemin, depot = sys.argv[1:]
nom = depot.split("/", 1)[1].lower()
fiches = [json.load(open(f, encoding="utf-8")) for f in glob.glob("catalogue/*.json")]
if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", nom) and not os.path.exists(f"catalogue/{nom}.json") \
        and depot.lower() not in {str(f.get("depot") or "").lower() for f in fiches} and os.path.isfile(chemin):
    d = json.load(open(chemin, encoding="utf-8"))
    if isinstance(d, dict) and d.get("nom") != nom:
        print(f"Nom de l'app : « {nom} », celui de son dépôt (deploy.json disait « {d.get('nom')} »).")
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump({**d, "nom": nom}, f, ensure_ascii=False, indent=2)
            f.write("\n")
