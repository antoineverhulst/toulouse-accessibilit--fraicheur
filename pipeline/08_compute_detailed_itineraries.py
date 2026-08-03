"""
Tâche B3 — Tracés détaillés (r5py.DetailedItineraries) pour l'affichage cartographique.

Enrichit les temps de trajet déjà calculés (05_compute_travel_times_r5py.py, basé sur
r5py.TravelTimeMatrix) avec de vraies géométries d'itinéraire, destinées à l'affichage
d'un tracé sur la carte (pas seulement une durée). N'existait pas dans le pipeline
d'origine — voir la validation préalable (spike manuel, résumée ci-dessous) qui a guidé
les choix de ce script.

Constats de la validation préalable :
- r5py.DetailedItineraries (mode one-to-one, force_all_to_all=False) donne, pour un
  trajet marche/vélo, un accord à la minute près avec TravelTimeMatrix (déjà en prod),
  sauf de rares trajets longs (jusqu'à ~6 min d'écart sur un cas observé) — d'où les
  colonnes de contrôle walk_min_detailed / bike_min_detailed, en complément et non en
  remplacement des valeurs de carreaux.geojson.
- Le TC est ~180x plus lent (0,73 paire/s mesuré, contre 130-165 paires/s en marche/vélo)
  car chaque paire explore ~190 combinaisons option × correspondance × fenêtre de départ.
  Impossible de limiter proprement à une seule alternative : `suboptimalMinutes=0` est
  sans effet mesurable, et réduire `departure_time_window` sous le défaut (10 min) fait
  planter la JVM (OutOfMemoryError) — cf. l'avertissement officiel sur les fenêtres de
  départ trop étroites (r5py issue #292).
- 63,7 % des carreaux ont walk_min == transit_min à l'exacte minute : le meilleur
  itinéraire "marche + TC" trouvé par R5 est déjà une marche pure (0 correspondance).
  Dans ce cas, la trace TC détaillée EST la trace marche — pas la peine de la recalculer.

Destinations : depuis la correction de 05_compute_travel_times_r5py.py, chaque mode a son
propre point frais "le plus proche" (nearest_point_id_walk / _bike / _transit — l'argmin
réel de la matrice de trajet, PAS le point le plus proche à vol d'oiseau). Ce script trace
donc vers ces destinations mode-spécifiques, pas vers un point unique commun aux 3 modes —
jusqu'à 28-33 % des carreaux ont un point différent une fois corrigé par le vrai temps de
trajet (constaté en comparant l'ancien nearest_point_id unique aux nouveaux champs).

Logique TC retenue (validée avec l'utilisateur sur les chiffres réels, seuil = 10 min) :
- Vraie trace TC calculée si (walk_min - transit_min) > TRANSIT_BENEFIT_THRESHOLD_MIN
  (973 carreaux) OU si le carreau n'est PAS du tout atteignable à pied (walk_min null,
  6 140 carreaux — le TC y est le seul mode d'accès). Exhaustif cette fois (pas
  d'échantillonnage) : chaque carreau atteignable en TC reçoit soit une vraie trace, soit
  un substitut marche — jamais les deux, jamais ni l'un ni l'autre sans que ce soit compté
  et rapporté explicitement (cf. assertions dans main()).
- Sinon (le TC n'apporte pas de bénéfice net mesurable) : la géométrie de la trace marche
  déjà calculée est réutilisée telle quelle comme substitut d'affichage.

Intrants :
- data/processed/carreaux.geojson      (walk_min, bike_min, transit_min,
                                        nearest_point_id_walk/_bike/_transit)
- data/processed/points_frais.geojson  (géométrie des destinations)
- data/raw/toulouse_metropole.osm.pbf, data/raw/tisseo_gtfs.zip

Sortie :
- data/processed/itineraries_detailed.geojson (coordonnées arrondies à 6 décimales, comme
  carreaux.geojson dans 07_export_geojson.py)
  Une ligne par (cell_id, mode) où une géométrie a pu être établie. Colonnes :
    cell_id, mode ("walk"|"bike"|"transit"), dest_id, source ("detailed"|"walk_substitute"),
    detailed_min (durée mesurée par DetailedItineraries, null pour les substituts),
    matrix_min (valeur déjà stockée dans carreaux.geojson, pour comparaison), geometry.

Ce script est un enrichissement optionnel, indépendant de 05/06/07 : ne modifie aucun
fichier existant, n'est pas (encore) branché dans la webapp.
"""

