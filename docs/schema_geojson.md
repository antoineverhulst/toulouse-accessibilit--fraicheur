# Schéma de données cible — le contrat pipeline ↔ application web

Ce document définit précisément ce que le pipeline (dossier `pipeline/`) doit produire, et ce que
l'application web (dossier `webapp/`) doit consommer. Le respecter permet de développer les deux
côtés en parallèle : tant que ce schéma ne change pas, l'appli web n'a pas besoin d'être retouchée
quand le pipeline évolue.

## 1. `data/processed/carreaux.geojson`

Une `FeatureCollection` de polygones, un par carreau INSEE Filosofi 200 m habité.

```json
{
  "type": "Feature",
  "geometry": { "type": "Polygon", "coordinates": [...] },
  "properties": {
    "cell_id": "CRS3035RES200mN2559000E3210000",
    "population": 187,

    "exposition": 0.67,
    "exposition_brute": 2,
    "icu_date": "2024-06-01T22:30:00+02:00",

    "walk_min": 8.0,
    "bike_min": 3.0,
    "transit_min": 11.0,
    "nearest_point_id_walk": "vert_042",
    "nearest_point_id_bike": "vert_042",
    "nearest_point_id_transit": "clim_007",
    "nearest_point_dist_m": 640,

    "vulnerabilite": 0.41,
    "pct_65plus": 19.0,
    "pct_pauvre": 22.0,
    "pct_bati_av70": 34.0
  }
}
```

| Champ | Type | Description |
|---|---|---|
| `cell_id` | string | Identifiant Inspire du carreau INSEE (200 m) |
| `population` | int | Population Filosofi du carreau |
| `exposition` | float 0–1 | Rang ICU normalisé sur [0, 1] (rang / 3) — indice ordinal dérivé, **pas une température** |
| `exposition_brute` | int 0–3 | Rang ordinal ICU agrégé sur le carreau (voir §4 pour le mapping catégorie → rang). Indice ordinal dérivé d'intervalles catégoriels, **pas une mesure directe en °C**. Gardé pour tooltip et débogage. |
| `icu_date` | string ISO 8601 | Horodatage du scénario ICU utilisé (permet plus tard de gérer plusieurs dates) |
| `walk_min` / `bike_min` / `transit_min` | float (minutes) | Temps de trajet réel (r5py), minimum sur l'ensemble des points frais, par mode |
| `nearest_point_id_walk` / `nearest_point_id_bike` / `nearest_point_id_transit` | string | Référence vers `points_frais.geojson` — le point frais qui **réalise effectivement** `walk_min`/`bike_min`/`transit_min` (argmin sur la matrice de trajet du mode), **pas** le point le plus proche à vol d'oiseau. Peut différer d'un mode à l'autre (le réseau de bus ne suit pas la proximité géométrique) — d'où 3 champs distincts plutôt qu'un seul. `null` si le mode n'atteint aucun point frais. |
| `nearest_point_dist_m` | float | Distance à vol d'oiseau au point frais géométriquement le plus proche — **indépendant du mode et des champs `nearest_point_id_*`** ci-dessus (peut désigner un point différent). Information complémentaire seulement : ne pas l'utiliser pour retrouver "le" point affiché à l'écran, ni pour tracer un itinéraire — voir §6. |
| `vulnerabilite` | float 0–1 | Score composite — moyenne pondérée à parts égales (1/3 chacun) de `pct_65plus`, `pct_pauvre` et `pct_bati_av70`, chaque composante normalisée min-max sur l'ensemble des carreaux |
| `pct_65plus` | float (%) | Part de la population âgée de 65 ans et plus (`ind_65_79 + ind_80p`) / `ind` |
| `pct_pauvre` | float (%) | Part des ménages sous le seuil de pauvreté `men_pauv` / `men` |
| `pct_bati_av70` | float (%) | Part des logements construits avant 1970 (`log_av45 + log_45_70`) / `men` — proxy de bâti mal isolé thermiquement |

## 2. `data/processed/points_frais.geojson`

Une `FeatureCollection` de points, fusionnant les 3 sources V1.

```json
{
  "type": "Feature",
  "geometry": { "type": "Point", "coordinates": [1.4478, 43.5978] },
  "properties": {
    "id": "vert_042",
    "name": "Jardin des Plantes",
    "type": "vert",
    "pmr_accessible": true
  }
}
```

`type` ∈ `{"vert", "climatise", "piscine", "lac"}`.

`pmr_accessible` a une source différente selon `type` :
- `climatise` : croisement spatial avec `access-erp-vt` (le plus proche ERP à moins de 50 m) —
  peut être `null` si aucun ERP à cette distance.
