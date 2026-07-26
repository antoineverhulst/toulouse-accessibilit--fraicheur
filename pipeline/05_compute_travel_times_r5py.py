"""
Tâche A5 — Calcul des temps de trajet réels avec r5py (marche, vélo, marche+TC).

Intrants :
- Extrait OSM (tâche A3).
- GTFS Tisséo statique (tâche A1).
- Origines : centroïdes des carreaux INSEE 200 m habités (population > 0, tâche A2).
- Destinations : tous les points de data/processed/points_frais.geojson (tâche A1, fusion des
  3 sources V1).
- Date/heure de référence : à définir (caler si possible sur l'horodatage de la carte ICU —
  nuit de juin 2024 — tout en utilisant le GTFS *actuel*, cf. limite déjà documentée dans
  docs/etape2_specs_techniques.md §4).

Sortie attendue : pour chaque carreau, le temps de trajet (minutes) vers CHAQUE point frais et
par mode, puis réduction au point le plus proche par mode (walk_min, bike_min, transit_min,
nearest_point_id, cf. schéma).

⚠️ Étape la plus risquée techniquement du pipeline. Avant de lancer sur toute la métropole :
1. Vérifier qu'un JDK 11+ est installé (r5py en dépend).
2. Tester d'abord sur le petit extrait OSM de l'hyper-centre (voir tâche A3) avec une poignée
   d'origines/destinations, pour valider que l'environnement fonctionne.
3. Ne lancer le calcul complet qu'une fois ce test validé.

TODO (Claude Code) : proposer d'abord un plan (vérification d'environnement + mini test) avant
d'implémenter le calcul à l'échelle de la métropole.
"""

# TODO: implémenter.
