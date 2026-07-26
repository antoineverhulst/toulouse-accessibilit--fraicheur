# Toulouse îlots de chaleur / zones fraîches — Étape 2 : Spécifications techniques

*Document de travail — décisions prises en dialogue le 26/07/2026, à ajuster si besoin*

---

## 1. Principe général

Produire, pour chaque **carreau de la grille INSEE 200 m** couvrant Toulouse Métropole, un jeu d'indicateurs croisant :
1. l'**exposition à la chaleur** (carte ICU),
2. le **temps de trajet réel** (marche, vélo, transport en commun) vers le point frais le plus proche,
3. la **vulnérabilité de la population** résidente (âge, précarité, qualité du bâti).

Objectif final : repérer les carreaux qui cumulent forte chaleur, mauvaise accessibilité à un point frais, et population vulnérable — les véritables **"pièges à chaleur"** de la métropole.

**Découpage des rôles** :
- **QGIS / scripts Python (PyQGIS + géo-libs)** = étape intermédiaire de production des couches et du calcul (ce document).
- **Application web (étape 3, Claude Code)** = livrable final, consomme les couches produites ici.

---

## 2. Grille de référence

**Décision : grille INSEE Filosofi 200 m** (identifiants Inspire officiels) comme carreau de référence pour tout le projet.

