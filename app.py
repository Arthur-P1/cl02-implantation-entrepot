# Application web (Streamlit) : implantation d'un entrepôt irrégulier par classes.
# Parcours en 3 étapes : 1) l'entrepôt (contour réel, zones rectangulaires et quais), 2) les rayonnages,
# 3) le calcul et les résultats.
# Méthode : Clustering SAH/AAS puis Packing (recuit simulé, et MILP Gurobi quand le modèle est assez petit),
# avec nos ajouts : allées de circulation, trajets réels et prise en compte de la demande.
# Lancement en local : bouton ▶ de VS Code (python app.py) ou, dans le terminal, streamlit run app.py
import pandas as pd
import plotly.graph_objects as go
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
import streamlit as st
import gurobipy as gp
from donnees import charger_cas
from sah_aas import generer_blocs
from milp import resoudre_milp
from heuristique import recuit_simule
from circulation import largeur_allee, zones_reduites, blocs_agrandis, vrais_blocs, acces_reels
from exploitation import indicateurs

# Lancement avec le bouton ▶ de VS Code (python app.py) : on démarre le serveur Streamlit, qui relance ce fichier
if __name__ == "__main__" and not st.runtime.exists():
    import sys
    from streamlit.web import cli
    sys.argv = ["streamlit", "run", __file__]
    sys.exit(cli.main())

LIMITE_LICENCE = 2000        # nombre maximal de variables accepté par la licence gratuite de Gurobi
NB_LANCEMENTS_RECUIT = 3
COULEURS = ["#2563EB", "#F59E0B", "#10B981", "#EF4444", "#8B5CF6", "#0EA5E9", "#EC4899", "#64748B"]
ETAPES = ["Entrepôt", "Rayonnages", "Résultats"]

# Exemple de l'article (Zhang et al., 2024) : contour réel de sa figure 3(a), coin bas-gauche en (0, 0),
# et zones (L, W, X, Y) placées comme sur sa figure 3(b). Le texte de l'article donne Y = 0 pour la zone 2
# et Y = 42 pour la zone 3 : les zones 2 et 3 sortiraient alors du bâtiment (144 m² et 360 m²).
CONTOUR_ARTICLE = [(0, 0), (199, -12), (199, 36), (177, 36), (177, 73), (105, 73), (105, 36), (0, 36)]
ZONES_ARTICLE = [(102, 36, 0, 0), (96, 42, 103, -6), (72, 36, 105, 36)]

# Colonnes des tableaux à remplir : clé -> (libellé, aide, nombre entier ?, valeur minimale)
COL_CONTOUR = {
    "X": ("X (m)", "Abscisse d'un coin du bâtiment. Saisissez les coins dans l'ordre, en faisant le tour.", False, None),
    "Y": ("Y (m)", "Ordonnée de ce coin.", False, None),
}
COL_ZONES = {
    "L": ("L (m)", "Longueur de la zone, selon x (horizontal).", False, 0.0),
    "W": ("W (m)", "Largeur de la zone, selon y (vertical).", False, 0.0),
    "X": ("X (m)", "Abscisse du coin en bas à gauche de la zone.", False, None),
    "Y": ("Y (m)", "Ordonnée du coin en bas à gauche de la zone.", False, None),
}
COL_QUAIS = {
    "X": ("X (m)", "Abscisse du quai (point d'entrée et de sortie des marchandises).", False, None),
    "Y": ("Y (m)", "Ordonnée du quai.", False, None),
}
COL_TYPES = {
    "l": ("l (m)", "Longueur d'un rayonnage, dans le sens de la rangée. Exemple : 3.", False, 0.0),
    "w": ("w (m)", "Profondeur d'un rayonnage. Deux rangées sont adossées selon w. Exemple : 10,6.", False, 0.0),
    "f": ("f", "Nombre de rayonnages de ce type. Ils forment un seul bloc. Exemple : 24.", True, 1),
    "demande": ("Demande", "Prélèvements par jour dans ce type. Sert à pondérer les distances au quai.",
                False, 0.0),
    "p1": ("p1 (m)", "Allée latérale au bout des rangées, dans le bloc. Exemple : 6.", False, 0.0),
    "p2": ("p2 (m)", "Allée entre rangées (une par paire de rangées dos à dos). Exemple : 5,8.", False, 0.0),
    "p3": ("p3 (m)", "Petit jeu entre deux rayonnages voisins (pas une allée). Exemple : 0,1.", False, 0.0),
    "n1": ("n1", "Nombre d'allées latérales p1 : 0, 1 (un bout) ou 2 (les deux bouts).", True, 0),
    "L0": ("L0 (m)", "Longueur maximale du bloc. Vide = longueur de la plus grande zone.", False, 0.0),
    "W0": ("W0 (m)", "Largeur maximale du bloc. Vide = largeur de la plus grande zone.", False, 0.0),
}
FACULTATIVES = {"L0", "W0"}
STRICTEMENT_POSITIVES = {"L", "W", "l", "w", "f"}


