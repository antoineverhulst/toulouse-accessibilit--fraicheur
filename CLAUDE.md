# CLAUDE.md

Contexte pour Claude Code — à lire avant toute tâche sur ce projet.

## Le projet en une phrase

Cartographier les "pièges à chaleur" de Toulouse Métropole : les carreaux qui cumulent une forte
exposition aux îlots de chaleur urbains (ICU), un mauvais accès (marche/vélo/transport en commun) à
un point frais, et une population vulnérable — dans le but d'identifier les zones où il est le plus
difficile d'échapper à la chaleur.

## Documents de référence (à lire avant de coder une tâche)

- `docs/etape1_collecte.md` — recherche initiale, sources de données, définition du problème.
- `docs/etape2_specs_techniques.md` — architecture retenue (grille, couches, indicateurs, stack).
- `docs/schema_geojson.md` — **le contrat de données** entre le pipeline et l'application web. À
  respecter strictement.
- `webapp-mockup/` — maquette d'interface déjà validée avec l'utilisateur (données 100% fictives).
  Elle sert de référence UX pour l'application finale : structure de page, indice combiné
  pondérable, mise en évidence du point frais le plus proche, KPI de population isolée. À adapter
  pour lire les vraies données (`data/processed/*.geojson`) plutôt qu'à réécrire de zéro.

## Décisions verrouillées (ne pas remettre en question sans demander confirmation)

- **Grille de référence** : carreaux INSEE Filosofi 200 m (pas la grille ICU 150 m native).
- **Catalogue "points frais" V2** : `vagues-de-chaleur-lieux-rafraichis` (toutes) +
  `espaces-verts` (superficie réelle ≥ 5 000 m² en EPSG:2154, ~385 des 4 288 entités) +
  `piscines` (22, toutes conservées) + `lacs-des-bases-de-loisirs` (16, toutes conservées).
  `fontaines-a-boire` a été retirée du catalogue (présente en V1). Justification détaillée du
  seuil de superficie et du choix de tout garder pour piscines/lacs (pas de champ de saison
  exploitable, mais cohérent avec le cas d'usage estival) dans `docs/schema_geojson.md §2`.
  Ombrières et cours Oasis reportées à une V3 (pas de dataset ouvert).
- **Mobilité** : temps de trajet **réel**, calculé avec **r5py** sur 3 modes (marche, vélo, marche +
  transport en commun via le GTFS Tisséo). Pas de simple distance à vol d'oiseau en dehors du champ
  `nearest_point_dist_m` qui sert de complément informatif.
- **Carte ICU** : un seul instantané public (nuit 22h30-23h30, juin 2024, résolution 150 m),
  dataset `carte-icu` sur **data.toulouse-metropole.fr** (pas observatoire-climat). 931 polygones.
  Le champ `icu` est **catégoriel texte** : 4 catégories ordinales d'anomalie ΔT (pas des °C
  continus) — voir `docs/schema_geojson.md §4` pour le mapping complet et le tableau des
  effectifs. `exposition_brute` = rang ordinal 0–3 (indice dérivé, pas une température).
  Le pipeline doit rester paramétrable par date/heure (`icu_date`), même s'il n'y a qu'un
  seul scénario disponible pour l'instant.
- **Décalage temporel volontaire exposition/accessibilité** : La carte ICU est une mesure nocturne
  (22h30–23h30, juin 2024) — le seul instantané disponible en open data. Les temps de trajet sont
  calculés pour un **lundi à 10h00** (scénario de référence journée, GTFS Tisséo actuel, pas le
  GTFS de juin 2024). Ce décalage est **intentionnel** : les points frais (parcs, piscines, lacs,
  lieux climatisés) n'ont aucun usage réaliste en pleine nuit. L'accessibilité en journée est plus
  représentative de la capacité réelle d'un habitant à s'y rendre lors d'une vague de chaleur.
  La carte croise donc un risque de chaleur nocturne (persistance des ICU la nuit = pire moment pour
  dormir) avec une accessibilité diurne (moment où l'on peut effectivement rejoindre un point frais).
  Ce choix **doit être expliqué à l'utilisateur final** dans l'interface (note visible près du
  sélecteur de mode ou en pied de page) pour éviter qu'il lise la carte comme "la situation à 22h30".
- **QGIS** = étape intermédiaire de calcul/contrôle visuel. Le livrable final est l'application web.
- **Rôle des poids de l'indice combiné** : exposition / déficit d'accès / vulnérabilité, pondérables
  par l'utilisateur dans l'appli (cf. maquette) — ne pas figer une seule formule côté pipeline, sortir
  les 3 composantes séparément (déjà dans le schéma).

## Points de vigilance techniques

- `reseau-cyclable-et-vert` (data.toulouse-metropole.fr) est **déprécié** (désactivation prévue en
  septembre 2026). `aménagements-cyclables` (schéma national BNAC) est son remplaçant annoncé
  mais **n'est pas encore publié sur le portail** (vérifié 2026-07-26, total_count=0). Le script
  `01_ingest_datasets.py` tente les deux dans l'ordre et se rabat automatiquement sur l'ancien.
- Le GTFS Tisséo téléchargé sera celui d'aujourd'hui, pas celui de juin 2024 — traiter comme un
  scénario de référence, pas une reconstitution historique exacte (à documenter dans le README final).
- r5py nécessite un JDK (11+) installé sur la machine — à vérifier/installer avant de lancer les
  calculs de matrices de trajet.

## Conventions de code

- Python pour tout le pipeline (`geopandas`, `pandas`, `shapely`, `r5py`) — voir `requirements.txt`.
- Scripts numérotés dans `pipeline/`, à exécuter dans l'ordre (`01_...` à `07_...`).
- Ne jamais committer `data/raw/` ni `data/processed/` (gros fichiers binaires — voir `.gitignore`).
- Un script = une responsabilité claire (ingestion, réconciliation, calcul, export...), pas de script
  monolithique.
