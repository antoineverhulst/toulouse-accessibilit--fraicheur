# Étape 3 — Spécifications de développement & guide Claude Code

*Suite de `etape1_collecte.md` et `etape2_specs_techniques.md`. La maquette d'interface (dossier
`webapp-mockup/`) a été validée avec l'utilisateur et sert de référence UX pour l'application
finale.*

---

## 1. Découpage du travail en tâches

### A — Pipeline de données (Python)

| # | Tâche | Entrées | Sorties | Fichier |
|---|---|---|---|---|
| A1 | Ingestion des jeux open data (lieux rafraîchis, fontaines, espaces verts, accessibilité PMR, réseau cyclable, carte ICU, GTFS Tisséo) | URLs des portails | Fichiers bruts dans `data/raw/` | `pipeline/01_ingest_datasets.py` |
| A2 | Ingestion population Filosofi INSEE (carreaux 200 m) | Fichier carroyé INSEE | GeoDataFrame carreaux + variables retenues | `pipeline/02_ingest_population_filosofi.py` |
| A3 | Extraction d'un extrait OSM (PBF) sur Toulouse Métropole | Geofabrik/BBBike | `data/raw/toulouse.osm.pbf` | `pipeline/03_extract_osm.py` |
| A4 | Réconciliation grille : carte ICU (150 m) → grille INSEE (200 m) | Carte ICU + carreaux INSEE | Carreaux enrichis d'`exposition` | `pipeline/04_reconcile_grid.py` |
| A5 | Calcul des matrices de temps de trajet réel (r5py, 3 modes) | OSM + GTFS + carreaux + points frais | Temps de trajet par carreau et par mode | `pipeline/05_compute_travel_times_r5py.py` |
| A6 | Calcul des indicateurs finaux (vulnérabilité, etc.) | Sorties A2/A4/A5 | Carreaux complets | `pipeline/06_compute_indices.py` |
| A7 | Export GeoJSON final | Sortie A6 | `data/processed/carreaux.geojson` + `points_frais.geojson` | `pipeline/07_export_geojson.py` |
| A8 | Contrôle qualité visuel | Fichiers exportés | Vérification QGIS (pas de script) | — |

### B — Application web

| # | Tâche | Description |
|---|---|---|
| B1 | Porter la maquette vers les vraies données : remplacer la génération aléatoire par un chargement de `carreaux.geojson` + `points_frais.geojson`, en respectant `docs/schema_geojson.md` |
| B2 | Vérifier les performances sur le volume réel de carreaux (Toulouse Métropole ≈ plusieurs milliers de carreaux 200 m) ; simplifier/segmenter si besoin |
| B3 | Ajustements UX résiduels une fois les vraies données visibles (les vrais écarts de valeurs peuvent révéler des choix de légende/échelle à retoucher) |
| B4 | Déploiement (hébergement statique — GitHub Pages, Netlify, ou autre selon préférence) |

---

## 2. Ordre conseillé d'exécution

