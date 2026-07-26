"""
Tâche A3 — Extraction d'un extrait OSM (PBF) pour Toulouse Métropole.

r5py a besoin d'un fichier .osm.pbf couvrant la zone d'étude pour construire son réseau de
routage marche/vélo. Sources possibles : Geofabrik (extraits régionaux Occitanie) ou BBBike
(extraits sur mesure par bounding box, plus légers).

Recommandation : commencer par un TOUT PETIT extrait (juste l'hyper-centre) pour valider que
r5py fonctionne dans cet environnement (JDK présent, r5py installé correctement) avant de
télécharger et traiter l'extrait complet de la métropole. Voir tâche A5 pour ce test de
validation — à faire AVANT de lancer le calcul complet.

TODO (Claude Code) :
1. Télécharger/découper l'extrait OSM sur l'emprise de Toulouse Métropole.
2. Vérifier la présence des tags nécessaires au routage vélo (highway=cycleway, cycleway=*)
   pour, à terme, pouvoir croiser avec le jeu municipal "aménagements-cyclables" en couche de
   vérification qualité (pas comme réseau de routage principal, qui reste OSM).
"""

# TODO: implémenter.
