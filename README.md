# cl02-implantation-entrepot
Projet CL02 – Implantation d'un entrepôt irrégulier par classes (Zhang et al., 2024)

1) Application en ligne (rien à installer) :
   https://cl02-implantation-entrepot-nep88kqfxepoqyfzxkbn7s.streamlit.app/
   Si la page affiche « Yes, get this app back up! », cliquer sur ce bouton :
   l'application redémarre en environ une minute (mise en veille après 12 h sans visite).
   Pour tester rapidement : bouton « Charger l'exemple de l'article », puis Suivant,
   Suivant, Lancer le calcul.

2) Code source :
   - dans ce dossier, et sur GitHub : https://github.com/Arthur-P1/cl02-implantation-entrepot
   - main.py : reproduction de la méthode de l'article (partie 2 du rapport)
   - main_circulation.py : nos ajouts (allées, trajets réels, demande)
   - app.py : l'application web

3) Lancer le code en local (facultatif, Python 3.12 conseillé) :
   pip install -r requirements.txt
   streamlit run app.py        (application)
   python main.py              (reproduction de l'article)
