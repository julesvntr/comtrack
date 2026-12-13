# Comtrack

Carte des flux de pétroliers aux goulets stratégiques du pétrole (Ormuz, Bab el-Mandeb, Suez, Malacca, Bosphore, Panama, Cap de Bonne-Espérance) et des fondamentaux du marché, mise à jour chaque semaine automatiquement. Premier module d'un outil à plusieurs matières premières.

Site : https://julesvntr.github.io/comtrack/

## Principe
Une tâche GitHub Actions tourne chaque lundi, lance trois collecteurs indépendants (l'échec de l'un n'empêche pas les autres) et committe les résultats dans `docs/data/`.
- **Passages aux goulets (source principale)** : comptages quotidiens de pétroliers d'IMF PortWatch, depuis 2019, dans `docs/data/portwatch.csv`. Ils couvrent les sept goulets, Moyen-Orient compris.
- **Échantillon AIS** : écoute de 15 minutes du flux AIS terrestre gratuit d'Open Waters (agrégation AISHub, stations volontaires, flux nordiques), pétroliers de type AIS 80 à 89 comptés par goulet. Sert de contrôle indépendant là où la couverture le permet.
- Fondamentaux pétrole de l'EIA (Brent, WTI, stocks de brut US, SPR, production, importations, exportations), collectés à chaque exécution dans `docs/data/eia.json` (séries définies dans `docs/data/eia_series.json`).
- Site statique (GitHub Pages) qui lit ces fichiers, avec la tendance par goulet et par série. Aucun serveur, coût nul.

## Limites assumées
- Échantillon AIS terrestre : couverture variable selon les stations volontaires, pas un recensement. Première collecte (13/12/2026, 15 min) : 473 pétroliers à Malacca/Singapour, 60 à Panama, 11 au Bosphore, 10 au Cap, mais aucun à Ormuz, Bab el-Mandeb et Suez, où la couverture terrestre gratuite est quasi nulle. D'où le recours à PortWatch pour les comptages.
- PortWatch : données publiées avec quelques jours de décalage ; les navires à AIS éteint (flotte fantôme) échappent à toutes les sources.
- Mise à jour hebdomadaire, pas du temps réel : choix de conception.
- Les rectangles des goulets sont approximatifs (`docs/data/chokepoints.json`).

## Mise en route
1. Aucune clé nécessaire pour l'AIS : l'accès anonyme d'Open Waters suffit (limite : 100 degrés carrés de zone, les 7 goulets en font environ 10). Un jeton gratuit non commercial est facultatif, à mettre dans le secret `OPENWATERS_TOKEN`.
2. EIA : sans clé, le collecteur lit les fichiers historiques publics de l'EIA. Avec une clé gratuite (eia.gov/opendata), à mettre dans le secret `EIA_API_KEY`, il passe par l'API v2, plus stable.
3. Settings > Pages : source "Deploy from a branch", branche `main`, dossier `/docs`.
4. Onglet Actions > "Collecte hebdomadaire" > Run workflow pour la première collecte.

Tests : `pip install -r requirements.txt pytest && pytest -q` (lancés aussi par GitHub Actions à chaque push).

Test local : `pip install -r requirements.txt && python collectors/portwatch.py && python collectors/eia.py && LISTEN_SECONDS=60 python collectors/ais.py`, puis `python -m http.server -d docs`.

## Sources et licences
- **Comptages agrégés uniquement.** Le site étant statique, tout fichier affiché est téléchargeable, donc redistribué. Les conditions d'AISHub, principale source d'Open Waters, interdisent de redistribuer positions et traces mais autorisent les statistiques dérivées. Le collecteur AIS garde donc positions et identifiants en mémoire et n'écrit que des comptages par goulet.
- Crédits : Sources: UN Global Platform; IMF PortWatch (portwatch.imf.org). Data: AISHub contributors, via Open Waters (openwaters.io). Fintraffic / digitraffic.fi, licence CC BY 4.0. Kystverket et BarentsWatch, NLOD 2.0. Récepteurs bénévoles, base ODbL. U.S. Energy Information Administration.
- aisstream.io ferme le 31 décembre 2026 ; la couverture d'Open Waters après cette date est à mesurer.

## Garder les tâches actives
GitHub désactive les tâches planifiées d'un dépôt public après 60 jours sans activité. Ici, chaque exécution committe ses données, donc le dépôt reste actif.

## Feuille de route
Fait : passages aux goulets (PortWatch), échantillon AIS, fondamentaux EIA. À venir : incidents (GDELT), analyse flux et incidents contre prix, puis autres matières premières.