1. **A1 + A2** en premier : ingestion, risque technique faible, permet de valider tôt que toutes
   les sources sont bien accessibles (en particulier vérifier si `aménagements-cyclables` a
   remplacé `reseau-cyclable-et-vert`, et confirmer combien d'instantanés `carte-icu` existent
   réellement via l'API).
2. **A3 + A5, en mode « spike » d'abord** : c'est la brique la plus risquée (r5py). Tester sur un
   micro-extrait avant de lancer le calcul complet, pour ne pas découvrir un problème
   d'environnement après une heure de calcul sur toute la métropole.
3. **A4, A6, A7** : une fois A2 et A5 disponibles, l'essentiel est de l'assemblage.
4. **B1 peut démarrer en parallèle dès que le schéma (`schema_geojson.md`) est stable** — même
   avant que le pipeline soit terminé, en pointant temporairement B1 vers un petit GeoJSON
   d'exemple fait à la main (2-3 carreaux), pour ne pas être bloqué par la disponibilité du
   pipeline complet.
5. **A8, B2, B3, B4** en dernier, une fois les deux côtés connectés.

---

## 3. Comment utiliser Claude Code pour ce projet

### Installation

Claude Code s'utilise dans un terminal. Selon votre système :

```bash
# macOS / Linux / WSL
curl -fsSL https://claude.ai/install.sh | bash
```

```powershell
# Windows PowerShell
irm https://claude.ai/install.ps1 | iex
```

Vérifiez ensuite l'installation :

```bash
claude --version
```

### Démarrage

Ouvrez un terminal **à la racine de ce projet** (là où se trouve `CLAUDE.md`) puis lancez :

```bash
cd chemin/vers/toulouse-fraiche
claude
```

Au premier lancement, on vous demandera de vous connecter (compte Claude Pro/Max/Team/Enterprise,
ou un compte Console avec crédits API). Une fois connecté, Claude Code lit automatiquement le
`CLAUDE.md` du dossier — inutile de lui réexpliquer le contexte du projet à chaque session.

### Workflow recommandé

- **Une tâche = une session** (ou au minimum un `/clear` entre deux tâches distinctes), pour éviter
  que le contexte d'une tâche pollue la suivante.
- Pour les tâches à risque (A5 en particulier), demandez d'abord un **plan** avant de laisser Claude
  Code toucher au code : appuyez sur `Shift+Tab` pour passer en mode *plan*, ou demandez
  explicitement « propose-moi un plan avant de coder ».
- Validez chaque tâche (relire le diff proposé, lancer les tests) avant de passer à la suivante, et
  committez avec un message clair — Claude Code peut le faire pour vous sur demande.
- Si une session dérive ou que le contexte devient confus, `/clear` et redémarrez avec un prompt
  ciblé sur la tâche suivante : le `CLAUDE.md` retransmettra le contexte général.

### Prompts prêts à l'emploi, par tâche

**A1 — Ingestion open data**
> Implémente `pipeline/01_ingest_datasets.py` selon le docstring déjà présent dans le fichier.
> Vérifie d'abord par un test manuel (`curl` ou requête Python) si un jeu `aménagements-cyclables`
> existe sur data.toulouse-metropole.fr avant de te rabattre sur `reseau-cyclable-et-vert`. Idem,
> vérifie via l'API du dataset `carte-icu` s'il n'existe qu'un seul enregistrement ou plusieurs
> (le point est documenté comme incertain dans `docs/etape2_specs_techniques.md`).

**A2 — Population Filosofi**
> Implémente `pipeline/02_ingest_population_filosofi.py`. Télécharge le fichier carroyé INSEE le
> plus récent depuis la page indiquée dans le docstring, filtre sur l'emprise de Toulouse
> Métropole, et ne garde que les colonnes listées. Documente en commentaire le millésime utilisé.

**A3 + A5 — r5py (à faire ensemble, en mode spike d'abord)**
> Avant de coder quoi que ce soit, propose-moi un plan pour valider que r5py fonctionne dans cet
> environnement : vérifier la présence d'un JDK 11+, installer r5py, télécharger un tout petit
> extrait OSM (juste l'hyper-centre de Toulouse) et calculer un temps de trajet à pied entre deux
> points, à titre de test. Une fois ce test validé avec moi, on passera à l'extrait complet de la
> métropole et au calcul des vraies matrices (`pipeline/03_extract_osm.py` et
> `pipeline/05_compute_travel_times_r5py.py`).

**A4 — Réconciliation de grille**
> Implémente `pipeline/04_reconcile_grid.py` avec une interpolation surfacique pondérée
> (`geopandas.overlay` + moyenne pondérée par aire d'intersection), comme décrit dans le docstring
> et dans `docs/etape2_specs_techniques.md` §2. Ajoute un petit test avec 2-3 carreaux fictifs
> pour vérifier que la pondération est correcte avant de l'appliquer à toute la métropole.

**A6 + A7 — Indicateurs et export**
> Implémente `pipeline/06_compute_indices.py` puis `pipeline/07_export_geojson.py`. Respecte
> strictement le schéma dans `docs/schema_geojson.md`. Ajoute une vérification automatique
> (assert) que toutes les propriétés attendues sont présentes avant l'écriture des fichiers.

**B1 — Portage de la maquette vers les vraies données**
> Prends `webapp-mockup/index.html` comme référence UX (déjà validée) et construis
> `webapp/index.html` en remplaçant la génération aléatoire de carreaux et de points frais par un
> chargement de `data/processed/carreaux.geojson` et `points_frais.geojson`, conformément à
> `docs/schema_geojson.md`. Garde exactement les mêmes interactions (curseurs de pondération, mise
> en évidence du point frais le plus proche, KPI de population isolée, disposition de l'interface)
> — seule la source des données change.

**B2/B3 — Ajustements après connexion des vraies données**
> Charge `webapp/index.html` avec les vraies données et dis-moi si tu observes des problèmes de
> performance (nombre de carreaux, taille du fichier) ou des choix de légende à ajuster maintenant
> qu'on voit les vraies valeurs plutôt que les valeurs fictives de la maquette.

### Conseils généraux

- Soyez aussi précis que possible dans vos demandes (« corrige le bug où... » plutôt que « corrige
  le bug ») — Claude Code creuse mais un contexte précis évite les allers-retours.
- Pour les tâches complexes, découpez en étapes numérotées dans votre prompt plutôt que de tout
  demander d'un coup.
- Laissez Claude Code explorer le projet avant de coder (« analyse le schéma de données » avant
  « implémente l'export ») — il lit les fichiers du dépôt à la demande, inutile de lui coller le
  contenu des fichiers dans le prompt.
- `docs/schema_geojson.md` est le document le plus important à garder synchronisé : toute
  modification du schéma doit être répercutée des deux côtés (pipeline ET appli web) dans la même
  session, pour éviter que les deux dérivent chacun de leur côté.

---

## 4. Rappel des limites déjà documentées (à ne pas perdre en cours de route)

- Un seul instantané ICU public identifié (nuit, juin 2024) — pipeline paramétrable par date, mais
  un seul scénario disponible pour l'instant.
- GTFS Tisséo et réseau piéton/cyclable utilisés sont ceux d'aujourd'hui, pas ceux de juin 2024 —
  à traiter comme un scénario de référence, à documenter clairement dans le README final destiné
  aux utilisateurs de l'application.
- `reseau-cyclable-et-vert` déprécié (désactivation prévue septembre 2026) — vérifier
  `aménagements-cyclables` en premier.
- Ombrières, cours Oasis, bases de loisirs non intégrées (pas de dataset ouvert) — V2 éventuelle.
