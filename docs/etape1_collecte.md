# Toulouse îlots de chaleur / zones fraîches — Étape 1 : Collecte & définition du problème

*Dossier de collecte réalisé le 26/07/2026 — sources consultées (liens fournis + recherches complémentaires)*

---

## 1. Sources consultées

### Liens fournis par l'utilisateur

| Source | Statut | Contenu clé |
|---|---|---|
| plusfraichemaville.fr — fiche projet Toulouse | ✅ Lu | Fiche complète du projet "Cap Toulouse + Fraîche 2050" (ADEME) |
| toulouscope.fr | ❌ Bloqué (accès automatisé refusé) | À consulter manuellement |
| Annexe délibération Cap 2050 (PDF) | ✅ Lu | Détail des 10 axes stratégiques |
| Délibération Cap 2050 (PDF) | ✅ Lu | Texte officiel du conseil municipal (20/06/2025) |
| Plan annuel 2025 (PDF) | ✅ Lu | 30 actions opérationnelles détaillées |
| Plan annuel 2024 (PDF) | non re-consulté séparément (repris dans la fiche projet) | — |
| carto.toulouse.fr/ZONESFRAICHES | ❌ Bloqué (robots.txt interdit le scraping) | Carte interactive officielle des zones de fraîcheur — accès uniquement navigateur/API |
| data.gouv.fr — réutilisation ICU Toulouse | ✅ Lu | Pointe vers 30 jeux de données de stations météo (réseau TESO) |
| numerique360.banquedesterritoires.fr | ✅ Lu | Interview détaillée sur le dispositif technique de monitoring (IADATA, capteurs, algorithme IA) |
| data.toulouse-metropole.fr | ✅ Lu (portail générique, JS) | Portail open data — voir §4 pour les jeux de données identifiés |
| observatoire-climat-toulouse-metropole.opendatasoft.com | ✅ Lu (portail générique, JS) | Observatoire climat — indicateurs ICU, canopée, désimperméabilisation |
| Catalogue PCAET Acte II (PDF, 60+ pages) | ✅ Lu | 124 fiches actions — mobilité, biodiversité, énergie, qualité de l'air |

### Sources complémentaires trouvées

- **AUAT — "Les espaces verts et leur accès dans la métropole de Toulouse"** (sept. 2023, PDF) : étude d'accessibilité piétonne aux espaces verts basée sur la règle **3-30-300** (Cecil Konijnendijk / OMS), isochrones calculés avec OSRM. **Directement pertinent pour le point (iii).**
- **data.toulouse-metropole.fr/explore/dataset/carte-icu** : carte des îlots de chaleur urbains, résolution 150 m, mise à jour périodique.
- **data.toulouse-metropole.fr** : jeux de données `espaces-verts`, `aires-de-jeux`, `reseau-cyclable`, `comptage-velo-eco-counter`, `tisseo-gtfs`, `api-temps-reel-tisseo`.
- **Documentation développeur Tisséo** : API temps réel, GTFS statique (arrêts avec attributs accès PMR et présence d'abri).
- Articles de contexte (aua-toulouse.org, metropole.toulouse.fr) sur la végétalisation et la biodiversité.

---

## 2. Résumé — Le projet "Cap Toulouse + Fraîche 2050"

### Gouvernance et calendrier
- **2022** : lancement du plan "Toulouse + fraîche" après la canicule record de l'été 2022.
- **2023–2025** : plans annuels successifs (actions concrètes et mesurables).
- **20 juin 2025** : délibération municipale adoptant la démarche structurante **"Cap Toulouse + Fraîche 2050"**, fondée sur une modélisation scientifique Météo-France (une première pour une collectivité).
- Trajectoire visée : adaptation à un climat futur **+4 °C**, horizon **2050**, avec un plan d'action révisé chaque année.
- Budget : ~50 M€ sur 2022-2025, cofinancé par Toulouse Métropole, l'agence de l'eau et le fonds vert.
- Partenaires : ADEME, AUAT, Météo-France, Oppidéa-Europolia, **Tisséo**, Toulouse Métropole Habitat.

### Objectifs chiffrés à 2050
- Résorber **70 %** des zones d'ICU "fort" et **84 %** des ICU "de bascule" (zones habituellement fraîches mais vulnérables en conditions extrêmes).
- Planter **670 000 arbres** de haute tige (dont 120 000 déjà plantés depuis 2020, soit 550 000 restants).
- **Désimperméabiliser 13 km²** de sols.
- Faire évoluer l'**albédo moyen de la ville à 0,4** (matériaux plus clairs).
- Gain estimé : **-1,4 à -1,44 °C** sur les ICU forts, **-0,15 °C** additionnel via l'albédo (+ 6,8 GWh/j d'économie, équivalent à ~50 000 logements).

### Les 10 axes stratégiques
1. Végétaliser (arbres, squares, désartificialisation)
2. Ville perméable (dégoudronnage)
3. Gestion de l'eau pluviale
4. Albédo des espaces publics et bâtiments
5. Ombrières (là où la végétalisation est impossible)
6. Aménagement urbain / PLUi-H 2026 (Indice de Potentiel de Rafraîchissement)
7. **Alerte canicule** — dont un objectif d'**un "espace refuge climatique" par quartier**
8. Expérimentation (revêtements, climatisation adiabatique, monitoring)
9. Formation / sensibilisation
10. Association des citoyens