- La carte ICU (150 m) est rééchantillonnée sur cette grille par **interpolation surfacique pondérée** (aire d'intersection entre chaque carreau ICU 150 m et chaque carreau INSEE 200 m). C'est un choix classique d'interpolation aréale — QGIS le fait bien via l'outil *Union* + calcul pondéré par surface, ou via `geopandas.overlay`.
- Tout ce qui est ponctuel (fontaines, lieux rafraîchis, arrêts de transport) est simplement spatialement joint au carreau INSEE qui le contient — pas de problème de rééchantillonnage pour ces couches.
- Limite connue : un carreau INSEE peut chevaucher plusieurs carreaux ICU avec des valeurs différentes → la valeur agrégée est une moyenne pondérée, donc lisse un peu les extrêmes locaux. À documenter dans les limites méthodologiques.

---

## 3. Catalogue des couches — V1 (ce qui est directement exploitable)

| Couche | Source | Rôle | Format |
|---|---|---|---|
| Exposition ICU | `carte-icu` (observatoire-climat.toulouse-metropole.fr) | Sévérité de l'îlot de chaleur, nuit de juin 2024, résolution 150 m | Polygones + attribut température/anomalie |
| Population & vulnérabilité | Filosofi carreaux 200 m (INSEE, revenus 2019) | `ind_65_79`, `ind_80p`, `men_pauv`, `log_av45`, `log_soc`, etc. | GeoPackage (déjà en carreaux 200 m — carreau de référence direct) |
| Points frais — établissements | `vagues-de-chaleur-lieux-rafraichis` | Lieux climatisés/tempérés publics et privés | Points |
| Points frais — eau | `fontaines-a-boire` | Fontaines à boire (mise à jour quotidienne) | Points |
| Points frais — végétal | `espaces-verts` | Espaces verts de la Ville de Toulouse | Polygones (on utilisera le centroïde ou le point d'entrée le plus proche comme destination de routing) |
| Accessibilité PMR | `access-erp-vt` | Niveau d'accessibilité des 780 ERP — à croiser avec les lieux rafraîchis pour savoir lesquels sont réellement accessibles PMR | Points + statut |
| Réseau piéton & cyclable | Extrait OSM (PBF) de Toulouse Métropole + `réseau cyclable` municipal en couche de vérification/enrichissement | Réseau de routage pour r5py (marche + vélo) | OSM PBF (routing) / GeoJSON (QA) |
| Transport en commun | `tisseo-gtfs` (data.toulouse-metropole.fr) | Réseau bus/métro/tram/Téléo, horaires réels | GTFS (zip) |

**Reporté à une V2** (nécessite digitalisation manuelle, pas de dataset ouvert direct) : ombrières, cours Oasis, bases de loisirs — actuellement seulement listées en texte dans les plans annuels.

**À vérifier en étape 3** : le jeu `reseau-cyclable-et-vert` est marqué comme déprécié (désactivation prévue en septembre 2026). Vérifier d'abord si un jeu `aménagements-cyclables` (suivant le schéma national BNAC) est déjà disponible sur le portail, et l'utiliser à la place si oui.

---

## 4. Calcul des temps de trajet réels (r5py)

**Décision : r5py**, calcul par lots (pas de serveur de routing live pour cette V1).

Principe :
- **Intrants** : extrait OSM PBF de Toulouse Métropole (réseau marche + vélo), GTFS Tisséo (transport en commun), date/heure de référence (à caler sur l'horodatage de la carte ICU : nuit de juin 2024 — ou une date "type" si l'horaire exact GTFS de juin 2024 n'est plus dans les données Tisséo actuelles, à vérifier).
- **Origines** : centroïdes des carreaux INSEE 200 m habités (`ind` > 0).
- **Destinations** : tous les points de la couche "points frais" (établissements rafraîchis + fontaines + entrées d'espaces verts).
- **Sorties** : pour chaque carreau, temps de trajet vers *chaque* point frais, par mode (marche seule, vélo seul, marche+TC). On retient ensuite le temps vers le point le plus proche par mode, et un temps "meilleur mode" global.
- r5py permet de préciser des profils (marche+TC combinée, à pied uniquement, vélo uniquement) en un seul run par mode — donc 3 matrices de résultats.

**Point d'attention pour l'étape 3** : le GTFS Tisséo téléchargé sera un GTFS *actuel*, pas celui de juin 2024. Pour une V1 cohérente, on calcule le temps de trajet avec le GTFS et le réseau piéton/cyclable **actuels**, et on les croise avec la carte de chaleur de juin 2024 en la traitant comme un **scénario de référence** plutôt que comme une photo datée à l'heure près. À expliciter clairement dans la documentation de l'appli pour ne pas induire en erreur sur la précision temporelle.

---

## 5. Indicateurs produits par carreau

Plutôt qu'un seul score composite (risque de masquer des nuances méthodologiques discutables), on produit **3 sous-indices normalisés (0-1) et un indice combiné optionnel** :

1. **Exposition** — valeur ICU rééchantillonnée (normalisée sur l'étendue observée).
2. **Déficit d'accessibilité** — croissant avec le temps de trajet vers le point frais le plus proche (par mode et en "meilleur mode"). Un carreau à 3 min à pied d'un parc a un déficit faible ; un carreau à 25 min a un déficit élevé.
3. **Vulnérabilité** — combinaison simple des variables Filosofi (ex. part de 65 ans et + et 80 ans et +, part de ménages pauvres, part de logements anciens/sociaux) — à définir précisément ensemble (pondération égale au départ, ajustable).
4. **Indice combiné "piège à chaleur"** (optionnel, activable dans l'appli) = produit ou moyenne pondérée des 3 précédents — pour le repérage rapide des zones prioritaires, tout en gardant les 3 dimensions consultables séparément pour la transparence.

---

## 6. Stack technique retenue

- **Python** (geopandas, pandas, shapely, rasterio si besoin) pour l'essentiel du pipeline de données.
- **r5py** pour les matrices de temps de trajet multimodal.
- **QGIS / PyQGIS** pour les contrôles visuels, les ajustements manuels de géométrie, et l'export des couches finales en GeoPackage (facilement lisible par le futur web app).
- Sortie finale : un ou plusieurs **GeoPackage / GeoJSON** par carreau avec tous les indicateurs — c'est ce que l'application web (étape 3) viendra consommer et afficher (carte interactive, filtre par mode de déplacement, éventuellement slider si on ajoute d'autres instantanés ICU un jour).

---

## 7. Limites connues à documenter dans le projet

- Un seul instantané ICU disponible en open data (nuit, juin 2024) — pas de comparaison jour/nuit possible pour l'instant. Pipeline conçu pour absorber d'autres instantanés dès qu'ils seront disponibles (paramètre "date/heure" traité comme une dimension, pas une constante en dur).
- Le GTFS et le réseau piéton/cyclable utilisés sont ceux d'aujourd'hui, pas de juin 2024 — à traiter comme un scénario de référence, pas une reconstitution historique exacte.
- Les données Filosofi datent des revenus 2019 (millésime le plus récent disponible à cette granularité).
- L'interpolation surfacique 150 m → 200 m lisse les valeurs extrêmes locales de la carte ICU.
- Ombrières, cours Oasis et bases de loisirs ne sont pas encore intégrées (pas de dataset ouvert) — reportées en V2.

---

## 8. Prochaine étape

Étape 3 : coder le pipeline (Python/r5py/QGIS) puis l'application web avec Claude Code. On peut soit commencer directement par le pipeline de données, soit d'abord maquetter l'app web pour valider ce qu'on veut afficher avant de finaliser tous les calculs — à voir ensemble selon votre préférence.
