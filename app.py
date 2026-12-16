# Application web (Streamlit) : l'utilisateur remplit un formulaire (zones, types de rayonnages, quais, options),
# puis l'application génère l'implantation de l'entrepôt (Clustering SAH/AAS puis Packing) et ses résultats chiffrés.
# Lancement en local : bouton ▶ de VS Code (python app.py) ou, dans le terminal, streamlit run app.py
import pandas as pd
import streamlit as st
import gurobipy as gp
from donnees import charger_cas
from sah_aas import generer_blocs
from milp import resoudre_milp
from heuristique import recuit_simule
from circulation import largeur_allee, zones_reduites, blocs_agrandis, vrais_blocs, acces_reels
from exploitation import indicateurs
from dessin import tracer_plan, tracer_spaghetti, tracer_spaghetti_reel

# Lancement avec le bouton ▶ de VS Code (python app.py) : on démarre le serveur Streamlit, qui relance ce fichier
if __name__ == "__main__" and not st.runtime.exists():
    import sys
    from streamlit.web import cli
    sys.argv = ["streamlit", "run", __file__]
    sys.exit(cli.main())

LIMITE_LICENCE = 2000        # nombre maximal de variables accepté par la licence gratuite de Gurobi
NB_LANCEMENTS_RECUIT = 3

# Champs à remplir : (clé, libellé affiché, aide détaillée, nombre entier ?, valeur minimale)
CHAMPS_ZONE = [
    ("L", "Longueur L (m)",
     "Longueur de la zone rectangulaire, mesurée selon l'axe x (horizontal). "
     "Exemple : une zone qui va de x = 0 à x = 102 m a L = 102.", False, 0.0),
    ("W", "Largeur W (m)",
     "Largeur de la zone rectangulaire, mesurée selon l'axe y (vertical). "
     "Exemple : une zone qui va de y = 0 à y = 36 m a W = 36.", False, 0.0),
    ("X", "Position X du coin bas-gauche (m)",
     "Abscisse du coin en bas à gauche de la zone, dans le repère de l'entrepôt (x vers la droite). "
     "Les zones ne doivent pas se chevaucher ; elles peuvent se toucher. "
     "Deux zones séparées de moins de 2 m sont considérées comme reliées par un passage.", False, None),
    ("Y", "Position Y du coin bas-gauche (m)",
     "Ordonnée du coin en bas à gauche de la zone, dans le repère de l'entrepôt (y vers le haut). "
     "Exemple : une zone posée au-dessus d'une zone de largeur 42 m qui commence en y = 0 a Y = 42.",
     False, None),
]
CHAMPS_TYPE = [
    ("l", "Longueur d'un rayonnage l (m)",
     "Longueur au sol d'un seul rayonnage, dans le sens de la rangée : les rayonnages d'une rangée sont posés "
     "côte à côte selon cette dimension. Exemple : Plat 1 de l'article, l = 3 m.", False, 0.0),
    ("w", "Largeur d'un rayonnage w (m)",
     "Profondeur au sol d'un seul rayonnage, perpendiculaire à la rangée. Deux rangées sont adossées "
     "(dos à dos) selon cette dimension. Exemple : Plat 1 de l'article, w = 10,6 m.", False, 0.0),
    ("f", "Nombre de rayonnages f",
     "Nombre total de rayonnages de ce type à implanter. Ils seront tous regroupés dans un seul bloc "
     "(stockage par classe). Exemple : 24 rayonnages de Plat 1 ; 344 pour le transstockeur.", True, 1),
    ("L0", "Longueur maximale d'un bloc L0 (m)",
     "Longueur maximale autorisée pour le bloc de ce type (selon x) : seuls les blocs de longueur au plus L0 "
     "sont proposés. En général, on met la longueur de la zone où ce type doit aller, ou celle de la plus "
     "grande zone si ce n'est pas imposé. Le cadre tourné (W0 x L0) est aussi testé automatiquement. "
     "Attention : une valeur trop petite supprime des formes de bloc possibles.", False, 0.0),
    ("W0", "Largeur maximale d'un bloc W0 (m)",
     "Largeur maximale autorisée pour le bloc de ce type (selon y) : seuls les blocs de largeur au plus W0 "
     "sont proposés. En général, on met la largeur de la zone où ce type doit aller, ou celle de la plus "
     "grande zone si ce n'est pas imposé. Exemple de l'article : 96 x 42 m, les dimensions de la zone 2.",
     False, 0.0),
    ("p1", "Largeur de l'allée latérale p1 (m)",
     "Largeur d'une allée placée au bout des rangées, à l'intérieur du bloc : elle permet d'entrer dans les "
     "allées entre rangées et d'en sortir. Elle s'ajoute à la longueur du bloc (n1 fois). "
     "Exemple : 6 m pour un chariot élévateur, 1 m pour l'ASRS.", False, 0.0),
    ("p2", "Largeur de l'allée entre rangées p2 (m)",
     "Largeur de l'allée de desserte entre les rangées, à l'intérieur du bloc : c'est là qu'on circule pour "
     "prélever. Les rangées vont par paires dos à dos, avec une allée p2 par paire. "
     "Exemple : 4 rangées = 2 paires = 2 allées p2.", False, 0.0),
    ("p3", "Jeu entre deux rayonnages p3 (m)",
     "Petit espace entre deux rayonnages voisins d'une même rangée (montage, tolérance). Ce n'est pas une "
     "allée : on n'y circule pas. Exemple : 0,1 m.", False, 0.0),
    ("n1", "Nombre d'allées latérales n1",
     "Nombre d'allées p1 dans le bloc : 0 = aucune allée latérale ; 1 = une allée à un bout des rangées "
     "(cas le plus courant) ; 2 = une allée à chaque bout (rangées longues). "
     "Longueur du bloc = i x (l + p3) + n1 x p1, avec i rayonnages par rangée.", True, 0),
    ("demande", "Demande (prélèvements par jour)",
     "Nombre moyen de prélèvements par jour dans ce type de rayonnage. Elle ne change pas le plan : elle sert "
     "à pondérer les distances parcourues (distance pondérée = somme de demande x distance au quai) et "
     "l'épaisseur des traits du diagramme spaghetti. Si elle est inconnue, on peut mettre le nombre de "
     "rayonnages f.", False, 0.0),
]
CHAMPS_QUAI = [
    ("X", "Position X (m)",
     "Abscisse du quai (point d'entrée et de sortie des marchandises), dans le même repère que les zones. "
     "Le quai doit être sur une zone ou sur son bord. Exemple de l'article : quai en (100, 0).", False, None),
    ("Y", "Position Y (m)",
     "Ordonnée du quai, dans le même repère que les zones. Exemple : Y = 0 pour un quai sur le bord bas "
     "de l'entrepôt.", False, None),
]
AIDE_NB_ZONES = ("Nombre de rectangles qui découpent la surface utilisable de l'entrepôt (étape Layout de "
                 "l'article). Un entrepôt de forme irrégulière se découpe en plusieurs rectangles ; chaque bloc "
                 "de rayonnages sera placé entièrement dans une seule zone. Exemple de l'article : 3 zones.")