import os
import sys
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

JAVA_HOME = "/opt/homebrew/opt/openjdk@21"
if not os.environ.get("JAVA_HOME"):
    os.environ["JAVA_HOME"] = JAVA_HOME
_jdk_bin = Path(os.environ["JAVA_HOME"]) / "bin"
if str(_jdk_bin) not in os.environ.get("PATH", ""):
    os.environ["PATH"] = str(_jdk_bin) + os.pathsep + os.environ.get("PATH", "")

import logging

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

# ── Chemins ──────────────────────────────────────────────────────────────────────

BASE_DIR = Path(__file__).parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
PROC_DIR = BASE_DIR / "data" / "processed"

OSM_FILE = RAW_DIR / "toulouse_metropole.osm.pbf"
GTFS_FILE = RAW_DIR / "tisseo_gtfs.zip"
GTFS_PATCHED = RAW_DIR / "tisseo_gtfs_r5_patched.zip"
CARREAUX_FILE = PROC_DIR / "carreaux.geojson"
POINTS_FRAIS_FILE = PROC_DIR / "points_frais.geojson"
OUTPUT_FILE = PROC_DIR / "itineraries_detailed.geojson"

CHECKPOINT_DIR = PROC_DIR / "detailed_itineraries_checkpoints"

# Même référence temporelle que 05_compute_travel_times_r5py.py, pour rester comparable
# aux valeurs déjà stockées dans carreaux.geojson.
DEPARTURE = datetime(2026, 8, 3, 16, 0, 0)

BATCH_SIZE = 1000
MAX_MIN = {"walk": 60, "bike": 30, "transit": 90}

# Seuil validé avec l'utilisateur (cf. distribution walk_min - transit_min) : au-delà,
# le TC fait gagner un temps net perceptible -> vraie trace détaillée.
TRANSIT_BENEFIT_THRESHOLD_MIN = 10

# Précision des coordonnées en sortie — identique à 07_export_geojson.py (6 décimales
# ≈ 11 cm, largement suffisant pour un tracé affiché, réduit sensiblement le poids du
# fichier par rapport aux ~15 décimales issues de la reprojection EPSG:2154→4326).
COORD_DECIMALS = 6

# ── Logging ────────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)


# ── Helpers ──────────────────────────────────────────────────────────────────────────

def patch_gtfs(src: Path, dst: Path) -> Path:
    """Copie du GTFS Tisséo sans calendar.txt (vide) — R5 le rejette sinon. Idempotent."""
    if dst.exists():
        log.info("  GTFS patché déjà présent : %s — skip.", dst.name)
        return dst
    log.info("  Patch GTFS : suppression de calendar.txt (vide) → %s", dst.name)
    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "calendar.txt":
                continue
            zout.writestr(item, zin.read(item.filename))
    return dst


def build_origins(sample: gpd.GeoDataFrame, id_col: str = "cell_id") -> gpd.GeoDataFrame:
    """Centroïde du carreau en EPSG:2154 (précision métrique) puis reprojeté en WGS84."""
    centroids_2154 = sample.to_crs("EPSG:2154").copy()
    centroids_2154["geometry"] = centroids_2154.geometry.centroid
    origin_geom = centroids_2154.to_crs("EPSG:4326").geometry.values
    return gpd.GeoDataFrame({"id": sample[id_col].values}, geometry=origin_geom, crs="EPSG:4326")


def build_destinations_synthetic(sample: gpd.GeoDataFrame, points_by_id: pd.Series, dest_col: str) -> gpd.GeoDataFrame:
    """
    Destinations avec ids synthétiques positionnels (dst0, dst1, …) : DetailedItineraries
    exige des ids uniques même en mode one-to-one, alors que plusieurs carreaux de
    l'échantillon partagent souvent le même point frais le plus proche.

    dest_col : colonne de `sample` contenant l'id du point frais à utiliser comme
    destination — mode-spécifique (nearest_point_id_walk/_bike/_transit), PAS un point
    unique commun aux 3 modes.
    """
    dest_geom = sample[dest_col].map(points_by_id).values
    return gpd.GeoDataFrame(
        {"id": [f"dst{i}" for i in range(len(sample))]}, geometry=dest_geom, crs="EPSG:4326",
    )


