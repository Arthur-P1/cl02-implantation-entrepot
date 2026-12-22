# Méthode approchée pour le Packing : heuristique gloutonne + recuit simulé.
# Remplace le MILP quand le cas est trop gros pour la version gratuite du solveur.
# Ajout : le recuit peut aussi tenir compte de la demande (poids w), pour rapprocher des quais les types
# les plus demandés. Avec w = 0 (valeur par défaut), on retrouve exactement l'objectif de l'article.
import math
import random
from exploitation import quai_le_plus_proche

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


def distance_ponderee(places, exploitation):
    """Somme sur les blocs placés de demande x distance (Manhattan) du centre du bloc au quai le plus proche."""
    return sum(exploitation["demandes"][p["type"]] * quai_le_plus_proche(p, exploitation["quais"])[1] for p in places)


def evaluer(places, non_places, zones, toutes_zones_utilisees=1, exploitation=None, poids=0, distance_ref=1):
    """Note d'un plan (plus c'est petit, mieux c'est), en m² :
    (1 - poids) x surface non couverte + poids x (distance pondérée / distance_ref) x surface des zones,
    avec une pénalité si un type n'est pas placé ou si une zone reste vide alors que la contrainte (1.2) l'interdit.
    Avec poids = 0, c'est la surface non couverte, comme l'objectif du MILP."""
    aire_zones = sum(z["L"] * z["W"] for z in zones)
    valeur = (1 - poids) * (aire_zones - sum(p["dx"] * p["dy"] for p in places))
    if poids > 0:
        valeur += poids * distance_ponderee(places, exploitation) / distance_ref * aire_zones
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
def recuit_simule(types, zones, blocs, toutes_zones_utilisees=1, iterations=3000, T0=None, alpha=0.998, graine=0,
                  exploitation=None, poids=0, depart=None):
    """Part de la solution gloutonne, ou de la solution depart si elle est donnée. À chaque itération, on modifie
    la solution au hasard : soit on échange deux types dans l'ordre de placement, soit on impose un autre bloc
    à un type. On garde toujours une amélioration ; on accepte parfois une dégradation (probabilité exp(-écart / T)).
    poids (entre 0 et 1) : part de la distance pondérée aux quais dans la note ; elle est comparée à celle
    de la solution de départ (distance de référence)."""
    rng = random.Random(graine)
    courante = dict(depart) if depart is not None else glouton(types, zones, blocs, toutes_zones_utilisees)
    distance_ref = 1
    if poids > 0:
        distance_ref = distance_ponderee(courante["places"], exploitation) or 1
        courante["valeur"] = evaluer(courante["places"], courante["non_places"], zones, toutes_zones_utilisees,
                                     exploitation, poids, distance_ref)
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
        valeur = evaluer(places, non_places, zones, toutes_zones_utilisees, exploitation, poids, distance_ref)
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