# Ajout au-delà de l'article (Partie 3) : implantation du cas réel avec des allées de circulation
# entre les blocs et le long des murs. Le script main.py, lui, reproduit la méthode de l'article.
#   0) Choix de l'utilisateur : sens de circulation et largeur du chariot -> largeur A des allées
#   1) Clustering : SAH et AAS (inchangés)
#   2) Packing approché (recuit simulé, qui part du plan glouton) sur des zones réduites et des blocs agrandis de A
#   3) Retour aux vrais blocs, indicateurs et plan
#   4) Chemins réels dans les allées : distance pondérée réelle (comparée à la distance idéale)
#      et diagramme spaghetti réel (dossier resultats)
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


def main():
    A, libelle = demander_largeur_allee()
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

    # 2) Recuit simulé sur les zones réduites et les blocs agrandis
    print(f"\n[2] Recuit simulé avec allées de {A:g} m")
    zones_packing, blocs_packing = zones_reduites(zones, A), blocs_agrandis(blocs, A)
    meilleur = None
    for graine in range(NB_LANCEMENTS_RECUIT):
        r = recuit_simule(types, zones_packing, blocs_packing, graine=graine)
        if meilleur is None or r["valeur"] < meilleur["valeur"]:
            meilleur = r

    # 3) Retour aux vrais blocs, indicateurs et plan
    places = vrais_blocs(meilleur["places"], A)
    meilleur["places"] = places
    afficher_plan(meilleur, zones, f"Recuit simulé (meilleur de {NB_LANCEMENTS_RECUIT} lancements)")
    ind = indicateurs(places, zones, types, exploitation)
    afficher_indicateurs(ind, "Recuit simulé")
    places_noms = {p["type"] for p in places}
    non_places = [t["nom"] for t in types if t["nom"] not in places_noms]
    tracer_plan(zones, places, types, titre, PREFIXE)

    # 4) Chemins réels dans les allées
    distance_reelle = None
    if exploitation is not None:
        acces = acces_reels(zones, places, exploitation["quais"], A)
        print("\n--- Distances idéale et réelle par type ---")
        print(f"{'Type':<15}{'Idéale (m)':>12}{'Réelle (m)':>12}{'Demande':>10}{'Demande x réelle':>18}")
        distance_reelle = 0
        for ligne in ind["detail"]:
            a = acces[ligne["type"]]
            if a is None:
                print(f"{ligne['type']:<15}{ligne['distance']:>12.1f}{'inaccessible':>12}")
                continue
            distance_reelle += ligne["demande"] * a["distance"]
            print(f"{ligne['type']:<15}{ligne['distance']:>12.1f}{a['distance']:>12.1f}{ligne['demande']:>10g}"
                  f"{ligne['demande'] * a['distance']:>18.0f}")
        tracer_spaghetti_reel(zones, places, types, exploitation, acces, distance_reelle, titre,
                              f"{PREFIXE}_spaghetti_reel")
        inaccessibles = [nom for nom, a in acces.items() if a is None]

    print("\n" + "=" * 70)
    print("BILAN")
    print("=" * 70)
    print(f"{'Couverture (%)':>15}{'Compacité (%)':>15}{'Distance idéale':>17}{'Distance réelle':>17}{'Types non placés':>18}")
    ideale = f"{ind['distance_ponderee']:.0f}" if ind["distance_ponderee"] is not None else "-"
    reelle = f"{distance_reelle:.0f}" if distance_reelle is not None else "-"
    print(f"{ind['couverture']:>15.1f}{ind['compacite']:>15.1f}{ideale:>17}{reelle:>17}{len(non_places):>18}")
    if distance_reelle:
        print(f"\nÉcart entre distance réelle et distance idéale : "
              f"+{100 * (distance_reelle / ind['distance_ponderee'] - 1):.1f} %.")
    if non_places:
        print(f"\nAttention : plan incomplet (non placé(s) : {', '.join(non_places)} ; indicateurs calculés sans eux). "
              "Soit ces types ne peuvent pas tenir avec ces allées, soit le recuit ne leur a pas trouvé de place.")
    if exploitation is not None and inaccessibles:
        print(f"\nAttention : bloc(s) sans entrée atteignable depuis un quai : {', '.join(inaccessibles)} "
              "(exclus de la distance réelle).")
    print(f"\nLes images sont enregistrées dans le dossier resultats (préfixe {PREFIXE}).")


if __name__ == "__main__":
    main()