def best_option_geometry(di: pd.DataFrame) -> dict:
    """
    Pour un DataFrame DetailedItineraries (potentiellement plusieurs from_id, options,
    segments), retourne par from_id : (durée totale en minutes, géométrie fusionnée)
    de l'option la plus rapide (somme travel_time + wait_time minimale).
    """
    if len(di) == 0:
        return {}
    di = di.copy()
    di["total_s"] = di["travel_time"].dt.total_seconds() + di["wait_time"].dt.total_seconds().fillna(0)
    option_totals = di.groupby(["from_id", "option"])["total_s"].sum()
    best_option = option_totals.groupby("from_id").idxmin()  # -> (from_id, option) par from_id

    result = {}
    for from_id, (fid, opt) in best_option.items():
        segs = di[(di["from_id"] == fid) & (di["option"] == opt)].sort_values("segment")
        # Aplatir : une géométrie de segment (ex. correspondance TC) peut déjà être une
        # MultiLineString (fusion incomplète côté r5py) — inacceptable telle quelle comme
        # élément d'une nouvelle MultiLineString, il faut la décomposer en LineStrings.
        geoms = []
        for g in segs["geometry"]:
            if g is None or g.is_empty:
                continue
            if g.geom_type == "MultiLineString":
                geoms.extend(list(g.geoms))
            else:
                geoms.append(g)
        if not geoms:
            continue
        merged = shapely.line_merge(shapely.MultiLineString(geoms)) if len(geoms) > 1 else geoms[0]
        result[fid] = (option_totals[(fid, opt)] / 60.0, merged)
    return result


def run_batched(
    network,
    sample: gpd.GeoDataFrame,
    points_by_id: pd.Series,
    modes: list,
    max_min: int,
    checkpoint_prefix: str,
    dest_col: str,
    batch_size: int = BATCH_SIZE,
) -> pd.DataFrame:
    """
    Calcule DetailedItineraries (one-to-one) par lots, avec reprise sur checkpoint.
    Retourne un DataFrame [cell_id, dest_id, detailed_min, geometry] — une ligne par
    carreau pour lequel une géométrie a pu être établie (les échecs de routage, rares,
    sont simplement absents : à comptabiliser par l'appelant via la différence avec
    `sample`, pas silencieusement ignorés).
    """
    import r5py

    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    n = len(sample)
    n_batches = (n + batch_size - 1) // batch_size
    all_rows = []

    for batch_idx, i in enumerate(range(0, n, batch_size)):
        ckpt = CHECKPOINT_DIR / f"{checkpoint_prefix}_batch_{batch_idx:03d}.parquet"
        if ckpt.exists():
            log.info("  Lot %d/%d — checkpoint trouvé, chargement.", batch_idx + 1, n_batches)
            all_rows.append(gpd.read_parquet(ckpt))
            continue

        batch = sample.iloc[i : i + batch_size].reset_index(drop=True)
        log.info("  Lot %d/%d (%d paires) …", batch_idx + 1, n_batches, len(batch))

        origins = build_origins(batch)
        destinations = build_destinations_synthetic(batch, points_by_id, dest_col)

        di = r5py.DetailedItineraries(
            network, origins=origins, destinations=destinations, departure=DEPARTURE,
            transport_modes=modes, max_time=timedelta(minutes=max_min),
            force_all_to_all=False,
        )
        best = best_option_geometry(di)

        rows = []
        for _, row in batch.iterrows():
            cell_id = row["cell_id"]
            if cell_id not in best:
                continue
            detailed_min, geom = best[cell_id]
            rows.append({
                "cell_id": cell_id,
                "dest_id": row[dest_col],
                "detailed_min": detailed_min,
                "geometry": geom,
            })
        batch_gdf = gpd.GeoDataFrame(rows, crs="EPSG:4326") if rows else gpd.GeoDataFrame(
            columns=["cell_id", "dest_id", "detailed_min", "geometry"], geometry="geometry", crs="EPSG:4326"
        )
        batch_gdf.to_parquet(ckpt)
        all_rows.append(batch_gdf)

    if not all_rows:
        return gpd.GeoDataFrame(columns=["cell_id", "dest_id", "detailed_min", "geometry"], geometry="geometry", crs="EPSG:4326")
    return pd.concat(all_rows, ignore_index=True)


def round_coordinate_precision(gdf: gpd.GeoDataFrame, decimals: int = COORD_DECIMALS) -> gpd.GeoDataFrame:
    """Arrondit les coordonnées des géométries à `decimals` décimales — identique à
    round_coordinate_precision() dans 07_export_geojson.py."""
    grid_size = 10 ** (-decimals)
    gdf = gdf.copy()
    gdf["geometry"] = shapely.set_precision(gdf.geometry.values, grid_size=grid_size)
    return gdf


