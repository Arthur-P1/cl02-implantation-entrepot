# Point d'entrée du projet : lance toute la chaîne dans l'ordre, pour chaque cas de CAS.
#   0) Lecture des données d'entrée (fichiers Excel du dossier entrees)
#   1) Clustering : SAH et AAS produisent les blocs possibles de chaque type
#   2) Packing exact : MILP résolu avec Gurobi (seulement si la licence le permet)
#   3) Packing approché : heuristique gloutonne puis recuit simulé
#   4) Indicateurs de chaque plan : occupation de l'espace et, si les feuilles Quais et Demandes
#      sont remplies, exploitation (distance pondérée aux quais)
#   5) Images dans le dossier resultats (vidé au début de chaque lancement) : plans et diagrammes spaghetti
import gurobipy as gp
from donnees import charger_cas
from sah_aas import generer_blocs
from milp import resoudre_milp, afficher_resultats
from heuristique import glouton, recuit_simule, afficher_plan
from exploitation import indicateurs, afficher_indicateurs
from dessin import tracer_plan, tracer_spaghetti, DOSSIER_RESULTATS

# Cas à traiter : (titre affiché, fichier Excel du dossier entrees, préfixe des images)
CAS = [
    ("Cas jouet", "cas_jouet.xlsx", "jouet"),
    ("Cas réel (Xiangtai)", "cas_reel.xlsx", "reel"),
]
NB_LANCEMENTS_RECUIT = 3   # le recuit dépend du hasard : on le lance plusieurs fois et on garde le meilleur


def traiter_cas(titre, zones, types, exploitation, prefixe):
    """Enchaîne les étapes 1 à 5 pour un cas et retourne les indicateurs de chaque plan obtenu."""
    print("\n" + "=" * 70)
    print(titre.upper())
    print("=" * 70)
    plans = {}   # méthode -> (liste des blocs placés, suffixe des images)

    # 1) Clustering
    blocs = generer_blocs(types)
    print(f"\n[1] Clustering : {sum(len(b) for b in blocs.values())} blocs possibles")
    for nom, liste in blocs.items():
        print(f"    {nom:<15}{len(liste):>4} blocs")

    # 2) Méthode exacte
    print("\n[2] Méthode exacte (MILP, Gurobi)")
    try:
        res = resoudre_milp(types, zones, blocs, afficher_journal=False)
        afficher_resultats(res)
        if res["plan"]:
            plans["Exacte (MILP)"] = (res["plan"], "milp")
    except gp.GurobiError as erreur:
        print(f"    Impossible de résoudre le modèle exact : {erreur}")
        print("    (modèle trop grand pour la version gratuite du solveur : on passe à la méthode approchée)")

    # 3) Méthode approchée
    print("\n[3] Méthode approchée")
    g = glouton(types, zones, blocs)
    afficher_plan(g, zones, "Heuristique gloutonne")
    meilleur = None
    for graine in range(NB_LANCEMENTS_RECUIT):
        r = recuit_simule(types, zones, blocs, graine=graine)
        if meilleur is None or r["valeur"] < meilleur["valeur"]:
            meilleur = r
    afficher_plan(meilleur, zones, f"Recuit simulé (meilleur de {NB_LANCEMENTS_RECUIT} lancements)")
    plans["Glouton"] = (g["places"], "glouton")
    plans["Recuit simulé"] = (meilleur["places"], "recuit")

    # 4) et 5) Indicateurs et images
    print("\n[4] Indicateurs des plans")
    if exploitation is None:
        print("    Feuilles Quais et Demandes vides : seule l'occupation de l'espace est mesurée.")
    resultats = {}
    for methode, (places, suffixe) in plans.items():
        ind = indicateurs(places, zones, types, exploitation)
        afficher_indicateurs(ind, methode)
        tracer_plan(zones, places, types, f"{titre} - {methode}", f"{prefixe}_{suffixe}")
        if exploitation is not None:
            tracer_spaghetti(zones, places, types, exploitation, ind["distance_ponderee"],
                             f"{titre} - {methode}", f"{prefixe}_{suffixe}_spaghetti")
        resultats[methode] = ind
    return resultats


def main():
    for image in DOSSIER_RESULTATS.glob("*.png"):     # on retire les images du lancement précédent
        image.unlink()
    bilan = {}
    for titre, fichier, prefixe in CAS:
        zones, types, exploitation = charger_cas(fichier)
        bilan[titre] = traiter_cas(titre, zones, types, exploitation, prefixe)

    print("\n" + "=" * 70)
    print("BILAN")
    print("=" * 70)
    print(f"{'Cas':<22}{'Méthode':<16}{'Couverture (%)':>15}{'Compacité (%)':>15}{'Distance pondérée':>19}")
    for cas, par_methode in bilan.items():
        for methode, ind in par_methode.items():
            dist = f"{ind['distance_ponderee']:.0f}" if ind["distance_ponderee"] is not None else "-"
            print(f"{cas:<22}{methode:<16}{ind['couverture']:>15.1f}{ind['compacite']:>15.1f}{dist:>19}")
    print("\nLes plans et les diagrammes spaghetti sont enregistrés en images dans le dossier resultats.")


if __name__ == "__main__":
    main()