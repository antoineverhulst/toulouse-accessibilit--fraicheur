"""
Tâche A7 — Export final.

Écrit :
- data/processed/carreaux.geojson
- data/processed/points_frais.geojson

Le format exact des propriétés est défini dans docs/schema_geojson.md — À RESPECTER
STRICTEMENT pour que l'application web (tâche B1) puisse charger ces fichiers sans adaptation
côté pipeline.

Points d'attention :
- Reprojeter en WGS84 (EPSG:4326) pour un usage direct dans Leaflet.
- Vérifier la taille des fichiers produits : si trop volumineux pour un chargement direct côté
  client, envisager une simplification de géométrie (`simplify()`) ou un découpage en tuiles —
  à évaluer une fois le volume réel de carreaux connu (tâche A8 sert aussi à ce contrôle).

TODO (Claude Code) : implémenter l'export, avec un contrôle automatique (assert) que toutes les
propriétés attendues du schéma sont bien présentes avant écriture.
"""

# TODO: implémenter.