# ------------------------------------------------------------------
# Données : tableaux vides, exemple de l'article, lecture et contrôle des saisies
# ------------------------------------------------------------------
def tableau_vide(colonnes, avec_nom=False):
    """Tableau vide avec les bonnes colonnes (une colonne texte 'nom' en premier si demandé)."""
    donnees = {"nom": pd.Series(dtype="str")} if avec_nom else {}
    donnees.update({c: pd.Series(dtype="float") for c in colonnes})
    return pd.DataFrame(donnees)


def initialiser():
    """Valeurs de départ de la session : étape 1, tableaux vides, options par défaut."""
    s = st.session_state
    if "etape" in s:
        return
    s.etape, s.version, s.resultats = 0, 0, None
    s.contour_df, s.zones_df, s.quais_df = tableau_vide(COL_CONTOUR), tableau_vide(COL_ZONES), tableau_vide(COL_QUAIS)
    s.types_df = tableau_vide(COL_TYPES, avec_nom=True)


def charger_exemple():
    """Remplit les tableaux avec le cas réel de l'article (entrepôt de Xiangtai, 1 quai en (100, 0)) :
    contour et zones de sa figure 3, rayonnages de son tableau 2, quai et demandes de notre fichier cas_reel.xlsx."""
    _, types, exploitation = charger_cas("cas_reel.xlsx")
    s = st.session_state
    s.contour_df = pd.DataFrame(CONTOUR_ARTICLE, columns=list(COL_CONTOUR))
    s.zones_df = pd.DataFrame(ZONES_ARTICLE, columns=list(COL_ZONES))
    s.quais_df = pd.DataFrame([{c: q[c] for c in COL_QUAIS} for q in exploitation["quais"]])
    s.types_df = pd.DataFrame([{"nom": t["nom"], **{c: (exploitation["demandes"][t["nom"]] if c == "demande"
                                                          else t[c]) for c in COL_TYPES}} for t in types])
    s.version += 1
    s.resultats = None


def aller_a(etape):
    """Enregistre les tableaux de l'étape affichée, puis change d'étape."""
    s = st.session_state
    for nom in ("contour", "zones", "quais", "types"):
        if f"{nom}_saisi" in s:
            s[f"{nom}_df"] = s.pop(f"{nom}_saisi")
    s.version += 1
    s.etape = etape


def lire(df, colonnes, tableau, prefixe, avec_nom=False):
    """Convertit un tableau saisi en liste de dictionnaires. Retourne (lignes, erreurs)."""
    lignes, erreurs = [], []
    for num, (_, ligne) in enumerate(df.iterrows(), start=1):
        if ligne.isna().all():
            continue
        d = {"nom": f"{prefixe} {num}"}
        if avec_nom:
            nom = "" if pd.isna(ligne["nom"]) else str(ligne["nom"]).strip()
            if not nom:
                erreurs.append(f"{tableau}, ligne {num} : nom manquant.")
            d["nom"] = nom
        for c, (label, _, entier, _) in colonnes.items():
            v = ligne[c]
            if pd.isna(v):
                if c not in FACULTATIVES:
                    erreurs.append(f"{tableau}, ligne {num} : « {label} » manquant.")
                d[c] = None
                continue
            if c in STRICTEMENT_POSITIVES and v <= 0:
                erreurs.append(f"{tableau}, ligne {num} : « {label} » doit être strictement positif.")
            d[c] = int(v) if entier else float(v)
        lignes.append(d)
    noms = [d["nom"] for d in lignes if d["nom"]]
    for nom in sorted({n for n in noms if noms.count(n) > 1}):
        erreurs.append(f"{tableau} : le nom « {nom} » est utilisé deux fois.")
    return lignes, erreurs


