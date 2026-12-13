# Comtrack

Carte des flux de pétroliers aux goulets stratégiques du pétrole (Ormuz, Bab el-Mandeb, Suez, Malacca, Bosphore, Panama, Cap de Bonne-Espérance) et des fondamentaux du marché, mise à jour chaque semaine automatiquement. Premier module d'un outil à plusieurs matières premières.

Site : https://julesvntr.github.io/comtrack/

## Principe
Une tâche GitHub Actions tourne chaque lundi, lance quatre collecteurs indépendants (l'échec de l'un n'empêche pas les autres) et committe les résultats dans `docs/data/`.
- **Passages aux goulets (source principale)** : comptages quotidiens de pétroliers d'IMF PortWatch, depuis 2019, dans `docs/data/portwatch.csv`. Ils couvrent les sept goulets, Moyen-Orient compris.
- **Échantillon AIS** : écoute de 15 minutes du flux AIS terrestre gratuit d'Open Waters (agrégation AISHub, stations volontaires, flux nordiques), pétroliers de type AIS 80 à 89 comptés par goulet. Sert de contrôle indépendant là où la couverture le permet.
- Fondamentaux pétrole de l'EIA (Brent, WTI, stocks de brut US, SPR, production, importations, exportations), collectés à chaque exécution dans `docs/data/eia.json` (séries définies dans `docs/data/eia_series.json`).
- **Incidents aux goulets** : événements extraits de la presse mondiale par le GDELT Project (fichiers Events 2.0, publiés toutes les 15 minutes). Sont retenus les événements localisés précisément dans le rayon d'un goulet et dont l'article traite de navigation ou de pétrole, classés en attaque, saisie, coercition, perturbation, militaire, sanctions ou actualité. Chaque semaine : `docs/data/gdelt.json` (articles et points pour la carte) et `docs/data/gdelt_history.csv` (compteurs hebdomadaires, amorcés sur 8 semaines). Un niveau d'alerte compare la semaine aux 12 précédentes. Réglages dans `docs/data/gdelt_config.json`.
- **Analyse Ormuz face au Brent** ([page](https://julesvntr.github.io/comtrack/analyse.html)) : `analysis/hormuz_brent.py` recalcule chaque semaine, après la collecte, les passages hebdomadaires contre le Brent depuis 2019 (corrélations en variations avec décalages, comparaison de quatre épisodes de rupture, écart Brent-WTI, redistribution du trafic entre goulets) dans `docs/data/analysis.json`. Constat : aucune relation en temps normal, un choc de prix seulement quand la route n'a pas de substitut (Ormuz 2026, contre la mer Rouge 2024 contournée par le Cap), puis un compteur bloqué près de zéro qui ne dit plus rien du prix.
- **Research note** ([HTML](https://julesvntr.github.io/comtrack/research/hormuz-note.html), [PDF](https://julesvntr.github.io/comtrack/research/hormuz-note.pdf)) : note courte en anglais, style desk matières premières (13/12/2026) : prime de risque résiduelle du Brent, scénarios de réouverture d'Ormuz à fin T1 2027 avec probabilités, impact sur le Brent et l'écart Brent-WTI, indicateurs à suivre. Figures : `analysis/note_figures.py`.
- Site statique (GitHub Pages) qui lit ces fichiers, avec la tendance par goulet et par série. Aucun serveur, coût nul.

## Limites assumées
- Échantillon AIS terrestre : couverture variable selon les stations volontaires, pas un recensement. Première collecte (13/12/2026, 15 min) : 473 pétroliers à Malacca/Singapour, 60 à Panama, 11 au Bosphore, 10 au Cap, mais aucun à Ormuz, Bab el-Mandeb et Suez, où la couverture terrestre gratuite est quasi nulle. D'où le recours à PortWatch pour les comptages.
- PortWatch : données publiées avec quelques jours de décalage ; les navires à AIS éteint (flotte fantôme) échappent à toutes les sources.
- Incidents : classement automatique, des faux positifs subsistent (une dépêche géolocalisée près d'un goulet sans le concerner directement). Les rayons et les mots exclus ont été réglés sur 8 semaines de données : Suez limité à 100 km pour écarter Le Caire, Bab el-Mandeb à 280 km pour écarter la guerre terrestre au Yémen. GDELT n'a pas de titre d'article : il est reconstitué à partir de l'adresse. L'API DOC de GDELT, plus riche, n'est pas utilisée car elle refuse (erreur 429) la plupart des requêtes venant de GitHub Actions.
- Mise à jour hebdomadaire, pas du temps réel : choix de conception.
- Les rectangles des goulets sont approximatifs (`docs/data/chokepoints.json`).

## Mise en route
1. Aucune clé nécessaire pour l'AIS : l'accès anonyme d'Open Waters suffit (limite : 100 degrés carrés de zone, les 7 goulets en font environ 10). Un jeton gratuit non commercial est facultatif, à mettre dans le secret `OPENWATERS_TOKEN`.
2. EIA : sans clé, le collecteur lit les fichiers historiques publics de l'EIA. Avec une clé gratuite (eia.gov/opendata), à mettre dans le secret `EIA_API_KEY`, il passe par l'API v2, plus stable.
3. Settings > Pages : source "Deploy from a branch", branche `main`, dossier `/docs`.
4. Onglet Actions > "Collecte hebdomadaire" > Run workflow pour la première collecte.

Tests : `pip install -r requirements.txt pytest && pytest -q` (lancés aussi par GitHub Actions à chaque push).

Test local : `pip install -r requirements.txt && python collectors/portwatch.py && python collectors/eia.py && python collectors/gdelt.py && LISTEN_SECONDS=60 python collectors/ais.py && python analysis/hormuz_brent.py`, puis `python -m http.server -d docs`.

## Sources et licences
- **Comptages agrégés uniquement.** Le site étant statique, tout fichier affiché est téléchargeable, donc redistribué. Les conditions d'AISHub, principale source d'Open Waters, interdisent de redistribuer positions et traces mais autorisent les statistiques dérivées. Le collecteur AIS garde donc positions et identifiants en mémoire et n'écrit que des comptages par goulet.
- Crédits : Sources: UN Global Platform; IMF PortWatch (portwatch.imf.org). Data: AISHub contributors, via Open Waters (openwaters.io). Fintraffic / digitraffic.fi, licence CC BY 4.0. Kystverket et BarentsWatch, NLOD 2.0. Récepteurs bénévoles, base ODbL. U.S. Energy Information Administration. GDELT Project (gdeltproject.org), données ouvertes : seuls des liens vers les articles et des compteurs sont publiés.
- aisstream.io ferme le 31 décembre 2026 ; la couverture d'Open Waters après cette date est à mesurer.

## Garder les tâches actives
GitHub désactive les tâches planifiées d'un dépôt public après 60 jours sans activité. Ici, chaque exécution committe ses données, donc le dépôt reste actif.

## Feuille de route
Fait : passages aux goulets (PortWatch), échantillon AIS, fondamentaux EIA, incidents (GDELT), analyse Ormuz face au Brent. À venir : incidents contre prix, estimations de volumes hors AIS, puis autres matières premières.
