# Dessins : plans d'implantation et diagrammes spaghetti, enregistrés en images dans le dossier resultats.
from pathlib import Path
import matplotlib
matplotlib.use("Agg")                 # on enregistre les images sans ouvrir de fenêtre
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from exploitation import centre, quai_le_plus_proche

DOSSIER_RESULTATS = Path(__file__).parent / "resultats"
COULEURS = ["#4C72B0", "#DD8452", "#55A868", "#C44E52", "#8172B3", "#937860", "#DA8BC3", "#8C8C8C"]


def dessiner_plan(ax, zones, places, types):
    """Dessine les zones (contours gris) et les blocs placés (rectangles colorés, une couleur par type)."""
    couleur = {t["nom"]: COULEURS[k % len(COULEURS)] for k, t in enumerate(types)}
    for z in zones:                                                    # zones
        ax.add_patch(Rectangle((z["X"], z["Y"]), z["L"], z["W"], fill=True, facecolor="#f2f2f2",
                               edgecolor="#555555", linewidth=1.5, linestyle="--"))
    for p in places:                                                   # blocs
        ax.add_patch(Rectangle((p["x"], p["y"]), p["dx"], p["dy"], facecolor=couleur[p["type"]],
                               edgecolor="black", linewidth=1, alpha=0.85))
        ax.text(p["x"] + p["dx"] / 2, p["y"] + p["dy"] / 2, f"{p['type']}\n{p['dx']:g} × {p['dy']:g} m",
                ha="center", va="center", fontsize=8, color="white", fontweight="bold",
                rotation=90 if p["dy"] > 2 * p["dx"] else 0)
    for z in zones:                                                    # noms des zones, au-dessus des blocs
        ax.text(z["X"], z["Y"] + z["W"], z["nom"], ha="left", va="bottom", fontsize=8, color="#333333")
    ax.set_aspect("equal")
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")


def cadrer(ax, zones, points=()):
    """Ajuste les limites des axes aux zones (et à d'éventuels points supplémentaires, comme les quais)."""
    xs = [z["X"] for z in zones] + [z["X"] + z["L"] for z in zones] + [p[0] for p in points]
    ys = [z["Y"] for z in zones] + [z["Y"] + z["W"] for z in zones] + [p[1] for p in points]
    marge_x, marge_y = 0.03 * (max(xs) - min(xs)), 0.05 * (max(ys) - min(ys))
    ax.set_xlim(min(xs) - marge_x, max(xs) + marge_x)
    ax.set_ylim(min(ys) - marge_y, max(ys) + marge_y)


def enregistrer(fig, nom_fichier):
    """Enregistre la figure dans resultats/<nom_fichier>.png et retourne le chemin."""
    DOSSIER_RESULTATS.mkdir(exist_ok=True)
    chemin = DOSSIER_RESULTATS / f"{nom_fichier}.png"
    fig.savefig(chemin, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return chemin


def tracer_plan(zones, places, types, titre, nom_fichier):
    """Dessine un plan d'implantation et l'enregistre dans resultats/<nom_fichier>.png."""
    aire_zones = sum(z["L"] * z["W"] for z in zones)
    aire_blocs = sum(p["dx"] * p["dy"] for p in places)
    fig, ax = plt.subplots(figsize=(10, 6))
    dessiner_plan(ax, zones, places, types)
    cadrer(ax, zones)
    ax.set_title(f"{titre} : couverture {100 * aire_blocs / aire_zones:.1f} %")
    return enregistrer(fig, nom_fichier)


def tracer_spaghetti(zones, places, types, exploitation, distance_ponderee, titre, nom_fichier):
    """Diagramme spaghetti : sur le plan, un trajet entre chaque bloc et son quai le plus proche
    (d'abord selon x, puis selon y), d'autant plus épais que la demande du type est forte."""
    fig, ax = plt.subplots(figsize=(10, 6))
    dessiner_plan(ax, zones, places, types)
    demande_max = max(exploitation["demandes"].values()) or 1
    for p in places:
        q, _ = quai_le_plus_proche(p, exploitation["quais"])
        cx, cy = centre(p)
        epaisseur = 1 + 7 * exploitation["demandes"][p["type"]] / demande_max
        ax.plot([q["X"], cx, cx], [q["Y"], q["Y"], cy], color="black", linewidth=epaisseur,
                alpha=0.6, solid_capstyle="round")
        ax.plot(cx, cy, "o", color="black", markersize=4)
    for q in exploitation["quais"]:
        ax.plot(q["X"], q["Y"], marker="^", color="red", markersize=14, markeredgecolor="black")
        ax.annotate(q["nom"], (q["X"], q["Y"]), textcoords="offset points", xytext=(8, -14), fontsize=9, color="red")
    cadrer(ax, zones, [(q["X"], q["Y"]) for q in exploitation["quais"]])
    ax.set_title(f"{titre} : distance pondérée aux quais {distance_ponderee:.0f}\n"
                 f"(épaisseur des traits proportionnelle à la demande)", fontsize=11)
    return enregistrer(fig, nom_fichier)


def tracer_spaghetti_reel(zones, places, types, exploitation, acces, distance_reelle, titre, nom_fichier):
    """Diagramme spaghetti réel : pour chaque bloc, le trajet qui suit les allées depuis le quai le plus proche
    jusqu'à l'entrée du bloc, puis jusqu'à son centre, d'autant plus épais que la demande du type est forte."""
    fig, ax = plt.subplots(figsize=(10, 6))
    dessiner_plan(ax, zones, places, types)
    demande_max = max(exploitation["demandes"].values()) or 1
    for nom, a in acces.items():
        if a is None:
            continue
        xs, ys = zip(*a["chemin"])
        epaisseur = 1 + 7 * exploitation["demandes"][nom] / demande_max
        ax.plot(xs, ys, color="black", linewidth=epaisseur, alpha=0.6, solid_capstyle="round", solid_joinstyle="round")
        ax.plot(xs[-1], ys[-1], "o", color="black", markersize=4)
    for q in exploitation["quais"]:
        ax.plot(q["X"], q["Y"], marker="^", color="red", markersize=14, markeredgecolor="black")
        ax.annotate(q["nom"], (q["X"], q["Y"]), textcoords="offset points", xytext=(8, -14), fontsize=9, color="red")
    cadrer(ax, zones, [(q["X"], q["Y"]) for q in exploitation["quais"]])
    ax.set_title(f"{titre} : distance pondérée réelle {distance_reelle:.0f}\n"
                 f"(trajets dans les allées ; épaisseur des traits proportionnelle à la demande)", fontsize=11)
    return enregistrer(fig, nom_fichier)