def lire_contour(df):
    """Coins du contour réel (facultatif). Retourne (liste de coins ou None, erreurs)."""
    coins, erreurs = lire(df, COL_CONTOUR, "Contour réel", "Coin")
    if not coins:
        return None, erreurs
    if len(coins) < 3:
        erreurs.append("Contour réel : il faut au moins 3 coins.")
    elif not erreurs and not Polygon([(c["X"], c["Y"]) for c in coins]).is_valid:
        erreurs.append("Contour réel : le tracé se croise. Saisissez les coins dans l'ordre, en faisant le tour.")
    return (None if erreurs else coins), erreurs


def lire_entrepot():
    """Contour réel, zones et quais saisis, avec la liste des erreurs."""
    contour, e0 = lire_contour(st.session_state.contour_df)
    zones, e1 = lire(st.session_state.zones_df, COL_ZONES, "Zones", "Zone")
    quais, e2 = lire(st.session_state.quais_df, COL_QUAIS, "Quais", "Quai")
    erreurs = e0 + e1 + e2
    if not zones:
        erreurs.append("Ajoutez au moins une zone.")
    if not quais:
        erreurs.append("Ajoutez au moins un quai.")
    return contour, zones, quais, erreurs


def controle_layout(contour, zones):
    """Compare le découpage en zones au contour réel : surface du bâtiment, part couverte par les zones,
    et surface de chaque zone qui dépasse du bâtiment."""
    batiment = Polygon([(c["X"], c["Y"]) for c in contour])
    rectangles = {z["nom"]: box(z["X"], z["Y"], z["X"] + z["L"], z["Y"] + z["W"]) for z in zones}
    couverte = unary_union(list(rectangles.values())).intersection(batiment).area
    depassements = {nom: r.difference(batiment).area for nom, r in rectangles.items()}
    return {"surface": batiment.area, "part": 100 * couverte / batiment.area,
            "depassements": {nom: a for nom, a in depassements.items() if a > 0.5}}


def afficher_layout(contour, zones):
    """Ligne de résumé du découpage par rapport au contour réel, et avertissement si une zone dépasse."""
    if not contour or not zones:
        return
    c = controle_layout(contour, zones)
    st.caption(f"Bâtiment : {c['surface']:,.0f} m² · surface couverte par les zones : {c['part']:.1f} %"
               .replace(",", " "))
    if c["depassements"]:
        detail = ", ".join(f"{nom} ({a:,.0f} m²)".replace(",", " ") for nom, a in c["depassements"].items())
        st.warning(f"Zones qui dépassent du contour réel : {detail}. Une zone doit rester dans le bâtiment.")


def lire_types(zones):
    """Types saisis (L0 x W0 vides remplacés par la plus grande zone), avec la liste des erreurs."""
    types, erreurs = lire(st.session_state.types_df, COL_TYPES, "Rayonnages", "Type", avec_nom=True)
    if not types:
        erreurs.append("Ajoutez au moins un type de rayonnage.")
    if zones:
        plus_grande = max(zones, key=lambda z: z["L"] * z["W"])
        for t in types:
            t["L0"] = t["L0"] or plus_grande["L"]
            t["W0"] = t["W0"] or plus_grande["W"]
    return types, erreurs


# ------------------------------------------------------------------
# Plan interactif (Plotly)
# ------------------------------------------------------------------
def rectangle(x, y, dx, dy):
    """Contour fermé d'un rectangle, pour un tracé rempli."""
    return [x, x + dx, x + dx, x, x], [y, y, y + dy, y + dy, y]