- `piscine` : champ natif `accessibilite_psh` du dataset `piscines`, casté en booléen —
  pas de jointure avec `access-erp-vt` pour cette source (le champ natif est plus fiable).
- `vert`, `lac` : toujours `null` — pas de notion d'accessibilité PMR pertinente pour un
  espace vert ou un plan d'eau en plein air dans les sources disponibles.

### Catalogue "points frais" — décisions de filtrage

| Source | Filtrage retenu | Justification |
|---|---|---|
| `vagues-de-chaleur-lieux-rafraichis` | Aucun (tous conservés) | Dataset déjà qualifié (lieux officiellement désignés rafraîchis) |
| `espaces-verts` | Superficie réelle ≥ 5 000 m² (EPSG:2154) | Sur 4 288 entités, la distribution est très concentrée vers le bas (43% < 200 m², médiane 297 m²) — la majorité sont des ronds-points ou bandes végétalisées sans usage réaliste comme repère de fraîcheur. Le seuil de 5 000 m² retient ~385 entités (9.0% du total), un ordre de grandeur cohérent avec des parcs et jardins de taille significative. Calcul validé sur la distribution réelle (percentiles p90=4 417 m², p95=8 712 m²) plutôt que fixé arbitrairement. |
| `piscines` | Aucun (22 conservées) | Le dataset ne contient aucun champ de saison d'ouverture ni d'indication fiable intérieur/extérieur (seulement 4/22 libellés texte libres le mentionnent). Filtrer serait arbitraire ; à l'inverse, garder toutes les piscines reste cohérent avec le cas d'usage (vague de chaleur = saison estivale), période où la quasi-totalité des piscines toulousaines — y compris les bassins extérieurs — sont ouvertes. |
| `lacs-des-bases-de-loisirs` | Aucun (16 conservés) | Petit nombre d'entités, toutes correspondant à des plans d'eau de loisirs réels (Sesquières, La Ramée, Quinze Sols, Pinot) ; le champ `surface` natif du dataset est conservé tel quel, pas de seuil appliqué. |
| `fontaines-a-boire` | **Retiré du catalogue** | Ne fait plus partie du catalogue "points frais" (V1 → V2, cf. `CLAUDE.md`). |

## 3. Correspondance avec la maquette d'interface (`webapp-mockup/`)

La maquette validée avec l'utilisateur utilise des noms de variables JS légèrement différents
(camelCase, générés en mémoire). Lors du portage vers les vraies données, deux options :

- **Renommer côté pipeline** pour matcher un-à-un les noms JS (`walk_min` → `walkMin`, etc.) — le
  plus rapide.
- **Adapter le JS** pour lire les noms du schéma ci-dessus — plus propre à long terme.

Décision laissée à l'appréciation de Claude Code au moment du portage (tâche B1), en cohérence avec
le reste du code.

## 4. Source ICU — nature catégorielle du champ `icu` (carte-icu)

### Source réelle

Dataset `carte-icu` sur **data.toulouse-metropole.fr** (dataset fédéré depuis `toulouse-metropole`).
Description officielle : *"ICU juin 2024 22h30-23h30 TT9 — Résolution 150 m"*.
931 enregistrements, un polygone de 150 m par carreau.

Le champ `icu` (type `text`, annotation `unit: "°C"`) contient des **intervalles ordinaux
d'anomalie de chaleur** (ΔT par rapport à une référence rurale/périphérique), pas des
températures absolues continues.

### Catégories exhaustives (vérifié via l'API facets, 2026-07-26)

| Catégorie source | Interprétation | Effectif | Rang ordinal | Borne inf. ΔT (°C) |
|---|---|---:|---:|---:|
| `"0"` | Anomalie nulle — pas d'ICU | 8 | 0 | 0 |
| `"<2"` | ICU faible — ΔT < 2 °C | 363 | 1 | 0 |
| `"[2;3["` | ICU modéré — 2 ≤ ΔT < 3 °C | 383 | 2 | 2 |
| `">=3"` | ICU fort — ΔT ≥ 3 °C | 177 | 3 | 3 |
| **Total** | | **931** | | |

### Mapping retenu pour `exposition_brute` (tâche A4)

`exposition_brute` = **rang ordinal (0 / 1 / 2 / 3)**, calculé par interpolation surfacique
pondérée lors du rééchantillonnage 150 m → 200 m (moyenne pondérée par aire d'intersection,
arrondie à l'entier le plus proche ou conservée en float selon le choix de l'étape A4).