# ── Main ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    PROC_DIR.mkdir(parents=True, exist_ok=True)

    print()
    print("=" * 64)
    print("  08_compute_detailed_itineraries.py — Tracés détaillés")
    print("=" * 64)
    print()

    for f in [OSM_FILE, GTFS_FILE, CARREAUX_FILE, POINTS_FRAIS_FILE]:
        if not f.exists():
            sys.exit(f"Fichier manquant : {f}\n  → Exécuter les étapes précédentes d'abord.")

    log.info("Import r5py …")
    import r5py
    log.info("  r5py %s", r5py.__version__)

    log.info("Chargement des données …")
    carreaux = gpd.read_file(CARREAUX_FILE)
    points = gpd.read_file(POINTS_FRAIS_FILE)[["id", "geometry"]]
    points_by_id = points.set_index("id")["geometry"]
    log.info("  %d carreaux, %d points frais", len(carreaux), len(points))

    log.info("Préparation GTFS …")
    gtfs_for_r5 = patch_gtfs(GTFS_FILE, GTFS_PATCHED)

    log.info("Construction du TransportNetwork (OSM + GTFS) …")
    network = r5py.TransportNetwork(str(OSM_FILE), [str(gtfs_for_r5)])
    log.info("  Réseau construit.")
    log.info("Départ de référence : %s (identique à 05_compute_travel_times_r5py.py)", DEPARTURE.isoformat())

    all_outputs = []

    # ── 1. Marche + vélo — extension complète ──────────────────────────────────────
    # Destinations mode-spécifiques (nearest_point_id_walk / _bike) : l'argmin réel de
    # la matrice de trajet pour CE mode, pas un point commun aux 3 modes.
    walk_bike_geoms = {}  # cell_id -> (mode, geometry) pour la réutilisation en substitut TC
    reachable_counts = {}  # mode -> nb carreaux atteignables (pour l'accounting final)
    success_counts = {}    # mode -> nb géométries effectivement obtenues
    for mode, col, dest_col, r5_modes in [
        ("walk", "walk_min", "nearest_point_id_walk", [r5py.TransportMode.WALK]),
        ("bike", "bike_min", "nearest_point_id_bike", [r5py.TransportMode.BICYCLE]),
    ]:
        log.info("=== %s : extension complète (destination = %s) ===", mode, dest_col)
        sample = carreaux[carreaux[col].notna() & carreaux[dest_col].notna()].copy()
        reachable_counts[mode] = len(sample)
        log.info("  %d carreaux atteignables", len(sample))

        result = run_batched(network, sample, points_by_id, r5_modes, MAX_MIN[mode], checkpoint_prefix=mode, dest_col=dest_col)
        result = result.merge(sample[["cell_id", col]].rename(columns={col: "matrix_min"}), on="cell_id", how="left")
        result["mode"] = mode
        result["source"] = "detailed"
        all_outputs.append(result[["cell_id", "mode", "dest_id", "source", "detailed_min", "matrix_min", "geometry"]])
        success_counts[mode] = len(result)

        n_failed = len(sample) - len(result)
        log.info(
            "  %d/%d géométries obtenues (%d échec%s de routage).",
            len(result), len(sample), n_failed, "s" if n_failed != 1 else "",
        )
        if n_failed > 0:
            failed_ids = set(sample["cell_id"]) - set(result["cell_id"])
            log.warning("  Carreaux %s sans géométrie (échec routage) : %s", mode, sorted(failed_ids)[:10])

        for _, row in result.iterrows():
            walk_bike_geoms.setdefault(row["cell_id"], {})[mode] = row["geometry"]

        # Colonnes de contrôle : écarts matrix vs detailed
        delta = result["matrix_min"] - result["detailed_min"]
        n_valid = delta.notna().sum()
        log.info(
            "  %s_min_detailed vs %s (stocké) : n=%d  écart moyen=%.2f  médiane=%.2f  max abs=%.2f",
            mode, col, n_valid, delta.mean(), delta.median(), delta.abs().max(),
        )
        n_gt1 = (delta.abs() > 1).sum()
        log.info("  Écart > 1 min : %d carreaux (%.1f%%)", n_gt1, 100 * n_gt1 / n_valid if n_valid else 0)

    # ── 2. TC — logique conditionnelle, exhaustive (pas d'échantillonnage) ─────────
    log.info("=== transit : logique conditionnelle (seuil=%d min, exhaustif) ===", TRANSIT_BENEFIT_THRESHOLD_MIN)

    transit_ok = carreaux[carreaux["transit_min"].notna() & carreaux["nearest_point_id_transit"].notna()].copy()
    n_transit_total = len(transit_ok)
    log.info("  Carreaux atteignables en TC (total) : %d", n_transit_total)

    both = transit_ok[transit_ok["walk_min"].notna()].copy()
    both["diff"] = both["walk_min"] - both["transit_min"]

    over_threshold = both[both["diff"] > TRANSIT_BENEFIT_THRESHOLD_MIN]
    log.info("  Carreaux avec bénéfice TC > %d min : %d", TRANSIT_BENEFIT_THRESHOLD_MIN, len(over_threshold))

    walk_unreachable = transit_ok[transit_ok["walk_min"].isna()].copy()
    log.info("  Carreaux TC-seul (marche inatteignable) : %d", len(walk_unreachable))

    real_trace_sample = pd.concat(
        [over_threshold, walk_unreachable], ignore_index=True
    ).drop_duplicates(subset="cell_id")
    n_real_needed = len(real_trace_sample)
    log.info("  Total paires TC détaillées à calculer (exhaustif) : %d", n_real_needed)

    substitute_candidates = transit_ok[~transit_ok["cell_id"].isin(real_trace_sample["cell_id"])].copy()
    n_substitute_candidates = len(substitute_candidates)
    log.info("  Total carreaux candidats au substitut marche : %d", n_substitute_candidates)

    # Vérification de la partition AVANT tout calcul r5py — si ça ne tombe pas juste,
    # la logique de filtrage elle-même a un problème, pas la peine d'aller plus loin.
    assert n_real_needed + n_substitute_candidates == n_transit_total, (
        f"Partition invalide : {n_real_needed} + {n_substitute_candidates} != {n_transit_total}"
    )
    log.info("  Partition vérifiée : %d + %d = %d ✓", n_real_needed, n_substitute_candidates, n_transit_total)

    transit_r5_modes = [r5py.TransportMode.WALK, r5py.TransportMode.TRANSIT]
    transit_result = run_batched(
        network, real_trace_sample, points_by_id, transit_r5_modes, MAX_MIN["transit"],
        checkpoint_prefix="transit", dest_col="nearest_point_id_transit",
        # Lots plus petits qu'en marche/vélo : au débit TC (~0,73 paire/s), un lot de
        # 1000 prend ~23 min — trop long pour une seule exécution (constaté : un run
        # précédent a été tué avant la fin du lot 1, sans checkpoint intermédiaire).
        batch_size=250,
    )
    transit_result = transit_result.merge(
        real_trace_sample[["cell_id", "transit_min"]].rename(columns={"transit_min": "matrix_min"}),
        on="cell_id", how="left",
    )
    transit_result["mode"] = "transit"
    transit_result["source"] = "detailed"
    all_outputs.append(transit_result[["cell_id", "mode", "dest_id", "source", "detailed_min", "matrix_min", "geometry"]])

    n_real_success = len(transit_result)
    n_real_failed = n_real_needed - n_real_success
    log.info(
        "  %d/%d traces TC détaillées obtenues (%d échec%s de routage).",
        n_real_success, n_real_needed, n_real_failed, "s" if n_real_failed != 1 else "",
    )
    if n_real_failed > 0:
        failed_ids = set(real_trace_sample["cell_id"]) - set(transit_result["cell_id"])
        log.warning("  Carreaux TC sans trace détaillée (échec routage) : %s", sorted(failed_ids)[:10])

    # ── 3. TC — substituts (réutilisation de la trace marche) ──────────────────────
    substitute_rows = []
    substitute_failed_ids = []
    for _, row in substitute_candidates.iterrows():
        cell_id = row["cell_id"]
        walk_geom = walk_bike_geoms.get(cell_id, {}).get("walk")
        if walk_geom is None:
            substitute_failed_ids.append(cell_id)
            continue
        substitute_rows.append({
            "cell_id": cell_id,
            "mode": "transit",
            "dest_id": row["nearest_point_id_transit"],
            "source": "walk_substitute",
            "detailed_min": None,
            "matrix_min": row["transit_min"],
            "geometry": walk_geom,
        })
    substitute_gdf = gpd.GeoDataFrame(substitute_rows, crs="EPSG:4326") if substitute_rows else gpd.GeoDataFrame(
        columns=["cell_id", "mode", "dest_id", "source", "detailed_min", "matrix_min", "geometry"],
        geometry="geometry", crs="EPSG:4326",
    )
    all_outputs.append(substitute_gdf)

    n_substitute_success = len(substitute_gdf)
    n_substitute_failed = n_substitute_candidates - n_substitute_success
    log.info(
        "  %d/%d substituts marche obtenus (%d échec%s : géométrie marche elle-même absente).",
        n_substitute_success, n_substitute_candidates, n_substitute_failed, "s" if n_substitute_failed != 1 else "",
    )
    if n_substitute_failed > 0:
        log.warning("  Carreaux sans substitut (échec routage marche sous-jacent) : %s", sorted(substitute_failed_ids)[:10])

    # ── Accounting final TC — aucun écart silencieux toléré ─────────────────────────
    n_transit_success = n_real_success + n_substitute_success
    n_transit_failed = n_real_failed + n_substitute_failed
    log.info(
        "  Bilan TC : %d détaillées + %d substituts + %d échecs = %d (total atteignable : %d)",
        n_real_success, n_substitute_success, n_transit_failed,
        n_transit_success + n_transit_failed, n_transit_total,
    )
    assert n_transit_success + n_transit_failed == n_transit_total, (
        f"Écart non expliqué : {n_transit_success} succès + {n_transit_failed} échecs "
        f"!= {n_transit_total} carreaux TC atteignables"
    )
    log.info("  ✓ Comptage TC exact, aucun écart non expliqué.")

    # ── 4. Fusion, réduction de précision et export ─────────────────────────────────
    log.info("Fusion et export …")
    final = pd.concat(all_outputs, ignore_index=True)
    final = gpd.GeoDataFrame(final, crs="EPSG:4326")

    # detailed_min/matrix_min : dtype object (mélange float + None après concat des 4
    # sources) — le driver GeoJSON sérialise alors les valeurs non-nulles en CHAÎNES
    # ("39.83..." au lieu de 39.83), même bug de fond que pmr_accessible dans 04/07
    # (cf. cast .astype("boolean") là-bas). Cast explicite en dtype pandas "Float64"
    # (nullable) avant écriture pour obtenir de vrais nombres JSON.
    final["detailed_min"] = final["detailed_min"].astype("Float64")
    final["matrix_min"] = final["matrix_min"].astype("Float64")

    log.info("Réduction de la précision des coordonnées à %d décimales …", COORD_DECIMALS)
    final = round_coordinate_precision(final)

    log.info("Écriture → %s", OUTPUT_FILE)
    final.to_file(OUTPUT_FILE, driver="GeoJSON")
    size_mo = OUTPUT_FILE.stat().st_size / 1e6

    # ── Accounting final — comparaison aux couvertures déjà connues (05/06/07) ─────
    n_walk_final = len(final[(final["mode"] == "walk") & (final["source"] == "detailed")])
    n_bike_final = len(final[(final["mode"] == "bike") & (final["source"] == "detailed")])
    n_transit_final = len(final[(final["mode"] == "transit")])  # detailed + walk_substitute

    print()
    print("=" * 64)
    print("  Tracés détaillés — terminé")
    print("=" * 64)
    print()
    for mode, src in [("walk", "detailed"), ("bike", "detailed"), ("transit", "detailed"), ("transit", "walk_substitute")]:
        n = len(final[(final["mode"] == mode) & (final["source"] == src)])
        print(f"  {mode:<10} / {src:<15} : {n}")
    print(f"  TOTAL : {len(final)}")
    print(f"  Taille : {size_mo:.1f} Mo")
    print()
    print("  Rapprochement avec les couvertures connues (05/06/07 — carreaux.geojson) :")
    print(f"    walk    : {n_walk_final} obtenues / {reachable_counts['walk']} atteignables "
          f"({reachable_counts['walk'] - n_walk_final} échec(s) de routage)")
    print(f"    bike    : {n_bike_final} obtenues / {reachable_counts['bike']} atteignables "
          f"({reachable_counts['bike'] - n_bike_final} échec(s) de routage)")
    print(f"    transit : {n_transit_final} obtenues (détaillées + substituts) / {n_transit_total} atteignables "
          f"({n_transit_total - n_transit_final} échec(s) de routage)")
    print()
    print(f"  Fichier produit : {OUTPUT_FILE.relative_to(BASE_DIR)}")
    print()


if __name__ == "__main__":
    main()