AIDE_NB_TYPES = ("Nombre de familles de rayonnages différentes (dimensions, équipement). Tous les rayonnages d'un "
                 "même type sont regroupés en un seul bloc. Exemple de l'article : 6 types (4 types de "
                 "rayonnages plats, le transstockeur et l'ASRS).")
AIDE_NB_QUAIS = ("Nombre de quais, c'est-à-dire de points d'entrée et de sortie des marchandises. Chaque type "
                 "est rattaché au quai le plus proche pour calculer les distances. Exemple de l'article : 1 quai.")
AIDE_CIRCULATION = ("Allées de circulation entre les blocs et le long des murs, pour accéder à chaque bloc depuis "
                    "le quai (notre ajout : l'article place les blocs bord à bord). Aucune = comme l'article. "
                    "Sens unique : allée de largeur chariot + 1 m. Double sens : 2 chariots + 1,4 m "
                    "(règle du cours CL02). Des allées plus larges rendent les blocs accessibles mais réduisent "
                    "la place disponible : certains types peuvent ne plus tenir.")
AIDE_CHARIOT = ("Largeur du chariot de manutention qui circule dans les allées, en mètres (souvent 1 à 1,5 m). "
                "Exemple : 1,2 m donne une allée de 2,2 m en sens unique et de 3,8 m en double sens.")
AIDE_MILP = (f"Méthode exacte de l'article (MILP résolu avec Gurobi) : elle garantit le meilleur plan, mais la "
             f"licence gratuite de Gurobi limite le modèle à {LIMITE_LICENCE} variables. Au-delà (c'est le cas de "
             "l'entrepôt de l'article), seule la méthode approchée (recuit simulé) est utilisée.")


