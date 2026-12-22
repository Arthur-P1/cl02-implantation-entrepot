# Ajout au-delà de l'article : allées de circulation entre les blocs et le long des murs.
# L'article dimensionne les allées internes de chaque bloc (p1, p2) mais place les blocs bord à bord.
# Méthode : avant le Packing, chaque bloc est agrandi de A (A/2 de chaque côté) et chaque zone est réduite
# de A (A/2 de chaque côté). Après le Packing, chaque vrai bloc est remis au centre de son rectangle agrandi.
# Résultat : au moins A mètres entre deux blocs, et entre un bloc et le bord de sa zone.
# Les chemins réels (fin du fichier) servent ensuite au diagramme spaghetti : trajets qui suivent les allées.
from collections import deque


def largeur_allee(largeur_chariot, double_sens):
    """Largeur A d'une allée de circulation (cours CL02, manutention) :
    sens unique = largeur du chariot + 1 m ; double sens = largeur de 2 chariots + 1,4 m."""
    return 2 * largeur_chariot + 1.4 if double_sens else largeur_chariot + 1


def zones_reduites(zones, A):
    """Zones dans lesquelles on place les blocs agrandis : chaque bord recule de A/2."""
    reduites = []
    for z in zones:
        if z["L"] <= A or z["W"] <= A:
            raise ValueError(f"La zone {z['nom']} ({z['L']} x {z['W']} m) est trop petite pour des allées de {A} m.")
        reduites.append({**z, "X": z["X"] + A / 2, "Y": z["Y"] + A / 2, "L": z["L"] - A, "W": z["W"] - A})
    return reduites


def blocs_agrandis(blocs, A):
    """Blocs possibles de chaque type, agrandis de A dans les deux sens (allée de A/2 tout autour)."""
    return {nom: [(round(bx + A, 2), round(by + A, 2)) for (bx, by) in liste] for nom, liste in blocs.items()}


def vrais_blocs(places, A):
    """Remet chaque vrai bloc au centre de son rectangle agrandi (position et dimensions réelles)."""
    return [{**p, "x": round(p["x"] + A / 2, 2), "y": round(p["y"] + A / 2, 2),
             "dx": round(p["dx"] - A, 2), "dy": round(p["dy"] - A, 2)} for p in places]


# ------------------------------------------------------------------
# Chemins réels : trajets du quai jusqu'aux blocs en ne passant que par les allées
# ------------------------------------------------------------------
PAS = 0.5          # côté d'une case du quadrillage (m)
PASSAGE_MAX = 2    # hypothèse : deux zones séparées de moins de 2 m sont reliées (cloison avec ouvertures)


def surfaces_circulables(zones):
    """Rectangles (x1, y1, x2, y2) où l'on peut circuler : les zones, plus les bandes étroites
    (largeur <= PASSAGE_MAX) qui séparent deux zones voisines."""
    rects = [(z["X"], z["Y"], z["X"] + z["L"], z["Y"] + z["W"]) for z in zones]
    passages = []
    for k, a in enumerate(rects):
        for b in rects[k + 1:]:
            for g, d in ((a, b), (b, a)):
                if 0 < d[0] - g[2] <= PASSAGE_MAX and min(g[3], d[3]) > max(g[1], d[1]):     # côte à côte
                    passages.append((g[2], max(g[1], d[1]), d[0], min(g[3], d[3])))
                if 0 < d[1] - g[3] <= PASSAGE_MAX and min(g[2], d[2]) > max(g[0], d[0]):     # l'une au-dessus
                    passages.append((max(g[0], d[0]), g[3], min(g[2], d[2]), d[1]))
    return rects + passages


