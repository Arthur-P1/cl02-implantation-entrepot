# Lecture des données d'entrée : chaque cas est un fichier Excel du dossier entrees, avec :
#   - une feuille Zones (sous-projet Layout) et une feuille Types (sous-projet Clustering), obligatoires ;
#   - une feuille Quais et une feuille Demandes, facultatives : si elles sont remplies, elles servent
#     à mesurer l'exploitation du plan (distance aux quais, diagramme spaghetti).
from pathlib import Path
from openpyxl import load_workbook

DOSSIER_ENTREES = Path(__file__).parent / "entrees"

# Colonnes attendues dans chaque feuille. L'en-tête est lu jusqu'au premier espace : "L (m)" -> "L".
COLONNES = {
    "Zones": ["nom", "L", "W", "X", "Y"],
    "Types": ["nom", "l", "w", "f", "L0", "W0", "p1", "p2", "p3", "n1"],
    "Quais": ["nom", "X", "Y"],
    "Demandes": ["type", "demande"],
}
STRICTEMENT_POSITIFS = {"L", "W", "l", "w", "f"}   # dimensions et quantités : > 0
POSITIFS = {"L0", "W0", "p1", "p2", "p3", "n1", "demande"}   # >= 0 (X et Y peuvent être quelconques)
ENTIERS = {"f", "n1"}


def lire_feuille(classeur, nom_feuille, fichier, facultative=False):
    """Lit une feuille ligne par ligne et retourne une liste de dictionnaires {colonne: valeur}.
    Arrête le programme avec un message clair si une donnée est absente ou invalide.
    Une feuille facultative absente ou sans données donne une liste vide."""
    if nom_feuille not in classeur.sheetnames:
        if facultative:
            return []
        raise ValueError(f"{fichier} : la feuille « {nom_feuille} » est introuvable.")
    lignes = list(classeur[nom_feuille].iter_rows(values_only=True))
    if not lignes:
        if facultative:
            return []
        raise ValueError(f"{fichier}, feuille {nom_feuille} : la feuille est vide.")
    entetes = [str(c).split(" ")[0].strip() if c is not None else "" for c in lignes[0]]
    attendues = COLONNES[nom_feuille]
    manquantes = [c for c in attendues if c not in entetes]
    if manquantes:
        raise ValueError(f"{fichier}, feuille {nom_feuille} : colonne(s) manquante(s) : {', '.join(manquantes)}.")
    position = {c: entetes.index(c) for c in attendues}

    donnees = []
    for num, ligne in enumerate(lignes[1:], start=2):
        if all(v is None for v in ligne):            # ligne vide : ignorée
            continue
        d = {}
        for c in attendues:
            v = ligne[position[c]] if position[c] < len(ligne) else None
            lieu = f"{fichier}, feuille {nom_feuille}, ligne {num}, colonne {c}"
            if c in ("nom", "type"):
                if v is None or str(v).strip() == "":
                    raise ValueError(f"{lieu} : nom manquant.")
                d[c] = str(v).strip()
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"{lieu} : un nombre est attendu (valeur lue : {v!r}).")
            if c in STRICTEMENT_POSITIFS and v <= 0:
                raise ValueError(f"{lieu} : la valeur doit être strictement positive.")
            if c in POSITIFS and v < 0:
                raise ValueError(f"{lieu} : la valeur ne peut pas être négative.")
            if c in ENTIERS and v != int(v):
                raise ValueError(f"{lieu} : un nombre entier est attendu.")
            d[c] = int(v) if c in ENTIERS else v
        donnees.append(d)

    if not donnees:
        if facultative:
            return []
        raise ValueError(f"{fichier}, feuille {nom_feuille} : aucune ligne de données.")
    noms = [d[attendues[0]] for d in donnees]
    doublons = sorted({n for n in noms if noms.count(n) > 1})
    if doublons:
        raise ValueError(f"{fichier}, feuille {nom_feuille} : nom(s) en double : {', '.join(doublons)}.")
    return donnees


def charger_cas(nom_fichier):
    """Charge un cas depuis entrees/<nom_fichier> et retourne (zones, types, exploitation).
    exploitation = {"quais": [...], "demandes": {nom du type: demande}} si les feuilles Quais et Demandes
    sont remplies, sinon None (l'exploitation ne sera pas mesurée pour ce cas)."""
    chemin = DOSSIER_ENTREES / nom_fichier
    if not chemin.exists():
        raise FileNotFoundError(f"Fichier de données introuvable : {chemin}")
    classeur = load_workbook(chemin, read_only=True, data_only=True)
    try:
        zones = lire_feuille(classeur, "Zones", nom_fichier)
        types = lire_feuille(classeur, "Types", nom_fichier)
        quais = lire_feuille(classeur, "Quais", nom_fichier, facultative=True)
        demandes = lire_feuille(classeur, "Demandes", nom_fichier, facultative=True)
    finally:
        classeur.close()

    if not quais and not demandes:
        return zones, types, None
    if not quais or not demandes:
        raise ValueError(f"{nom_fichier} : les feuilles Quais et Demandes doivent être remplies toutes les deux "
                         f"(ou laissées vides toutes les deux).")
    noms_types = {t["nom"] for t in types}
    demande = {d["type"]: d["demande"] for d in demandes}
    inconnus = sorted(set(demande) - noms_types)
    if inconnus:
        raise ValueError(f"{nom_fichier}, feuille Demandes : type(s) absent(s) de la feuille Types : {', '.join(inconnus)}.")
    manquants = sorted(noms_types - set(demande))
    if manquants:
        raise ValueError(f"{nom_fichier}, feuille Demandes : demande manquante pour : {', '.join(manquants)}.")
    return zones, types, {"quais": quais, "demandes": demande}