`exposition` = `exposition_brute / 3`, normalisé sur [0, 1].

**Avertissements à conserver dans les tooltips de l'application :**
- L'indice ICU est **ordinal** : l'écart entre rang 1 et rang 2 ne vaut pas nécessairement
  l'écart entre rang 2 et rang 3 en °C réels.
- La borne supérieure de `">=3"` est inconnue — la catégorie est ouverte vers le haut.
- La catégorie `"0"` (8 carreaux) est distincte de `"<2"` dans le dataset source ;
  les deux sont mappées à une anomalie ΔT ≤ 2 °C mais le rang 0 signale l'absence totale d'ICU.
- Ce n'est **pas** une température absolue ni une mesure terrain directe.

## 5. Décalage temporel exposition / accessibilité — scénario retenu

### Situation

| Couche | Horodatage | Justification |
|---|---|---|
| Exposition ICU (`exposition`, `icu_date`) | Nuit du 1er juin 2024, 22h30–23h30 | Seul instantané disponible en open data |
| Accessibilité (`walk_min`, `bike_min`, `transit_min`) | Lundi à 10h00 (date future, GTFS actuel) | Scénario journée de semaine de référence |

### Justification du décalage volontaire

Les temps de trajet sont calculés **en journée** (10h le lundi), et non à 22h30 pour coïncider
avec l'heure de la mesure ICU. Ce choix est délibéré :

1. **Les points frais sont diurnes.** Parcs, piscines, lacs et lieux climatisés sont fermés ou
   inaccessibles en pleine nuit. Un trajet calculé à 22h30 en transport en commun serait
   non-représentatif des horaires de service réels (réseau de nuit très réduit).

2. **La problématique "piège à chaleur" est diurne.** L'ICU nocturne mesure la persistance de
   la chaleur après le coucher du soleil (la nuit est souvent le moment le plus critique pour les
   personnes vulnérables, notamment pour dormir), mais la capacité à "s'échapper" vers un point
   frais s'exerce le jour. La carte croise donc : **quels quartiers souffrent d'un fort ICU la nuit
   ET, en journée, restent mal desservis en points de fraîcheur ?**

3. **Robustesse du GTFS.** Le GTFS utilisé est celui d'aujourd'hui (pas celui de juin 2024, qui
   n'est plus disponible). Calculer à 10h sur un lundi est un scénario de référence stable et
   représentatif des horaires habituels de semaine.

### Formulation recommandée pour l'interface utilisateur

> **À propos des données ·** L'exposition à la chaleur est mesurée la nuit (22h30–23h30, juin 2024),
> heure à laquelle les îlots de chaleur urbains sont les plus marqués. Les temps de trajet vers un
> point frais sont calculés en journée (lundi 10h), car c'est le moment où parcs, piscines, lacs et
> lieux climatisés sont accessibles. Cette carte ne représente pas la situation à 22h30 : elle croise un
> risque nocturne avec une accessibilité diurne pour identifier les quartiers les plus exposés.

Cette formulation (ou une variante) doit apparaître **dans l'interface finale**, visible sans clic
supplémentaire (pied de page ou tooltip du panneau de mode). Voir `webapp-mockup/index.html` pour
l'emplacement retenu.

## 6. Points de vigilance

- Un carreau peut ne pas avoir de point frais à moins de X km (zone rurale en périphérie de la
  métropole) : prévoir un cas `nearest_point_id_<mode>: null` et des temps de trajet `null` plutôt
  qu'une valeur arbitraire.
- `icu_date` doit être un vrai paramètre, pas une constante codée en dur, même s'il n'y a qu'une
  seule valeur possible aujourd'hui (cf. limites documentées dans `etape2_specs_techniques.md`).
- **`nearest_point_id_walk` / `_bike` / `_transit` vs `nearest_point_dist_m`** : ces champs ne
  décrivent pas le même point. Les trois premiers sont l'argmin de la matrice de trajet r5py pour
  leur mode (le point réellement le plus rapide à atteindre) ; `nearest_point_dist_m` est calculé
  indépendamment, par simple distance euclidienne au point frais le plus proche, quel que soit le
  mode. Pour un même carreau, ces points peuvent différer (particulièrement en TC, où le réseau de
  bus ne suit pas la proximité géométrique). Côté application, utiliser systématiquement le champ
  `nearest_point_id_<mode>` correspondant au mode affiché pour retrouver "le" point frais du panneau
  de détail et du tracé — ne jamais utiliser `nearest_point_dist_m` comme s'il s'agissait de la
  distance à ce point-là : ce n'est qu'une information complémentaire, affichée séparément.