def champ(label, cle, aide, entier, minimum):
    """Case numérique vide au départ (l'utilisateur doit la remplir)."""
    if entier:
        return st.number_input(label, min_value=minimum, value=None, step=1, help=aide, key=cle,
                               placeholder="à remplir")
    return st.number_input(label, min_value=minimum, value=None, step=0.1, format="%.2f", help=aide, key=cle,
                           placeholder="à remplir")


def remplir_exemple():
    """Remplit le formulaire avec les données du cas réel de l'article (bouton facultatif, pour tester)."""
    zones, types, exploitation = charger_cas("cas_reel.xlsx")
    s = st.session_state
    s["nb_zones"], s["nb_types"], s["nb_quais"] = len(zones), len(types), len(exploitation["quais"])
    for k, z in enumerate(zones):
        for cle, *_ in CHAMPS_ZONE:
            s[f"zone{k}_{cle}"] = float(z[cle])
    for k, t in enumerate(types):
        s[f"type{k}_nom"] = t["nom"]
        for cle, _, _, entier, _ in CHAMPS_TYPE:
            v = exploitation["demandes"][t["nom"]] if cle == "demande" else t[cle]
            s[f"type{k}_{cle}"] = int(v) if entier else float(v)
    for k, q in enumerate(exploitation["quais"]):
        for cle, *_ in CHAMPS_QUAI:
            s[f"quai{k}_{cle}"] = float(q[cle])
    s["circulation"], s["chariot"] = "Sens unique", 1.2


def lire_formulaire(nb_zones, nb_types, nb_quais, circulation, chariot):
    """Récupère les données saisies. Retourne (zones, types, exploitation, liste des informations manquantes)."""
    s, manques = st.session_state, []
    zones, types, quais, demandes = [], [], [], {}
    for k in range(nb_zones):
        z = {"nom": f"Zone {k + 1}"}
        for cle, label, *_ in CHAMPS_ZONE:
            z[cle] = s.get(f"zone{k}_{cle}")
            if z[cle] is None:
                manques.append(f"Zone {k + 1} : {label}")
        zones.append(z)
    for k in range(nb_types):
        nom = (s.get(f"type{k}_nom") or "").strip()
        if not nom:
            manques.append(f"Type {k + 1} : nom")
        t = {"nom": nom}
        for cle, label, *_ in CHAMPS_TYPE:
            v = s.get(f"type{k}_{cle}")
            if v is None:
                manques.append(f"Type {k + 1} ({nom or 'sans nom'}) : {label}")
            if cle == "demande":
                demandes[nom] = v
            else:
                t[cle] = v
        types.append(t)
    for k in range(nb_quais):
        q = {"nom": f"Quai {k + 1}"}
        for cle, label, *_ in CHAMPS_QUAI:
            q[cle] = s.get(f"quai{k}_{cle}")
            if q[cle] is None:
                manques.append(f"Quai {k + 1} : {label}")
        quais.append(q)
    if circulation != "Aucune" and chariot is None:
        manques.append("Circulation : largeur du chariot")
    for t in types:                                       # dimensions qui doivent être strictement positives
        for cle in ("l", "w", "L0", "W0"):
            if t.get(cle) == 0:
                manques.append(f"Type {t['nom']} : {cle} doit être strictement positif")
    for z in zones:
        for cle in ("L", "W"):
            if z.get(cle) == 0:
                manques.append(f"{z['nom']} : {cle} doit être strictement positif")
    noms = [t["nom"] for t in types if t["nom"]]
    for nom in sorted({n for n in noms if noms.count(n) > 1}):
        manques.append(f"Le nom de type « {nom} » est utilisé deux fois")
    return zones, types, {"quais": quais, "demandes": demandes}, manques


def taille_milp(types, zones, blocs):
    """Nombre de variables du MILP (même construction que milp.py), pour savoir s'il passe la licence gratuite."""
    cfg = [t["nom"] for t in types for _ in blocs[t["nom"]]]
    paires = sum(1 for u in range(len(cfg)) for v in range(u + 1, len(cfg)) if cfg[u] != cfg[v])
    return len(cfg) * (len(zones) + 4) + 4 * paires


