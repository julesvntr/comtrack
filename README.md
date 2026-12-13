# Comtrack

Carte des flux de pétroliers aux goulets stratégiques du pétrole (Ormuz, Bab el-Mandeb, Suez, Malacca, Bosphore, Panama, Cap de Bonne-Espérance), mise à jour chaque semaine automatiquement. Premier module d'un outil à plusieurs matières premières.

## Principe
- Collecte hebdomadaire par GitHub Actions : écoute du flux AIS gratuit et anonyme d'Open Waters (agrégation AISHub, stations volontaires, flux nordiques) pendant 15 minutes sur les zones des goulets.
- Les pétroliers (type AIS 80 à 89) sont comptés et localisés, les données écrites dans `docs/data/`.
- Site statique (GitHub Pages) qui lit ces fichiers. Aucun serveur, coût nul.

## Limites assumées
- AIS terrestre uniquement, couverture variable selon les stations volontaires : échantillon, pas un recensement. Pas de couverture satellite, navires à AIS éteint invisibles.
- Mise à jour hebdomadaire, pas du temps réel : choix de conception.
- Les rectangles des goulets sont approximatifs (`docs/data/chokepoints.json`).

## Mise en route
1. Aucune clé nécessaire : l'accès anonyme d'Open Waters suffit (limite : 100 degrés carrés de zone, les 7 goulets en font environ 10). Un jeton gratuit non commercial est facultatif, à mettre dans le secret `OPENWATERS_TOKEN`.
2. Settings > Pages : source "Deploy from a branch", branche `main`, dossier `/docs`.
3. Onglet Actions > "Collecte hebdomadaire" > Run workflow pour la première collecte.

Test local : `pip install -r requirements.txt && LISTEN_SECONDS=60 python collectors/ais.py`, puis `python -m http.server -d docs`.

## Sources et licences
Les positions viennent d'Open Waters, qui agrège plusieurs sources, chacune avec sa licence (AISHub, aisstream.io jusqu'au 31 décembre 2026, etc.). Vérifier les conditions de rediffusion avant de publier des positions individuelles ; les comptages par goulet sont moins sensibles. Historique : aisstream.io ferme le 31 décembre 2026, la couverture réelle après cette date est à mesurer.

## Garder les tâches actives
GitHub désactive les tâches planifiées d'un dépôt public après 60 jours sans activité. Ici, chaque exécution committe ses données, donc le dépôt reste actif.

## Feuille de route
Prix et stocks (EIA), incidents (GDELT), puis autres matières premières.