### Actions concrètes marquantes (plans annuels 2024-2025)
- 22 "cours Oasis" désimperméabilisées en 2025 dans des écoles ; objectif de généralisation des brasseurs d'air d'ici fin 2026.
- 61 000 m² débitumisés en 2025 ; objectif de 20 ha cumulés sur 2020-2026.
- Revêtements "grenaillés" (clairs) : jusqu'à **-6 à -10 °C** de température de surface mesurée, y compris sur pistes cyclables.
- 23 ombrières installées (2023-2025), dont plusieurs sur des stations de métro et des places publiques.
- **Bouclier anti-chaleur** dès l'alerte orange : horaires étendus des piscines/parcs, télétravail, **ticket de transport en commun "planète" à prix réduit lors des alertes rouges**.
- **Plan "Tisséo frais"** : espace voyageurs climatisé avec fontaine à eau à la station Jean-Jaurès, "brigade fraîcheur" pour repérer les personnes en hyperthermie dans les transports.
- Cartographie en ligne des fontaines et "zones de fraîcheur sélectionnées" (action 29) — c'est la carte carto.toulouse.fr/ZONESFRAICHES.

### Le dispositif technique de monitoring (très pertinent pour l'étape 3 / QGIS)
- **~50-60 stations météo** low-power (réseau **Sigfox**, migration en cours vers **LoRa**), remontant température, hygrométrie, pluie, pression, vent **toutes les 15 minutes**.
- Historique : idée née dès 2018 (stagiaire), premières données ouvertes en 2019, algorithme d'extrapolation par IA développé via une thèse CIFRE avec Météo-France (dès 2019), PoC Big Data avec la Caisse des Dépôts en 2020.
- Plateforme interne **IADATA** (~80 k€), qui héberge la cartographie ICU parmi d'autres cas d'usage.
- La carte ICU croise les données stations avec **topographie, contexte bâti, orientation des rues, trames verte/bleue** ; calcul par extrapolation "à hauteur humaine".
- Carte ouverte : `carte-icu` sur data.toulouse-metropole.fr, résolution **150 m**.
- Un réseau CNRM/Météo-France de ~60 capteurs est aussi mentionné dans le PCAET (fiche action n°10) pour affiner la caractérisation ICU/îlots de fraîcheur.
- Différence mesurée de +1 °C en permanence entre le centre-ville (brique toulousaine, très minérale) et la station Météo-France de référence en zone aéroportuaire.

---

## 3. Jeux de données ouverts identifiés (pour QGIS — étape 3)

| Jeu de données | Portail | Intérêt |
|---|---|---|
| `carte-icu` | data.toulouse-metropole.fr | Carte ICU, résolution 150 m — **cœur du sujet chaleur** |
| Stations météo (30 jeux, réseau TESO) | data.gouv.fr / Toulouse Métropole | Séries temporelles température/humidité par station géolocalisée |
| `espaces-verts` | data.toulouse-metropole.fr | Polygones des espaces verts de la ville de Toulouse |
| `aires-de-jeux` | data.toulouse-metropole.fr | Points, aires de jeux dans les espaces verts |
| `reseau-cyclable` | data.toulouse-metropole.fr | Linéaire des aménagements cyclables (typologie détaillée) |
| `comptage-velo-eco-counter` | data.toulouse-metropole.fr | Fréquentation vélo par compteur, utile pour pondérer la mobilité active |
| `tisseo-gtfs` + `api-temps-reel-tisseo` | data.toulouse-metropole.fr | Réseau bus/métro/tram : arrêts, lignes, horaires (attributs accès PMR, abri) |
| Observatoire du climat Toulouse Métropole | opendatasoft | Indicateurs de suivi (canopée, désimperméabilisation, albédo) |
| carto.toulouse.fr/ZONESFRAICHES | Carto Toulouse (visualiseur, non scrapable) | Carte officielle "zones de fraîcheur" (fontaines, bâtiments climatisés, espaces verts sélectionnés) — accès à négocier (export, capture, ou contact Toulouse Métropole) |
| AUAT — étude accès espaces verts | PDF (pas un flux de données) | Méthodologie d'isochrones à répliquer/étendre (OSM + OSRM + IGN) |

**Point de vigilance :** `carto.toulouse.fr` refuse l'accès automatisé (robots.txt). Pour l'étape 3, il faudra soit trouver l'API sous-jacente (souvent un flux ArcGIS/WFS derrière ce type de visualiseur), soit demander l'accès aux données sources, soit reconstruire une couche "zones de fraîcheur" à partir des jeux ouverts (espaces verts + fontaines + bâtiments climatisés cités dans les plans annuels).

---

## 4. Analyse — Mobilité et accessibilité aux zones de fraîcheur / espaces verts

C'est le point le plus directement utile pour cadrer votre projet, car il révèle à la fois **ce qui existe déjà** et **le vide que votre application peut combler**.