# ------------------------------------------------------------------
# Formulaire
# ------------------------------------------------------------------
st.set_page_config(page_title="Implantation d'entrepôt - CL02", layout="wide")
st.title("Implantation d'un entrepôt irrégulier par classes")
st.write("Remplissez les quatre étapes ci-dessous, puis cliquez sur « Générer la solution ». "
         "Méthode de Zhang et al. (2024) : l'entrepôt est découpé en zones rectangulaires, les rayonnages d'un même "
         "type sont regroupés en un bloc (SAH/AAS), puis les blocs sont placés dans les zones. Notre ajout : "
         "des allées de circulation autour des blocs et les trajets réels depuis les quais.")
st.button("Remplir avec l'exemple de l'article (pour tester)", on_click=remplir_exemple)

st.header("1. L'entrepôt : zones rectangulaires")
st.caption("Découpez la surface de l'entrepôt en rectangles. Repère : x vers la droite, y vers le haut, en mètres.")
nb_zones = st.number_input("Nombre de zones", min_value=1, max_value=10, value=None, step=1, key="nb_zones",
                           placeholder="à remplir", help=AIDE_NB_ZONES)
for k in range(nb_zones or 0):
    st.markdown(f"**Zone {k + 1}**")
    for colonne, (cle, label, aide, entier, minimum) in zip(st.columns(4), CHAMPS_ZONE):
        with colonne:
            champ(label, f"zone{k}_{cle}", aide, entier, minimum)

st.header("2. Les types de rayonnages")
st.caption("Les rayonnages d'un même type seront regroupés en un seul bloc.")
nb_types = st.number_input("Nombre de types de rayonnages", min_value=1, max_value=15, value=None, step=1,
                           key="nb_types", placeholder="à remplir", help=AIDE_NB_TYPES)
for k in range(nb_types or 0):
    with st.expander(f"Type {k + 1} : {st.session_state.get(f'type{k}_nom') or 'à remplir'}", expanded=True):
        st.text_input("Nom du type", key=f"type{k}_nom", placeholder="par exemple : Transstockeur",
                      help="Nom libre qui identifie ce type de rayonnage dans les résultats (doit être unique).")
        colonnes = st.columns(5)
        for n, (cle, label, aide, entier, minimum) in enumerate(CHAMPS_TYPE):
            with colonnes[n % 5]:
                champ(label, f"type{k}_{cle}", aide, entier, minimum)

st.header("3. Les quais")
st.caption("Points d'entrée et de sortie des marchandises : ils servent à mesurer les distances parcourues.")
nb_quais = st.number_input("Nombre de quais", min_value=1, max_value=10, value=None, step=1, key="nb_quais",
                           placeholder="à remplir", help=AIDE_NB_QUAIS)
for k in range(nb_quais or 0):
    st.markdown(f"**Quai {k + 1}**")
    for colonne, (cle, label, aide, entier, minimum) in zip(st.columns(4), CHAMPS_QUAI):
        with colonne:
            champ(label, f"quai{k}_{cle}", aide, entier, minimum)

st.header("4. Circulation et méthode")
col1, col2, col3 = st.columns(3)
with col1:
    circulation = st.radio("Allées de circulation entre les blocs", ["Aucune", "Sens unique", "Double sens"],
                           key="circulation", help=AIDE_CIRCULATION)
with col2:
    chariot = st.number_input("Largeur du chariot (m)", min_value=0.1, value=None, step=0.1, key="chariot",
                              placeholder="à remplir", disabled=circulation == "Aucune",
                              help=AIDE_CHARIOT)
with col3:
    avec_milp = st.checkbox("Tenter aussi la méthode exacte (MILP, Gurobi)", value=True, help=AIDE_MILP)