def figure_plan(zones, quais, places=(), couleurs=None, chemins=None, demandes=None, hauteur=430, contour=None):
    """Plan : contour réel du bâtiment, zones en pointillés, blocs colorés (survol = détails), quais, trajets."""
    fig = go.Figure()
    if contour:
        xs, ys = [c["X"] for c in contour] + [contour[0]["X"]], [c["Y"] for c in contour] + [contour[0]["Y"]]
        surface = Polygon(list(zip(xs, ys))).area
        fig.add_trace(go.Scatter(x=xs, y=ys, fill="toself", mode="lines", fillcolor="rgba(226,232,240,0.6)",
                                 line=dict(color="#334155", width=2.5), hoverinfo="text",
                                 text=f"Contour réel du bâtiment : {surface:,.0f} m²".replace(",", " "),
                                 showlegend=False))
    for z in zones:
        xs, ys = rectangle(z["X"], z["Y"], z["L"], z["W"])
        fig.add_trace(go.Scatter(x=xs, y=ys, fill="toself", mode="lines", fillcolor="rgba(148,163,184,0.12)",
                                 line=dict(color="#94A3B8", dash="dash", width=1.5), hoverinfo="text",
                                 text=f"{z['nom']} : {z['L']:g} × {z['W']:g} m", showlegend=False))
        fig.add_annotation(x=z["X"], y=z["Y"] + z["W"], text=z["nom"], showarrow=False, xanchor="left",
                           yanchor="bottom", font=dict(size=11, color="#64748B"))
    for p in places:
        xs, ys = rectangle(p["x"], p["y"], p["dx"], p["dy"])
        info = p.get("info", "")
        fig.add_trace(go.Scatter(x=xs, y=ys, fill="toself", mode="lines", fillcolor=couleurs[p["type"]],
                                 opacity=0.85, line=dict(color="white", width=1.5), hoveron="fills",
                                 hoverinfo="text", text=f"<b>{p['type']}</b><br>{p['dx']:g} × {p['dy']:g} m{info}",
                                 name=p["type"]))
        fig.add_annotation(x=p["x"] + p["dx"] / 2, y=p["y"] + p["dy"] / 2, text=f"<b>{p['type']}</b>",
                           showarrow=False, font=dict(size=11, color="white"))
    if chemins:
        demande_max = max(demandes.values()) or 1
        for nom, chemin in chemins.items():
            xs, ys = zip(*chemin)
            fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", hoverinfo="skip", showlegend=False,
                                     line=dict(color="rgba(15,23,42,0.55)", width=1 + 7 * demandes[nom] / demande_max)))
    if quais:
        fig.add_trace(go.Scatter(x=[q["X"] for q in quais], y=[q["Y"] for q in quais], mode="markers+text",
                                 marker=dict(symbol="triangle-up", size=16, color="#DC2626",
                                             line=dict(color="white", width=1.5)),
                                 text=[q["nom"] for q in quais], textposition="bottom center",
                                 textfont=dict(color="#DC2626", size=11), hoverinfo="text", showlegend=False))
    fig.update_layout(height=hauteur, margin=dict(l=10, r=10, t=10, b=10), plot_bgcolor="white",
                      paper_bgcolor="white", showlegend=False, hoverlabel=dict(bgcolor="white"))
    fig.update_xaxes(showgrid=True, gridcolor="#F1F5F9", zeroline=False, title="x (m)")
    fig.update_yaxes(showgrid=True, gridcolor="#F1F5F9", zeroline=False, title="y (m)", scaleanchor="x",
                     scaleratio=1)
    return fig


# ------------------------------------------------------------------
# Calcul
# ------------------------------------------------------------------
def taille_milp(types, zones, blocs):
    """Nombre de variables du MILP (même construction que milp.py), pour savoir s'il passe la licence gratuite."""
    cfg = [t["nom"] for t in types for _ in blocs[t["nom"]]]
    paires = sum(1 for u in range(len(cfg)) for v in range(u + 1, len(cfg)) if cfg[u] != cfg[v])
    return len(cfg) * (len(zones) + 4) + 4 * paires


def meilleur_recuit(types, zones_packing, blocs_packing, **options):
    """Lance le recuit plusieurs fois (graines différentes) et garde la meilleure note."""
    meilleur = None
    for graine in range(NB_LANCEMENTS_RECUIT):
        r = recuit_simule(types, zones_packing, blocs_packing, graine=graine, **options)
        if meilleur is None or r["valeur"] < meilleur["valeur"]:
            meilleur = r
    return meilleur


def analyser(places, A, zones, types, exploitation):
    """Indicateurs d'un plan (vrais blocs), avec les trajets réels quand il y a des allées."""
    ind = indicateurs(places, zones, types, exploitation)
    acces = acces_reels(zones, places, exploitation["quais"], A) if A > 0 else None
    for p, ligne in zip(places, ind["detail"]):
        a = acces[p["type"]] if acces else None
        p["distance"] = a["distance"] if a else ligne["distance"]      # trajet réel s'il existe, sinon idéal
        p["info"] = f"<br>Zone : {p['zone']}<br>Distance au quai : {p['distance']:.1f} m"
    reelle = None
    if acces is not None:
        reelle = sum(exploitation["demandes"][n] * a["distance"] for n, a in acces.items() if a is not None)
    noms = {p["type"] for p in places}
    return {"places": places, "ind": ind, "acces": acces, "reelle": reelle,
            "non_places": [t["nom"] for t in types if t["nom"] not in noms]}


