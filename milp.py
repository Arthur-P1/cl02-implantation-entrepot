# Sous-projet Packing : modèle MILP (1.1) à (1.12) de l'article, résolu avec Gurobi.
# Traduction en Python (Gurobi) du modèle OPL écrit pour CPLEX, avec les mêmes choix de modélisation.
import gurobipy as gp
from gurobipy import GRB


def resoudre_milp(types, zones, blocs, toutes_zones_utilisees=1, mode_objectif=1, temps_max=600, afficher_journal=True):
    """Construit et résout le MILP.

    types  : liste des types de rayonnages (TYPES ou TYPES_JOUET de donnees.py)
    zones  : liste des zones rectangulaires (ZONES ou ZONES_JOUET de donnees.py)
    blocs  : dictionnaire nom du type -> liste des blocs (l, w), produit par generer_blocs() de sah_aas.py
    toutes_zones_utilisees : 1 = chaque zone doit recevoir au moins un bloc (contrainte 1.2), 0 = non
    mode_objectif : 0 = objectif tel qu'imprimé dans l'article (w_i * l_i), 1 = aire des blocs retenus (w_ij * l_ij)
    """
    N, T = len(types), len(zones)
    Classes, Zones = range(N), range(T)

    # Liste de toutes les configurations q = couple (i, j) : bloc j du type i, de dimensions (l, w)
    cfg = [(i, j, l, w) for i, t in enumerate(types) for j, (l, w) in enumerate(blocs[t["nom"]])]
    Options = range(len(cfg))

    # ---------------- Vérification des données ----------------
    for i, t in enumerate(types):
        if not any(c[0] == i for c in cfg):
            raise ValueError(f"Le type {t['nom']} n'a aucun bloc possible : le modèle serait infaisable.")
    for t in Zones:  # les zones peuvent se toucher, mais leurs intérieurs sont disjoints
        for s in Zones:
            if t < s:
                a, b = zones[t], zones[s]
                disjointes = (a["X"] + a["L"] <= b["X"] or b["X"] + b["L"] <= a["X"]
                              or a["Y"] + a["W"] <= b["Y"] or b["Y"] + b["W"] <= a["Y"])
                if not disjointes:
                    raise ValueError(f"Les zones {a['nom']} et {b['nom']} se chevauchent.")

    # Enveloppe des zones, incluant l'origine pour les configurations non retenues
    xmin = min(0, min(z["X"] for z in zones))
    xmax = max(0, max(z["X"] + z["L"] for z in zones))
    ymin = min(0, min(z["Y"] for z in zones))
    ymax = max(0, max(z["Y"] + z["W"] for z in zones))
    MX, MY = xmax - xmin, ymax - ymin          # grands nombres M, plus petits (donc meilleurs) que 10000
    aire_zones = sum(z["L"] * z["W"] for z in zones)

    # Paires de configurations de types différents (les seules qui peuvent se chevaucher)
    Paires = [(u, v) for u in Options for v in Options if u < v and cfg[u][0] != cfg[v][0]]

    m = gp.Model("packing")
    m.Params.OutputFlag = 1 if afficher_journal else 0
    m.Params.TimeLimit = temps_max

    # ---------------- Variables ----------------
    c = m.addVars(Options, Zones, vtype=GRB.BINARY, name="c")   # c[q, t] = c_ijt
    m1 = m.addVars(Options, vtype=GRB.BINARY, name="m1")        # orientation d'origine
    m2 = m.addVars(Options, vtype=GRB.BINARY, name="m2")        # rotation de 90 degrés
    x = m.addVars(Options, lb=xmin, ub=xmax, name="x")          # coin bas-gauche
    y = m.addVars(Options, lb=ymin, ub=ymax, name="y")
    aUV = m.addVars(Paires, vtype=GRB.BINARY, name="aUV")       # u à gauche de v
    aVU = m.addVars(Paires, vtype=GRB.BINARY, name="aVU")       # v à gauche de u
    bUV = m.addVars(Paires, vtype=GRB.BINARY, name="bUV")       # u en dessous de v
    bVU = m.addVars(Paires, vtype=GRB.BINARY, name="bVU")       # v en dessous de u

    # Expressions utiles
    retenue = {q: gp.quicksum(c[q, t] for t in Zones) for q in Options}
    dx = {q: cfg[q][2] * m1[q] + cfg[q][3] * m2[q] for q in Options}   # dimension selon x
    dy = {q: cfg[q][3] * m1[q] + cfg[q][2] * m2[q] for q in Options}   # dimension selon y
    aire_publiee = gp.quicksum(c[q, t] * types[cfg[q][0]]["w"] * types[cfg[q][0]]["l"] for q in Options for t in Zones)
    aire_rectangles = gp.quicksum(c[q, t] * cfg[q][2] * cfg[q][3] for q in Options for t in Zones)

    # ---------------- Objectif (1.1) ----------------
    m.setObjective(aire_zones - (1 - mode_objectif) * aire_publiee - mode_objectif * aire_rectangles, GRB.MINIMIZE)

    # ---------------- Contraintes ----------------
    for t in Zones:                                   # (1.2) occupation minimale de chaque zone
        m.addConstr(gp.quicksum(c[q, t] for q in Options) >= toutes_zones_utilisees)
    for i in Classes:                                 # (1.3) une seule configuration, dans une seule zone, par type
        m.addConstr(gp.quicksum(c[q, t] for q in Options if cfg[q][0] == i for t in Zones) == 1)
    for q in Options:
        m.addConstr(m1[q] + m2[q] == retenue[q])      # (1.4) une orientation si la configuration est retenue
        # (1.5) à (1.8) inclusion dans la zone choisie
        m.addConstr(x[q] + dx[q] <= gp.quicksum(c[q, t] * (zones[t]["X"] + zones[t]["L"]) for t in Zones))
        m.addConstr(x[q] >= gp.quicksum(c[q, t] * zones[t]["X"] for t in Zones))
        m.addConstr(y[q] + dy[q] <= gp.quicksum(c[q, t] * (zones[t]["Y"] + zones[t]["W"]) for t in Zones))
        m.addConstr(y[q] >= gp.quicksum(c[q, t] * zones[t]["Y"] for t in Zones))
    for (u, v) in Paires:                             # (1.9) et (1.10) les quatre directions de séparation
        m.addConstr(x[u] + dx[u] <= x[v] + MX * (1 - aUV[u, v]))
        m.addConstr(x[v] + dx[v] <= x[u] + MX * (1 - aVU[u, v]))
        m.addConstr(y[u] + dy[u] <= y[v] + MY * (1 - bUV[u, v]))
        m.addConstr(y[v] + dy[v] <= y[u] + MY * (1 - bVU[u, v]))
        for t in Zones:                               # (1.11) au moins une séparation si même zone
            m.addConstr(aUV[u, v] + aVU[u, v] + bUV[u, v] + bVU[u, v] >= c[u, t] + c[v, t] - 1)
    # (1.12) les variables binaires sont déclarées avec vtype=GRB.BINARY

    m.optimize()

    # ---------------- Résultats ----------------
    res = {"statut": m.Status, "nb_variables": m.NumVars, "nb_binaires": m.NumBinVars,
           "nb_contraintes": m.NumConstrs, "temps": m.Runtime, "plan": []}
    if m.SolCount == 0:
        return res
    res["objectif"] = m.ObjVal
    res["aire_zones"] = aire_zones
    res["aire_rectangles"] = aire_rectangles.getValue()
    for q in Options:
        for t in Zones:
            if c[q, t].X > 0.5:
                i, j, l, w = cfg[q]
                res["plan"].append({"type": types[i]["nom"], "bloc": j + 1, "zone": zones[t]["nom"],
                                    "rotation": 90 if m2[q].X > 0.5 else 0, "x": round(x[q].X, 2), "y": round(y[q].X, 2),
                                    "dx": round(dx[q].getValue(), 2), "dy": round(dy[q].getValue(), 2)})
    return res


def afficher_resultats(res):
    """Affichage équivalent au bloc execute du modèle OPL."""
    print(f"\nStatut Gurobi : {res['statut']} (2 = optimal, 3 = infaisable, 9 = limite de temps)")
    print(f"Taille du modèle : {res['nb_variables']} variables dont {res['nb_binaires']} binaires, "
          f"{res['nb_contraintes']} contraintes ; temps : {res['temps']:.2f} s")
    if not res["plan"]:
        print("Aucune solution trouvée.")
        return
    print("Objectif =", round(res["objectif"], 2))
    print("Aire totale des zones =", res["aire_zones"])
    print("Aire des rectangles retenus =", round(res["aire_rectangles"], 2))
    print(f"Couverture (%) = {100 * res['aire_rectangles'] / res['aire_zones']:.1f}")
    print(f"{'Type':<15}{'Bloc':>5}  {'Zone':<8}{'Rotation':>9}{'x':>8}{'y':>8}{'dx':>8}{'dy':>8}")
    for p in res["plan"]:
        print(f"{p['type']:<15}{p['bloc']:>5}  {p['zone']:<8}{p['rotation']:>9}{p['x']:>8}{p['y']:>8}{p['dx']:>8}{p['dy']:>8}")