# ------------------------------------------------------------------
# Calcul et résultats
# ------------------------------------------------------------------
if st.button("Générer la solution", type="primary"):
    if not (nb_zones and nb_types and nb_quais):
        st.error("Indiquez d'abord le nombre de zones, de types de rayonnages et de quais.")
        st.stop()
    zones, types, exploitation, manques = lire_formulaire(nb_zones, nb_types, nb_quais, circulation, chariot)
    if manques:
        st.error("Informations manquantes ou incorrectes :\n\n" + "\n".join(f"- {m}" for m in manques))
        st.stop()
    A = 0 if circulation == "Aucune" else largeur_allee(chariot, circulation == "Double sens")
    try:
        zones_packing = zones_reduites(zones, A)
    except ValueError as erreur:
        st.error(str(erreur))
        st.stop()

    with st.spinner("Calcul en cours (clustering, puis placement des blocs)..."):
        blocs = generer_blocs(types)
        sans_bloc = [nom for nom, liste in blocs.items() if not liste]
        blocs_packing = blocs_agrandis(blocs, A)
        plans = {}
        if avec_milp:
            nb_var = taille_milp(types, zones_packing, blocs_packing)
            if sans_bloc:
                st.info("MILP non lancé : un type n'a aucun bloc possible.")
            elif nb_var > LIMITE_LICENCE:
                st.info(f"MILP non lancé : le modèle aurait {nb_var} variables, au-delà des {LIMITE_LICENCE} "
                        "de la licence gratuite de Gurobi. Seule la méthode approchée est utilisée.")
            else:
                try:
                    res = resoudre_milp(types, zones_packing, blocs_packing, temps_max=60, afficher_journal=False)
                    if res["plan"]:
                        plans["Méthode exacte (MILP)"] = vrais_blocs(res["plan"], A)
                    else:
                        st.info("MILP : aucune solution réalisable (tous les types ne peuvent pas être placés ensemble).")
                except gp.GurobiError as erreur:
                    st.info(f"MILP impossible : {erreur}")
        meilleur = None                       # recuit simulé (part du plan glouton), meilleur de plusieurs lancements
        for graine in range(NB_LANCEMENTS_RECUIT):
            r = recuit_simule(types, zones_packing, blocs_packing, graine=graine)
            if meilleur is None or r["valeur"] < meilleur["valeur"]:
                meilleur = r
        plans["Méthode approchée (recuit simulé)"] = vrais_blocs(meilleur["places"], A)

    st.header("Résultats")
    titre_allees = "sans allées" if A == 0 else f"allées de {A:g} m ({circulation.lower()})"
    st.write(f"Clustering : **{sum(len(b) for b in blocs.values())} blocs possibles** ; {titre_allees}.")
    if sans_bloc:
        st.warning(f"Aucun bloc possible pour : {', '.join(sans_bloc)} (L0 x W0 trop petit pour ses rayonnages).")
    for onglet, (methode, places) in zip(st.tabs(list(plans)), plans.items()):
        with onglet:
            ind = indicateurs(places, zones, types, exploitation)
            non_places = [t["nom"] for t in types if t["nom"] not in {p["type"] for p in places}]
            if non_places:
                st.warning(f"Plan incomplet : {', '.join(non_places)} non placé(s) (indicateurs calculés sans eux). "
                           "Soit ces types ne peuvent pas tenir avec ces allées, soit la méthode ne leur a pas "
                           "trouvé de place.")
            acces, distance_reelle = None, None
            if A > 0:
                acces = acces_reels(zones, places, exploitation["quais"], A)
                distance_reelle = sum(exploitation["demandes"][n] * a["distance"]
                                      for n, a in acces.items() if a is not None)

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Couverture des zones", f"{ind['couverture']:.1f} %")
            c2.metric("Compacité des blocs", f"{ind['compacite']:.1f} %")
            c3.metric("Distance pondérée idéale", f"{ind['distance_ponderee']:.0f}")
            c4.metric("Distance pondérée réelle", "-" if distance_reelle is None else f"{distance_reelle:.0f}")

            detail = pd.DataFrame([{"Type": p["type"], "Zone": p["zone"], "x (m)": p["x"], "y (m)": p["y"],
                                    "Longueur (m)": p["dx"], "Largeur (m)": p["dy"], "Rotation (°)": p["rotation"],
                                    "Compacité (%)": round(l["compacite"], 1), "Demande": l["demande"],
                                    "Distance idéale (m)": round(l["distance"], 1)}
                                   for p, l in zip(places, ind["detail"])])
            if acces is not None:
                detail["Distance réelle (m)"] = ["inaccessible" if acces[p["type"]] is None
                                                 else round(acces[p["type"]]["distance"], 1) for p in places]
            st.dataframe(detail, hide_index=True)

            titre = f"{methode}, {titre_allees}"
            nom = "web_" + ("milp" if "MILP" in methode else "recuit")
            st.image(str(tracer_plan(zones, places, types, titre, nom)))
            if acces is not None:
                st.image(str(tracer_spaghetti_reel(zones, places, types, exploitation, acces, distance_reelle,
                                                   titre, nom + "_spaghetti_reel")))
            else:
                st.image(str(tracer_spaghetti(zones, places, types, exploitation, ind["distance_ponderee"],
                                              titre, nom + "_spaghetti")))