def calculer(zones, quais, types, circulation, chariot, poids, avec_milp):
    """Clustering, puis MILP (si possible), recuit vide seul et, si poids > 0, recuit avec la demande."""
    exploitation = {"quais": quais, "demandes": {t["nom"]: t["demande"] for t in types}}
    types_calcul = [{k: v for k, v in t.items() if k != "demande"} for t in types]
    A = 0 if circulation == "Aucune" else largeur_allee(chariot, circulation == "Double sens")
    zones_packing = zones_reduites(zones, A)
    res = {"A": A, "circulation": circulation, "plans": {}, "messages": []}
    with st.status("Calcul en cours…", expanded=True) as statut:
        st.write("Regroupement des rayonnages en blocs (SAH / AAS)…")
        blocs = generer_blocs(types_calcul)
        res["nb_blocs"] = sum(len(b) for b in blocs.values())
        sans_bloc = [nom for nom, liste in blocs.items() if not liste]
        if sans_bloc:
            res["messages"].append(f"Aucun bloc possible pour {', '.join(sans_bloc)} : L0 × W0 trop petit.")
        blocs_packing = blocs_agrandis(blocs, A)
        if avec_milp and not sans_bloc:
            nb_var = taille_milp(types_calcul, zones_packing, blocs_packing)
            if nb_var > LIMITE_LICENCE:
                res["messages"].append(f"Méthode exacte non lancée : {nb_var:,} variables pour {LIMITE_LICENCE:,} "
                                       "autorisées par la licence gratuite de Gurobi.".replace(",", " "))
            else:
                st.write("Méthode exacte (MILP, Gurobi)…")
                try:
                    r = resoudre_milp(types_calcul, zones_packing, blocs_packing, temps_max=60,
                                      afficher_journal=False)
                    if r["plan"]:
                        res["plans"]["Méthode exacte"] = analyser(vrais_blocs(r["plan"], A), A, zones,
                                                                  types_calcul, exploitation)
                    else:
                        res["messages"].append("Méthode exacte : aucun plan où tous les types tiennent ensemble.")
                except gp.GurobiError as erreur:
                    res["messages"].append(f"Méthode exacte impossible : {erreur}")
        st.write("Placement des blocs : surface (recuit simulé)…")
        phase1 = meilleur_recuit(types_calcul, zones_packing, blocs_packing)
        res["plans"]["Priorité surface"] = analyser(vrais_blocs(phase1["places"], A), A, zones, types_calcul,
                                                    exploitation)
        if poids > 0:
            st.write("Placement des blocs : rapprochement des types demandés…")
            phase2 = meilleur_recuit(types_calcul, zones_packing, blocs_packing, exploitation=exploitation,
                                     poids=poids, depart=phase1)
            res["plans"]["Avec la demande"] = analyser(vrais_blocs(phase2["places"], A), A, zones, types_calcul,
                                                       exploitation)
        statut.update(label="Calcul terminé", state="complete", expanded=False)
    res["couleurs"] = {t["nom"]: COULEURS[k % len(COULEURS)] for k, t in enumerate(types)}
    res["zones"], res["quais"], res["demandes"] = zones, quais, exploitation["demandes"]
    return res