def quadrillage(zones, places):
    """Découpe l'entrepôt en cases de PAS x PAS : une case est libre si son centre est dans une surface
    circulable et hors de tout bloc."""
    rects = surfaces_circulables(zones)
    x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
    nx = round((max(r[2] for r in rects) - x0) / PAS)
    ny = round((max(r[3] for r in rects) - y0) / PAS)
    libre = set()
    for i in range(nx):
        cx = x0 + (i + 0.5) * PAS
        for j in range(ny):
            cy = y0 + (j + 0.5) * PAS
            dedans = any(r[0] <= cx <= r[2] and r[1] <= cy <= r[3] for r in rects)
            bloque = any(p["x"] < cx < p["x"] + p["dx"] and p["y"] < cy < p["y"] + p["dy"] for p in places)
            if dedans and not bloque:
                libre.add((i, j))
    return {"x0": x0, "y0": y0, "nx": nx, "ny": ny, "libre": libre}


def case(grille, x, y):
    """Case du quadrillage qui contient le point (x, y)."""
    i = min(max(int((x - grille["x0"]) / PAS), 0), grille["nx"] - 1)
    j = min(max(int((y - grille["y0"]) / PAS), 0), grille["ny"] - 1)
    return i, j


def centre_case(grille, c):
    """Coordonnées du centre d'une case."""
    return grille["x0"] + (c[0] + 0.5) * PAS, grille["y0"] + (c[1] + 0.5) * PAS


def parcours_depuis_quais(grille, quais):
    """Parcours en largeur (BFS) depuis tous les quais à la fois, en se déplaçant selon x ou y (comme un chariot).
    Donne, pour chaque case libre atteinte, le nombre de pas depuis le quai le plus proche et la case précédente."""
    pas, precedent, quai = {}, {}, {}
    file = deque()
    for q in quais:
        c = case(grille, q["X"], q["Y"])
        if c not in grille["libre"]:
            raise ValueError(f"Le quai {q['nom']} n'est pas sur une surface où l'on peut circuler.")
        if c not in pas:
            pas[c], precedent[c], quai[c] = 0, None, q
            file.append(c)
    while file:
        c = file.popleft()
        for v in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
            if v in grille["libre"] and v not in pas:
                pas[v], precedent[v], quai[v] = pas[c] + 1, c, quai[c]
                file.append(v)
    return pas, precedent, quai


def acces_reels(zones, places, quais, A):
    """Pour chaque bloc : entrée retenue, quai, distance réelle et trajet.
    Hypothèse : un bloc a une entrée au milieu de chacun de ses 4 côtés, dans l'allée ; on retient celle
    qui est la plus proche d'un quai par les allées. Distance réelle = trajet dans les allées jusqu'à
    l'entrée + trajet de l'entrée au centre du bloc (comme la distance idéale, qui va au centre).
    Retourne {nom du type: {...}} ; None pour un bloc dont aucune entrée n'est atteignable."""
    grille = quadrillage(zones, places)
    pas, precedent, quai = parcours_depuis_quais(grille, quais)
    acces = {}
    for p in places:
        cx, cy = p["x"] + p["dx"] / 2, p["y"] + p["dy"] / 2
        entrees = [(cx, p["y"] - A / 4), (cx, p["y"] + p["dy"] + A / 4),        # bas, haut
                   (p["x"] - A / 4, cy), (p["x"] + p["dx"] + A / 4, cy)]        # gauche, droite
        meilleur = None
        for (ex, ey) in entrees:
            c = case(grille, ex, ey)
            if c not in pas:
                continue
            px, py = centre_case(grille, c)
            q = quai[c]
            qx, qy = centre_case(grille, case(grille, q["X"], q["Y"]))
            # quai -> centre de sa case, puis les cases jusqu'à l'entrée, puis l'entrée -> centre du bloc
            d = abs(q["X"] - qx) + abs(q["Y"] - qy) + pas[c] * PAS + abs(px - cx) + abs(py - cy)
            if meilleur is None or d < meilleur[0]:
                meilleur = (d, c)
        if meilleur is None:
            acces[p["type"]] = None
            continue
        d, c = meilleur
        q = quai[c]
        chemin = [(cx, cy)]
        while c is not None:                      # on remonte de l'entrée jusqu'au quai
            chemin.append(centre_case(grille, c))
            c = precedent[c]
        chemin.append((q["X"], q["Y"]))
        acces[p["type"]] = {"quai": q["nom"], "distance": d, "chemin": chemin[::-1]}
    return acces