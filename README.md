# Comtrack

Carte des flux de pétroliers aux goulets stratégiques du pétrole (Ormuz, Bab el-Mandeb, Suez, Malacca, Bosphore, Panama, Cap de Bonne-Espérance), mise à jour chaque semaine automatiquement. Premier module d'un outil à plusieurs matières premières.

## Principe
- Collecte hebdomadaire par GitHub Actions : écoute du flux AIS gratuit et anonyme d'Open Waters (agrégation AISHub, stations volontaires, flux nordiques) pendant 15 minutes sur les zones des goulets.
- Les pétroliers (type AIS 80 à 89) sont comptés et localisés, les données écrites dans `docs/data/`.
- Fondamentaux pétrole de l'EIA (Brent, WTI, stocks de brut US, SPR, production, importations, exportations), collectés à chaque exécution dans `docs/data/eia.json` (séries définies dans `docs/data/eia_series.json`).
- Site statique (GitHub Pages) qui lit ces fichiers, avec la tendance par goulet et par série. Aucun serveur, coût nul.

## Limites assumées
- AIS terrestre uniquement, couverture variable selon les stations volontaires : échantillon, pas un recensement. Pas de couverture satellite, navires à AIS éteint invisibles.
- Première collecte (13/12/2026, 15 min) : 473 pétroliers à Malacca/Singapour, 60 à Panama, 11 au Bosphore, 10 au Cap, mais aucun à Ormuz, Bab el-Mandeb et Suez. La couverture terrestre gratuite est quasi nulle au Moyen-Orient : c'est la principale limite du projet à ce stade.
- Mise à jour hebdomadaire, pas du temps réel : choix de conception.
- Les rectangles des goulets sont approximatifs (`docs/data/chokepoints.json`).

## Mise en route
1. Aucune clé nécessaire pour l'AIS : l'accès anonyme d'Open Waters suffit (limite : 100 degrés carrés de zone, les 7 goulets en font environ 10). Un jeton gratuit non commercial est facultatif, à mettre dans le secret `OPENWATERS_TOKEN`.
2. EIA : sans clé, le collecteur lit les fichiers historiques publics de l'EIA. Avec une clé gratuite (eia.gov/opendata), à mettre dans le secret `EIA_API_KEY`, il passe par l'API v2, plus stable.
3. Settings > Pages : source "Deploy from a branch", branche `main`, dossier `/docs`.
4. Onglet Actions > "Collecte hebdomadaire" > Run workflow pour la première collecte.

Tests : `pip install -r requirements.txt pytest && pytest -q` (lancés aussi par GitHub Actions à chaque push).

Test local : `pip install -r requirements.txt && python collectors/eia.py && LISTEN_SECONDS=60 python collectors/ais.py`, puis `python -m http.server -d docs`.

## Sources et licences
Les positions viennent d'Open Waters, qui agrège plusieurs sources, chacune avec sa licence (AISHub, aisstream.io jusqu'au 31 décembre 2026, etc.). Vérifier les conditions de rediffusion avant de publier des positions individuelles ; les comptages par goulet sont moins sensibles. Historique : aisstream.io ferme le 31 décembre 2026, la couverture réelle après cette date est à mesurer.

## Garder les tâches actives
GitHub désactive les tâches planifiées d'un dépôt public après 60 jours sans activité. Ici, chaque exécution committe ses données, donc le dépôt reste actif.

## Feuille de route
Fait : AIS aux goulets, fondamentaux EIA. À venir : incidents (GDELT), analyse flux et incidents contre prix, puis autres matières premières.