# ------------------------------------------------------------------
# Mise en page
# ------------------------------------------------------------------
st.set_page_config(page_title="Implantation d'entrepôt", page_icon="▦", layout="wide")
st.markdown("""
<style>
  #MainMenu, footer, header [data-testid="stToolbar"] {visibility: hidden;}
  .block-container {max-width: 1180px; padding-top: 2rem;}
  .titre {font-size: 2.1rem !important; font-weight: 750; color: #0F172A; line-height: 1.2;}
  .sous-titre {color: #64748B; font-size: 1.02rem; margin: .3rem 0 1rem 0;}
  .etapes {display: flex; gap: .6rem; margin: .4rem 0 1.4rem 0;}
  .etape {flex: 1; padding: .7rem 1rem; border-radius: 12px; background: #EEF2F7; color: #64748B;
          font-weight: 600; font-size: .95rem;}
  .etape b {display: inline-block; width: 1.6rem; height: 1.6rem; line-height: 1.6rem; text-align: center;
            border-radius: 50%; background: #CBD5E1; color: white; margin-right: .5rem;}
  .etape.active {background: #2563EB; color: white;}
  .etape.active b {background: white; color: #2563EB;}
  .etape.faite {background: #DBEAFE; color: #1E40AF;}
  .etape.faite b {background: #2563EB;}
  [data-testid="stMetric"] {background: white; border: 1px solid #E5E7EB; border-radius: 14px; padding: 1rem 1.2rem;
                             min-height: 135px;}
  [data-testid="stMetricLabel"] p {color: #64748B; font-weight: 600;}
  .aide {color: #64748B; font-size: .9rem;}
</style>""", unsafe_allow_html=True)

initialiser()
s = st.session_state

entete, exemple = st.columns([4, 1])
with entete:
    st.markdown('<div class="titre">Implantation d\'entrepôt</div>'
                '<div class="sous-titre">Placez vos rayonnages par type dans un entrepôt de forme irrégulière, '
                'en limitant la surface perdue et les distances parcourues.</div>', unsafe_allow_html=True)
with exemple:
    st.write("")
    st.button("Charger l'exemple de l'article", on_click=charger_exemple, width="stretch",
              help="Remplit les tableaux avec l'entrepôt de Xiangtai étudié par Zhang et al. (2024).")

st.markdown('<div class="etapes">' + "".join(
    f'<div class="etape {"active" if k == s.etape else "faite" if k < s.etape else ""}"><b>{k + 1}</b>{nom}</div>'
    for k, nom in enumerate(ETAPES)) + "</div>", unsafe_allow_html=True)

# ---------------- Étape 1 : l'entrepôt ----------------
if s.etape == 0:
    gauche, droite = st.columns([1, 1.15], gap="large")
    with gauche:
        st.subheader("Contour réel du bâtiment")
        st.markdown('<p class="aide">Facultatif : les coins du bâtiment, dans l\'ordre, en faisant le tour. '
                    'Il sert à vérifier que les zones restent dans le bâtiment.</p>', unsafe_allow_html=True)
        s.contour_saisi = st.data_editor(
            s.contour_df, key=f"contour_{s.version}", num_rows="dynamic", width="stretch", hide_index=True,
            column_config={c: st.column_config.NumberColumn(l, help=a, format="%g")
                           for c, (l, a, _, _) in COL_CONTOUR.items()})
        st.subheader("Zones rectangulaires")
        st.markdown('<p class="aide">Découpez la surface en rectangles : une ligne par zone. '
                    'Repère : x vers la droite, y vers le haut, en mètres. Cliquez sur la ligne vide pour en ajouter une.</p>', unsafe_allow_html=True)
        s.zones_saisi = st.data_editor(
            s.zones_df, key=f"zones_{s.version}", num_rows="dynamic", width="stretch", hide_index=True,
            column_config={c: st.column_config.NumberColumn(l, help=a, min_value=m, format="%g")
                           for c, (l, a, _, m) in COL_ZONES.items()})
        st.subheader("Quais")
        st.markdown('<p class="aide">Points d\'entrée et de sortie des marchandises : une ligne par quai.</p>',
                    unsafe_allow_html=True)
        s.quais_saisi = st.data_editor(
            s.quais_df, key=f"quais_{s.version}", num_rows="dynamic", width="stretch", hide_index=True,
            column_config={c: st.column_config.NumberColumn(l, help=a, format="%g")
                           for c, (l, a, _, _) in COL_QUAIS.items()})
    with droite:
        st.subheader("Aperçu")
        zones_ok, _ = lire(s.zones_saisi, COL_ZONES, "Zones", "Zone")
        quais_ok, _ = lire(s.quais_saisi, COL_QUAIS, "Quais", "Quai")
        zones_ok = [z for z in zones_ok if None not in z.values()]
        quais_ok = [q for q in quais_ok if None not in q.values()]
        contour_ok, _ = lire_contour(s.contour_saisi)
        if zones_ok or quais_ok or contour_ok:
            st.plotly_chart(figure_plan(zones_ok, quais_ok, contour=contour_ok), width="stretch",
                            config={"displayModeBar": False})
            surface = sum(z["L"] * z["W"] for z in zones_ok)
            surface_txt = f"{surface:,.0f}".replace(",", " ")
            st.caption(f"{len(zones_ok)} zone(s), {surface_txt} m² au total, {len(quais_ok)} quai(s).")
            afficher_layout(contour_ok, zones_ok)
        else:
            st.info("Saisissez le contour ou une zone : le plan s'affichera ici.")
    st.divider()
    _, suivant = st.columns([5, 1])
    if suivant.button("Suivant →", type="primary", width="stretch"):
        s.contour_df, s.zones_df, s.quais_df = s.contour_saisi, s.zones_saisi, s.quais_saisi
        contour, zones, _, erreurs = lire_entrepot()
        if contour and zones:
            for nom, a in controle_layout(contour, zones)["depassements"].items():
                erreurs.append(f"{nom} : {a:,.0f} m² hors du bâtiment. Ajustez sa position ou ses dimensions "
                               "pour qu'elle reste dans le contour réel.".replace(",", " "))
        if erreurs:
            st.error("À corriger avant de continuer :\n\n" + "\n".join(f"- {e}" for e in erreurs))
        else:
            aller_a(1)
            st.rerun()

