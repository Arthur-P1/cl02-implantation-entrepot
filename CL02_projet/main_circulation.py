# Ajout au-delà de l'article (Partie 3) : implantation du cas réel avec des allées de circulation
# entre les blocs et le long des murs, puis prise en compte de la demande pour rapprocher des quais
# les types les plus demandés. Le script main.py, lui, reproduit la méthode de l'article.
#   0) Choix de l'utilisateur : sens de circulation, largeur du chariot (-> largeur A des allées) et poids w
#   1) Clustering : SAH et AAS (inchangés)
#   2) Phase 1 : recuit simulé qui minimise le vide seul (w = 0, objectif de l'article),
#      sur des zones réduites et des blocs agrandis de A
#   3) Phase 2 (si w > 0) : recuit qui part du plan de la phase 1 et minimise vide + demande x distance
#   4) Pour chaque plan : retour aux vrais blocs, indicateurs, chemins réels dans les allées,
#      plan et diagramme spaghetti réel (dossier resultats)
from donnees import charger_cas
from sah_aas import generer_blocs
from heuristique import recuit_simule, afficher_plan
from circulation import largeur_allee, zones_reduites, blocs_agrandis, vrais_blocs, acces_reels
from exploitation import indicateurs, afficher_indicateurs
from dessin import tracer_plan, tracer_spaghetti_reel, DOSSIER_RESULTATS

FICHIER = "cas_reel.xlsx"
PREFIXE = "reel_allees"     # préfixe des images de ce script
NB_LANCEMENTS_RECUIT = 3    # le recuit dépend du hasard : on le lance plusieurs fois et on garde le meilleur


def demander_largeur_allee():
    """Demande le sens de circulation et la largeur du chariot, puis retourne A (m) et le sens choisi.
    Entrée sans réponse = valeur proposée entre crochets."""
    print("Allées de circulation (cours CL02 : sens unique = chariot + 1 m ; double sens = 2 chariots + 1,4 m)")
    while True:
        sens = input("Sens de circulation : 1 = sens unique, 2 = double sens [2] : ").strip() or "2"
        if sens in ("1", "2"):
            break
        print("Réponse attendue : 1 ou 2.")
    while True:
        texte = input("Largeur du chariot (m) [1.2] : ").strip().replace(",", ".") or "1.2"
        try:
            largeur = float(texte)
        except ValueError:
            largeur = 0
        if largeur > 0:
            break
        print("Réponse attendue : un nombre positif, par exemple 1.2.")
    double_sens = sens == "2"
    A = largeur_allee(largeur, double_sens)
    libelle = "double sens" if double_sens else "sens unique"
    print(f"-> allées en {libelle} : A = {A:g} m")
    return A, libelle


def demander_poids():
    """Demande le poids w de la demande dans l'objectif (0 = vide seul comme l'article, 1 = distances seules)."""
    print("\nPrise en compte de la demande : note = (1 - w) x vide + w x distance pondérée (ramenée en m²)")
    while True:
        texte = input("Poids de l'exploitation w, entre 0 et 1 [0.5] : ").strip().replace(",", ".") or "0.5"
        try:
            w = float(texte)
        except ValueError:
            w = -1
        if 0 <= w <= 1:
            return w
        print("Réponse attendue : un nombre entre 0 et 1, par exemple 0.5.")


def meilleur_recuit(types, zones_packing, blocs_packing, **options):
    """Lance le recuit NB_LANCEMENTS_RECUIT fois (graines différentes) et garde la meilleure note."""
    meilleur = None
    for graine in range(NB_LANCEMENTS_RECUIT):
        r = recuit_simule(types, zones_packing, blocs_packing, graine=graine, **options)
        if meilleur is None or r["valeur"] < meilleur["valeur"]:
            meilleur = r
    return meilleur


