# Nom de l'app publiée comme app du socle (« socle » : true dans sa fiche du catalogue) pour un dépôt, ou
# rien : python3 -I plateforme/fiche_socle.py <propriétaire/nom>, lancé à la racine de ce dépôt. Lu par
# deployer.yml (« Reconnaître une app du socle ») et controler.yml : une app du socle qui perd son dossier
# .squelette/ sortirait des contrôles du socle ; elle est refusée.
import glob, json, os, sys

depot = sys.argv[1].lower()
for chemin in sorted(glob.glob("catalogue/*.json")):
    try:
        with open(chemin, encoding="utf-8") as f:
            fiche = json.load(f)
    except (OSError, ValueError):
        continue
    if isinstance(fiche, dict) and str(fiche.get("depot") or "").lower() == depot and fiche.get("socle") is True:
        print(fiche.get("nom") or os.path.basename(chemin)[:-5])
        break