# ---------------- Étape 2 : les rayonnages ----------------
elif s.etape == 1:
    st.subheader("Types de rayonnages")
    st.markdown('<p class="aide">Une ligne par type : tous les rayonnages d\'un type seront regroupés en un seul '
                'bloc. Survolez un titre de colonne pour son explication. '
                'L0 et W0 sont facultatifs (vides = dimensions de la plus grande zone).</p>', unsafe_allow_html=True)
    config = {"nom": st.column_config.TextColumn("Nom", help="Nom du type, par exemple « Transstockeur ».",
                                                 required=True)}
    config.update({c: st.column_config.NumberColumn(l, help=a, min_value=m, step=1 if e else 0.01,
                                                    format="%g")
                   for c, (l, a, e, m) in COL_TYPES.items()})
    s.types_saisi = st.data_editor(s.types_df, key=f"types_{s.version}", num_rows="dynamic",
                                   width="stretch", hide_index=True, column_config=config)
    with st.expander("Comment sont formés les blocs ?"):
        st.markdown("Les rayonnages d'un type sont posés en **rangées** de i rayonnages côte à côte. "
                    "Les rangées vont par paires dos à dos, séparées par une allée **p2** ; une allée **p1** "
                    "borde les rangées (n1 fois). Longueur du bloc = i × (l + p3) + n1 × p1. "
                    "Le programme essaie toutes les valeurs de i et toutes les orientations, puis garde "
                    "les blocs qui ne dépassent pas L0 × W0.")
    st.divider()
    retour, _, suivant = st.columns([1, 4, 1])
    if retour.button("← Retour", width="stretch"):
        aller_a(0)
        st.rerun()
    if suivant.button("Suivant →", type="primary", width="stretch"):
        s.types_df = s.types_saisi
        _, zones, _, _ = lire_entrepot()
        _, erreurs = lire_types(zones)
        if erreurs:
            st.error("À corriger avant de continuer :\n\n" + "\n".join(f"- {e}" for e in erreurs))
        else:
            aller_a(2)
            st.rerun()