def analyser(sol, A, zones, types, exploitation, titre, nom_images):
    """Retour aux vrais blocs, indicateurs, chemins réels et images d'un plan. Retourne la ligne du bilan."""
    places = vrais_blocs(sol["places"], A)
    afficher_plan({**sol, "places": places}, zones, titre)
    ind = indicateurs(places, zones, types, exploitation)
    afficher_indicateurs(ind, titre)
    tracer_plan(zones, places, types, titre, nom_images)
    acces = acces_reels(zones, places, exploitation["quais"], A)
    print(f"{'Type':<15}{'Idéale (m)':>12}{'Réelle (m)':>12}")
    distance_reelle = 0
    for ligne in ind["detail"]:
        a = acces[ligne["type"]]
        if a is None:
            print(f"{ligne['type']:<15}{ligne['distance']:>12.1f}{'inaccessible':>12}")
            continue
        distance_reelle += ligne["demande"] * a["distance"]
        print(f"{ligne['type']:<15}{ligne['distance']:>12.1f}{a['distance']:>12.1f}")
    tracer_spaghetti_reel(zones, places, types, exploitation, acces, distance_reelle, titre,
                          f"{nom_images}_spaghetti_reel")
    places_noms = {p["type"] for p in places}
    return {"couverture": ind["couverture"], "compacite": ind["compacite"], "ideale": ind["distance_ponderee"],
            "reelle": distance_reelle, "non_places": [t["nom"] for t in types if t["nom"] not in places_noms],
            "inaccessibles": [nom for nom, a in acces.items() if a is None]}


def main():
    A, libelle = demander_largeur_allee()
    w = demander_poids()
    titre = f"Cas réel, allées de {A:g} m ({libelle})"
    for image in DOSSIER_RESULTATS.glob(f"{PREFIXE}*.png"):    # on retire les images du lancement précédent
        image.unlink()
    zones, types, exploitation = charger_cas(FICHIER)

    print("\n" + "=" * 70)
    print(titre.upper())
    print("=" * 70)

    # 1) Clustering
    blocs = generer_blocs(types)
    print(f"\n[1] Clustering : {sum(len(b) for b in blocs.values())} blocs possibles")
    zones_packing, blocs_packing = zones_reduites(zones, A), blocs_agrandis(blocs, A)

    # 2) Phase 1 : vide seul (objectif de l'article)
    print("\n[2] Phase 1 : recuit simulé, vide seul (w = 0)")
    phase1 = meilleur_recuit(types, zones_packing, blocs_packing)
    bilan = {"Vide seul (w = 0)": analyser(phase1, A, zones, types, exploitation,
                                           f"{titre}, vide seul (w = 0)", f"{PREFIXE}_w0")}

    # 3) Phase 2 : vide + demande, en partant du plan de la phase 1
    if w > 0:
        print(f"\n[3] Phase 2 : recuit simulé, vide + demande (w = {w:g}), en partant du plan de la phase 1")
        phase2 = meilleur_recuit(types, zones_packing, blocs_packing, exploitation=exploitation, poids=w,
                                 depart=phase1)
        bilan[f"Avec demande (w = {w:g})"] = analyser(phase2, A, zones, types, exploitation,
                                                      f"{titre}, avec demande (w = {w:g})", f"{PREFIXE}_w{w:g}")

    print("\n" + "=" * 70)
    print("BILAN")
    print("=" * 70)
    print(f"{'Plan':<26}{'Couverture (%)':>15}{'Compacité (%)':>15}{'Distance idéale':>17}{'Distance réelle':>17}"
          f"{'Types non placés':>18}")
    for nom, b in bilan.items():
        print(f"{nom:<26}{b['couverture']:>15.1f}{b['compacite']:>15.1f}{b['ideale']:>17.0f}{b['reelle']:>17.0f}"
              f"{len(b['non_places']):>18}")
    if w > 0:
        b0, b1 = bilan["Vide seul (w = 0)"], bilan[f"Avec demande (w = {w:g})"]
        print(f"\nPrise en compte de la demande : distance réelle {100 * (b1['reelle'] / b0['reelle'] - 1):+.1f} %, "
              f"couverture {b1['couverture'] - b0['couverture']:+.1f} points.")
    for nom, b in bilan.items():
        if b["non_places"]:
            print(f"\nAttention ({nom}) : plan incomplet (non placé(s) : {', '.join(b['non_places'])} ; indicateurs "
                  "calculés sans eux). Soit ces types ne peuvent pas tenir avec ces allées, soit le recuit ne leur "
                  "a pas trouvé de place.")
        if b["inaccessibles"]:
            print(f"\nAttention ({nom}) : bloc(s) sans entrée atteignable depuis un quai : "
                  f"{', '.join(b['inaccessibles'])} (exclus de la distance réelle).")
    print(f"\nLes images sont enregistrées dans le dossier resultats (préfixe {PREFIXE}).")


if __name__ == "__main__":
    main()