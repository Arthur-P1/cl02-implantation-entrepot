# Sous-projet Clustering : algorithmes SAH et AAS (Zhang et al. 2024, §2.2.2).
# Ce fichier fournit au MILP, pour chaque type de rayonnage, la liste de ses blocs possibles.
import math

EPS = 1e-9  # petite marge pour éviter les erreurs d'arrondi des nombres à virgule


def sah(l, w, f, L0, W0, p1, p2, p3, n1):
    """SAH (Shelves Arranged Horizontally).
    Retourne la liste des blocs (bx, by) possibles pour un type de rayonnage, un bloc par
    nombre i de rayonnages par rangée. Deux ajouts par rapport au pseudo-code de l'article :
    - la largeur by compte toujours la rangée isolée (formule corrigée du cas 1) ;
    - les blocs plus grands que L0 x W0 sont retirés (étape non écrite dans l'article).
    """
    # Nombre maximal de rayonnages par rangée (on ne peut pas dépasser f)
    I_max = min(math.floor((L0 - n1 * p1) / (l + p3) + EPS), f)

    blocs = []
    for i in range(1, I_max + 1):
        bx = i * (l + p3) + n1 * p1                                    # longueur du bloc
        rangees = math.ceil(f / i)                                     # nombre de rangées
        by = ((w + p2) + (2 * w + p2) * math.floor((rangees - 1) / 2)  # largeur du bloc :
              + ((rangees - 1) % 2) * w)                               # paires de rangées + rangée isolée
        if bx <= L0 + EPS and by <= W0 + EPS:                          # on garde les blocs qui tiennent
            blocs.append((round(bx, 2), round(by, 2)))
    return blocs


def aas(l, w, f, L0, W0, p1, p2, p3, n1):
    """AAS (Arbitrary Arrangement of Shelves).
    Appelle SAH quatre fois (toutes les orientations), fusionne les listes et retire les doublons.
    Un bloc déjà présent, tel quel ou tourné de 90°, n'est pas repris : le MILP gère la rotation.
    Retourne la liste finale B_i_all des blocs du type.
    """
    B1 = sah(l, w, f, L0, W0, p1, p2, p3, n1)   # rangées horizontales
    B2 = sah(w, l, f, L0, W0, p1, p2, p3, n1)   # horizontales, rayonnage tourné de 90°
    B3 = sah(l, w, f, W0, L0, p1, p2, p3, n1)   # rangées verticales (L0 et W0 échangés)
    B4 = sah(w, l, f, W0, L0, p1, p2, p3, n1)   # verticales, rayonnage tourné de 90°

    B_i_all = []
    for (bx, by) in B1 + B2 + B3 + B4:
        if (bx, by) not in B_i_all and (by, bx) not in B_i_all:
            B_i_all.append((bx, by))
    return B_i_all


def generer_blocs(types):
    """Fonction à appeler depuis le MILP.
    Pour une liste de types (TYPES ou TYPES_JOUET de donnees.py), retourne un dictionnaire :
    nom du type -> liste B_i_all de ses blocs (bx, by), c'est-à-dire les (l_ij, w_ij) du modèle.
    """
    blocs = {}
    for t in types:
        blocs[t["nom"]] = aas(t["l"], t["w"], t["f"], t["L0"], t["W0"], t["p1"], t["p2"], t["p3"], t["n1"])
    return blocs