# ---------------- Étape 3 : calcul et résultats ----------------
else:
    contour, zones, quais, _ = lire_entrepot()
    types, _ = lire_types(zones)
    st.subheader("Réglages")
    c1, c2, c3 = st.columns([1.2, 1, 1.4], gap="large")
    circulation = c1.segmented_control(
        "Allées de circulation", ["Aucune", "Sens unique", "Double sens"], default="Sens unique",
        help="Allées entre les blocs et le long des murs pour accéder à chaque bloc. Aucune = comme l'article. "
             "Largeur (cours CL02) : sens unique = chariot + 1 m ; double sens = 2 chariots + 1,4 m.") or "Aucune"
    chariot = c2.number_input("Largeur du chariot (m)", min_value=0.5, value=1.2, step=0.1,
                              disabled=circulation == "Aucune",
                              help="Largeur du chariot de manutention qui circule dans les allées.")
    poids = c3.slider("Priorité donnée aux distances", 0.0, 1.0, 0.5, 0.05,
                      help="0 = surface seule (objectif de l'article). Plus la valeur monte, plus les types les "
                           "plus demandés sont rapprochés des quais, au prix d'un peu de surface.")
    avec_milp = st.toggle("Essayer aussi la méthode exacte (MILP, Gurobi) si le modèle est assez petit", value=True)

    retour, _, lancer = st.columns([1, 3.5, 1.5])
    if retour.button("← Retour", width="stretch"):
        aller_a(1)
        st.rerun()
    if lancer.button("Lancer le calcul", type="primary", width="stretch"):
        try:
            s.resultats = calculer(zones, quais, types, circulation, chariot, poids, avec_milp)
            s.resultats["contour"] = contour
        except ValueError as erreur:
            s.resultats = None
            st.error(str(erreur))

    res = s.resultats
    if res:
        st.divider()
        for m in res["messages"]:
            st.info(m)
        allees = "sans allées" if res["A"] == 0 else f"allées de {res['A']:g} m ({res['circulation'].lower()})"
        st.caption(f"{res['nb_blocs']} blocs possibles après regroupement · {allees}")
        choix = st.segmented_control("Plan affiché", list(res["plans"]), default=list(res["plans"])[-1]) \
            or list(res["plans"])[-1]
        plan = res["plans"][choix]
        ref = res["plans"]["Priorité surface"]
        if plan["non_places"]:
            st.warning(f"Plan incomplet : {', '.join(plan['non_places'])} n'a pas pu être placé. "
                       "Essayez des allées moins larges, un L0 × W0 plus grand ou d'autres zones.")

        ind, ind_ref = plan["ind"], ref["ind"]
        distance = plan["reelle"] if plan["reelle"] is not None else ind["distance_ponderee"]
        distance_ref = ref["reelle"] if ref["reelle"] is not None else ind_ref["distance_ponderee"]
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Surface utilisée", f"{ind['couverture']:.1f} %",
                  None if plan is ref else f"{ind['couverture'] - ind_ref['couverture']:+.1f} pts",
                  help="Surface des blocs / surface des zones (ce que l'article optimise).")
        k2.metric("Remplissage des blocs", f"{ind['compacite']:.1f} %",
                  help="Surface des rayonnages / surface des blocs.")
        k3.metric("Distance pondérée", f"{distance:,.0f}".replace(",", " "),
                  None if plan is ref else f"{100 * (distance / distance_ref - 1):+.1f} %", delta_color="inverse",
                  help="Somme de demande × distance au quai le plus proche (trajets réels dans les allées "
                       "quand il y en a).")
        k4.metric("Types placés", f"{len(types) - len(plan['non_places'])} / {len(types)}")

        voir_trajets = st.toggle("Afficher les trajets depuis les quais", value=True,
                                 disabled=plan["acces"] is None,
                                 help="Trajets réels dans les allées (disponibles quand il y a des allées).")
        chemins = None
        if voir_trajets and plan["acces"] is not None:
            chemins = {n: a["chemin"] for n, a in plan["acces"].items() if a is not None}
        st.plotly_chart(figure_plan(res["zones"], res["quais"], plan["places"], res["couleurs"], chemins,
                                    res["demandes"], hauteur=520, contour=res["contour"]),
                        width="stretch", config={"displayModeBar": False})
        st.caption("Survolez un bloc pour voir ses dimensions, sa zone et sa distance au quai. "
                   "Épaisseur des trajets proportionnelle à la demande.")
        afficher_layout(res["contour"], res["zones"])

        detail = pd.DataFrame([{"Type": p["type"], "Zone": p["zone"], "Bloc (m)": f"{p['dx']:g} × {p['dy']:g}",
                                "Position (m)": f"({p['x']:g} ; {p['y']:g})", "Remplissage (%)": round(l["compacite"], 1),
                                "Demande": l["demande"], "Distance au quai (m)": round(p["distance"], 1)}
                               for p, l in zip(plan["places"], ind["detail"])])
        with st.expander("Détail par type"):
            st.dataframe(detail, hide_index=True, width="stretch")
            st.download_button("Télécharger ce tableau (CSV)", detail.to_csv(index=False, sep=";").encode("utf-8-sig"),
                               file_name="implantation.csv", mime="text/csv")