### Ce qui existe déjà

1. **Une étude d'accessibilité générale aux espaces verts** (AUAT, 2023) : en croisant OSM, les données de la Ville, IGN et un moteur de calcul d'itinéraires (OSRM), l'étude construit des **isochrones piétons** (0-5, 5-10, 10-15 min) autour de chaque espace vert de plus de 1000 m². Résultat notable : **97 % des Toulousains** seraient à 15 min de marche ou moins d'un espace vert. Mais l'étude révèle aussi un problème de **saturation en centre-ville** : les grands parcs centraux (Jardin Japonais, Jardin des Plantes, Prairie des Filtres) offrent une surface par habitant très faible dans leur zone de desserte (1,5 à 2,8 m²/habitant), bien inférieure à la moyenne métropolitaine (48 m²/hab.) ou même toulousaine (18 m²/hab.). **Autrement dit : être "proche" d'un espace vert ne garantit pas d'y avoir un accès de qualité si ce dernier est déjà surchargé.** C'est une nuance essentielle que votre application pourrait matérialiser.
2. **Un objectif politique, mais pas encore un système mesuré** : l'axe 7 du plan Cap 2050 fixe l'ambition d'**"un espace refuge climatique par quartier"**, mais rien dans les documents consultés ne montre une évaluation systématique de l'accessibilité *réelle* (à pied, à vélo, en transport) à ces refuges en période de canicule — c'est resté au stade d'objectif qualitatif.
3. **Des liens ponctuels mobilité ↔ chaleur, mais dispersés** :
   - Le **ticket "planète" à tarif réduit** les jours d'alerte rouge encourage un report vers les transports en commun plutôt que la voiture, mais ne dit rien sur la accessibilité différenciée par quartier.
   - Le **"Plan Tisséo frais"** (espace climatisé + fontaine à la station Jean-Jaurès, "brigade fraîcheur") cible les usagers *déjà dans* le réseau de transport plutôt que l'accès aux espaces verts.
   - Le **grenaillage des revêtements** (dont des pistes cyclables) réduit le stress thermique ressenti en se déplaçant à vélo, mais c'est un traitement de confort de la voirie, pas une politique de connexion aux zones fraîches.
   - Le PCAET mentionne un **schéma directeur piéton d'agglomération** (fiche action n°95) et un **Plan Vélo** ambitieux (674 km de réseau cyclable, 285 km de réseau vert, projet de Réseau Express Vélo à 14 axes), mais ces schémas sont pensés pour la mobilité quotidienne en général, pas spécifiquement pour l'accès aux îlots de fraîcheur en période de forte chaleur.

### Le vide identifié — l'angle pour votre projet

Aucune des sources consultées ne **croise explicitly** :
- l'intensité/la sévérité de l'îlot de chaleur (carte ICU, résolution 150 m) ;
- la localisation des espaces frais réels (parcs, fontaines, bâtiments climatisés, ombrières) ;
- **et** l'accessibilité effective par mobilité active ou collective (réseau piéton, cyclable, arrêts de transport, accès PMR) à ces espaces frais.

L'étude AUAT s'approche du sujet mais reste centrée sur l'accès aux *espaces verts* en général (pas spécifiquement les zones les plus fraîches en période de canicule, ni pondérée par la sévérité de l'ICU alentour). Le dispositif IADATA de Toulouse Métropole mesure très finement la chaleur, mais — d'après l'entretien Numérique360 — reconnaît lui-même que **"l'utilisation des données liées aux îlots de chaleur n'est pas encore suffisante en matière d'urbanisme"**, et rien n'indique qu'un module mobilité y soit intégré.

**C'est exactement l'espace que votre application peut occuper** : identifier les zones où l'on cumule (a) une forte intensité d'ICU et (b) une faible accessibilité piétonne/cyclable/PMR à un espace frais — les véritables "pièges à chaleur" de la métropole, plutôt que la seule chaleur ou le seul accès pris isolément.

---

## 5. Pistes pour l'étape 2 (à discuter ensemble)

Quelques questions à trancher avant de spécifier la solution :
- **Échelle et granularité** : travailler à la maille de 150 m (résolution native carte ICU) ou agréger par IRIS/quartier pour croiser avec les données socio-démographiques (personnes âgées, précarité, etc.) ?
- **Définition d'un "espace frais" accessible** : parcs > 1000 m² uniquement (méthode AUAT), ou élargir aux fontaines, cours Oasis, bâtiments climatisés, ombrières listés dans les plans annuels ?
- **Mode(s) de déplacement à modéliser** : marche seule, ou marche + vélo + transport en commun (avec temps d'attente réel via l'API Tisséo) ?
- **Donnée ICU** : utiliser la carte ouverte `carte-icu` telle quelle, ou reconstituer une estimation à partir des 30 séries de stations météo (plus de contrôle, mais plus de travail de modélisation) ?
- **Accès à carto.toulouse.fr** : à investiguer techniquement (inspection réseau du site) ou à contourner en reconstruisant une couche "zones de fraîcheur" maison.

Dites-moi comment vous souhaitez trancher ces points, et on pourra passer à la conception de la solution (étape 2).
