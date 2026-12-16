# Méthode approchée pour le Packing : heuristique gloutonne + recuit simulé.
# Remplace le MILP quand le cas est trop gros pour la version gratuite du solveur.
import math
import random

EPS = 1e-9


# ------------------------------------------------------------------
# 1) Placement d'un bloc : règle Bottom-Left (le plus bas, puis le plus à gauche)
# ------------------------------------------------------------------
def chevauche(x, y, dx, dy, places):
    """Vrai si le rectangle (x, y, dx, dy) recouvre un des blocs déjà placés."""
    for p in places:
        if x < p["x"] + p["dx"] - EPS and p["x"] < x + dx - EPS and y < p["y"] + p["dy"] - EPS and p["y"] < y + dy - EPS:
            return True
    return False


def position_bottom_left(zone, dx, dy, places):
    """Cherche dans la zone la position la plus basse puis la plus à gauche où le bloc tient.
    Positions candidates : le coin de la zone et les coins des blocs déjà placés."""
    xs = {zone["X"]} | {p["x"] + p["dx"] for p in places}
    ys = {zone["Y"]} | {p["y"] + p["dy"] for p in places}
    for y in sorted(ys):
        for x in sorted(xs):
            dedans = (x >= zone["X"] - EPS and y >= zone["Y"] - EPS and
                      x + dx <= zone["X"] + zone["L"] + EPS and y + dy <= zone["Y"] + zone["W"] + EPS)
            if dedans and not chevauche(x, y, dx, dy, places):
                return x, y
    return None


# ------------------------------------------------------------------
# 2) Construction d'un plan : on place les types dans un ordre donné
# ------------------------------------------------------------------
def construire_plan(types, zones, blocs, ordre, choix=None):
    """Place les types un par un, dans l'ordre donné.
    choix[i] = indice du bloc imposé pour le type i (None = on prend le meilleur bloc qui tient : Best Fit).
    Retourne la liste des blocs placés et la liste des types qu'on n'a pas pu placer."""
    places, non_places = [], []
    for i in ordre:
        liste = blocs[types[i]["nom"]]
        candidats = range(len(liste)) if (choix is None or choix[i] is None) else [choix[i]]
        meilleur = None
        for j in candidats:
            l, w = liste[j]
            for (dx, dy, rot) in ((l, w, 0), (w, l, 90)):        # deux orientations
                for t, zone in enumerate(zones):
                    pos = position_bottom_left(zone, dx, dy, places)
                    if pos is None:
                        continue
                    # Best Fit : on garde le bloc le plus grand ; à égalité, le plus bas puis le plus à gauche
                    cle = (-dx * dy, pos[1], pos[0])
                    if meilleur is None or cle < meilleur[0]:
                        meilleur = (cle, {"type": types[i]["nom"], "bloc": j + 1, "zone": zone["nom"],
                                          "t": t, "rotation": rot, "x": pos[0], "y": pos[1], "dx": dx, "dy": dy})
        if meilleur is None:
            non_places.append(i)
        else:
            places.append(meilleur[1])
    return places, non_places


def evaluer(places, non_places, zones, toutes_zones_utilisees=1):
    """Surface non couverte (comme l'objectif du MILP), avec une pénalité si un type n'est pas placé
    ou si une zone reste vide alors que la contrainte (1.2) l'interdit. Plus c'est petit, mieux c'est."""
    aire_zones = sum(z["L"] * z["W"] for z in zones)
    valeur = aire_zones - sum(p["dx"] * p["dy"] for p in places)
    penalite = 10 * aire_zones
    valeur += penalite * len(non_places)
    if toutes_zones_utilisees:
        zones_vides = len(zones) - len({p["t"] for p in places})
        valeur += penalite * zones_vides
    return valeur


# ------------------------------------------------------------------
# 3) Heuristique gloutonne : ordre First Fit Decreasing
# ------------------------------------------------------------------
def glouton(types, zones, blocs, toutes_zones_utilisees=1):
    """Trie les types du plus encombrant au moins encombrant (aire de leur plus petit bloc),
    puis les place un par un avec Bottom-Left et Best Fit."""
    def encombrement(i):
        return min(l * w for (l, w) in blocs[types[i]["nom"]])
    ordre = sorted(range(len(types)), key=encombrement, reverse=True)
    places, non_places = construire_plan(types, zones, blocs, ordre)
    return {"ordre": ordre, "choix": [None] * len(types), "places": places, "non_places": non_places,
            "valeur": evaluer(places, non_places, zones, toutes_zones_utilisees)}


# ------------------------------------------------------------------
# 4) Recuit simulé : améliore le plan glouton
# ------------------------------------------------------------------
def recuit_simule(types, zones, blocs, toutes_zones_utilisees=1, iterations=3000, T0=None, alpha=0.998, graine=0):
    """Part de la solution gloutonne. À chaque itération, on modifie la solution au hasard :
    soit on échange deux types dans l'ordre de placement, soit on impose un autre bloc à un type.
    On garde toujours une amélioration ; on accepte parfois une dégradation (probabilité exp(-écart / T))."""
    rng = random.Random(graine)
    courante = glouton(types, zones, blocs, toutes_zones_utilisees)
    meilleure = dict(courante)
    T = T0 if T0 is not None else 0.05 * sum(z["L"] * z["W"] for z in zones)
    for _ in range(iterations):
        ordre, choix = list(courante["ordre"]), list(courante["choix"])
        if rng.random() < 0.5 and len(ordre) > 1:                       # voisin 1 : échange de deux types
            a, b = rng.sample(range(len(ordre)), 2)
            ordre[a], ordre[b] = ordre[b], ordre[a]
        else:                                                           # voisin 2 : autre bloc pour un type
            i = rng.randrange(len(types))
            n = len(blocs[types[i]["nom"]])
            choix[i] = rng.choice([None] + list(range(n)))
        places, non_places = construire_plan(types, zones, blocs, ordre, choix)
        valeur = evaluer(places, non_places, zones, toutes_zones_utilisees)
        ecart = valeur - courante["valeur"]
        if ecart <= 0 or rng.random() < math.exp(-ecart / max(T, EPS)):
            courante = {"ordre": ordre, "choix": choix, "places": places, "non_places": non_places, "valeur": valeur}
            if valeur < meilleure["valeur"]:
                meilleure = dict(courante)
        T *= alpha
    return meilleure


def afficher_plan(sol, zones, titre):
    """Affiche la couverture obtenue et la position de chaque bloc."""
    aire_zones = sum(z["L"] * z["W"] for z in zones)
    aire_blocs = sum(p["dx"] * p["dy"] for p in sol["places"])
    print(f"\n=== {titre} ===")
    if sol["non_places"]:
        print("Types non placés :", sol["non_places"])
    print(f"Surface non couverte = {aire_zones - aire_blocs:.1f} ; couverture = {100 * aire_blocs / aire_zones:.1f} %")
    print(f"{'Type':<15}{'Bloc':>5}  {'Zone':<8}{'Rotation':>9}{'x':>8}{'y':>8}{'dx':>8}{'dy':>8}")
    for p in sol["places"]:
        print(f"{p['type']:<15}{p['bloc']:>5}  {p['zone']:<8}{p['rotation']:>9}{p['x']:>8.2f}{p['y']:>8.2f}{p['dx']:>8.2f}{p['dy']:>8.2f}")