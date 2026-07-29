"""
Tâche A5 — Calcul des temps de trajet réels avec r5py (marche, vélo, marche+TC).

Intrants :
- data/raw/toulouse_metropole.osm.pbf     (réseau piéton + vélo, tâche A3)
- data/raw/tisseo_gtfs.zip                (transport en commun, tâche A1)
- data/processed/carreaux_base.gpkg       (origines : centroïdes des carreaux, tâche A4)
- data/processed/points_frais.geojson     (destinations : lieux frais, tâche A4)

Sorties :
- data/processed/travel_times.parquet     (cell_id, walk_min, bike_min, transit_min,
                                           nearest_point_id, nearest_point_dist_m)

Stratégie mémoire : les matrices origines × destinations (~27k × 4.7k = ~129M paires)
sont calculées par lots de BATCH_SIZE origines pour éviter les pics mémoire.

Heure de départ de référence : prochain lundi à 16h00 (weekday typique, GTFS actuel).
Le GTFS téléchargé n'est pas celui de juin 2024 — cf. docs/etape2_specs_techniques.md §7.
"""

# ── JAVA_HOME doit être défini AVANT tout import r5py / JPype ──────────────────
import os
import sys
from pathlib import Path

JAVA_HOME = "/opt/homebrew/opt/openjdk@21"
if not os.environ.get("JAVA_HOME"):
    os.environ["JAVA_HOME"] = JAVA_HOME

_jdk_bin = Path(os.environ["JAVA_HOME"]) / "bin"
if str(_jdk_bin) not in os.environ.get("PATH", ""):
    os.environ["PATH"] = str(_jdk_bin) + os.pathsep + os.environ.get("PATH", "")

# ── Imports standard ───────────────────────────────────────────────────────────

import logging
import zipfile
from datetime import datetime, timedelta

import geopandas as gpd
import pandas as pd

# ── Configuration ──────────────────────────────────────────────────────────────

BASE_DIR  = Path(__file__).parent.parent
RAW_DIR   = BASE_DIR / "data" / "raw"
PROC_DIR  = BASE_DIR / "data" / "processed"

OSM_FILE         = RAW_DIR  / "toulouse_metropole.osm.pbf"
GTFS_FILE        = RAW_DIR  / "tisseo_gtfs.zip"
GTFS_PATCHED     = RAW_DIR  / "tisseo_gtfs_r5_patched.zip"  # calendar.txt vide retiré
CARREAUX_FILE    = PROC_DIR / "carreaux_base.gpkg"
POINTS_FRAIS_FILE = PROC_DIR / "points_frais.geojson"
OUTPUT_FILE      = PROC_DIR / "travel_times.parquet"

# Taille de lot d'origines (contrôle mémoire : 1 000 × 4 665 ≈ 4,7 M paires par lot)
BATCH_SIZE = 1000

# Temps de trajet maximum par mode (paires dépassant ces limites → NaN)
MAX_WALK_MIN    = 60
MAX_BIKE_MIN    = 30
MAX_TRANSIT_MIN = 90

# Répertoire de checkpoints — un fichier parquet par lot, pour reprendre en cas d'interruption
CHECKPOINT_DIR  = PROC_DIR / "travel_times_checkpoints"

# ── Logging ────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)


# ── Helpers ────────────────────────────────────────────────────────────────────

def patch_gtfs(src: Path, dst: Path) -> Path:
    """
    Crée une copie patchée du GTFS Tisséo sans le fichier calendar.txt vide.
    R5 (le moteur de routage de r5py) rejette les fichiers GTFS présents mais sans données.
    Le feed Tisséo utilise exclusivement calendar_dates.txt — calendar.txt est superflu.
    Skip si dst existe déjà (idempotent).
    """
    if dst.exists():
        log.info("  GTFS patché déjà présent : %s — skip.", dst.name)
        return dst

    log.info("  Patch GTFS : suppression de calendar.txt (vide) → %s", dst.name)
    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "calendar.txt":
                log.info("    Exclu : calendar.txt (%d octets — entête seule)", item.file_size)
                continue
            zout.writestr(item, zin.read(item.filename))
    log.info("  → %s créé (%.1f Mo)", dst.name, dst.stat().st_size / 1e6)
    return dst


def next_monday_16h() -> datetime:
    """Prochain lundi à 16h00 — référence temporelle weekday pour le calcul r5py."""
    today = datetime.now()
    days_ahead = (7 - today.weekday()) % 7 or 7  # au moins 1 jour dans le futur
    return datetime(today.year, today.month, today.day, 16, 0, 0) + timedelta(days=days_ahead)


def compute_min_times(
    network,
    origins_batch: gpd.GeoDataFrame,
    destinations: gpd.GeoDataFrame,
    modes: list,
    max_min: int,
    departure: datetime,
) -> pd.Series:
    """
    Calcule la matrice de temps de trajet pour un lot d'origines et retourne
    le temps minimum vers n'importe quelle destination, indexé par from_id (= cell_id).
    Les paires inatteignables ou dépassant max_min sont NaN.
    """
    import r5py  # importé après JAVA_HOME pour éviter les problèmes JPype

    ttm = r5py.TravelTimeMatrix(
        network,
        origins=origins_batch,
        destinations=destinations,
        departure=departure,
        transport_modes=modes,
        max_time=timedelta(minutes=max_min),
    )
    return ttm.groupby("from_id")["travel_time"].min()


# ── Main ───────────────────────────────────────────────────────────────────────

def main() -> None:
    PROC_DIR.mkdir(parents=True, exist_ok=True)

    # ── Vérifications préalables ───────────────────────────────────────────────
    for f in [OSM_FILE, GTFS_FILE, CARREAUX_FILE, POINTS_FRAIS_FILE]:
        if not f.exists():
            sys.exit(f"Fichier manquant : {f}\n  → Exécuter les étapes précédentes d'abord.")

    # ── Import r5py (après JAVA_HOME) ─────────────────────────────────────────
    log.info("Import r5py …")
    try:
        import r5py
    except Exception as exc:
        sys.exit(f"Impossible d'importer r5py : {exc}\n  → Vérifier JDK et installation r5py.")
    log.info("  r5py %s", r5py.__version__)

    # ── Chargement des données ─────────────────────────────────────────────────
    log.info("Chargement carreaux_base.gpkg …")
    carreaux = gpd.read_file(CARREAUX_FILE)  # EPSG:2154
    log.info("  %d carreaux (EPSG:2154)", len(carreaux))

    # Centroïdes en EPSG:2154 (pour le calcul de distance à vol d'oiseau)
    centroids_2154 = carreaux[["cell_id", "geometry"]].copy()
    centroids_2154.geometry = carreaux.geometry.centroid

    # Origines pour r5py (WGS84, colonne obligatoirement nommée 'id')
    origins_r5py = centroids_2154.to_crs("EPSG:4326").rename(columns={"cell_id": "id"})

    log.info("Chargement points_frais.geojson …")
    points_frais = gpd.read_file(POINTS_FRAIS_FILE)[["id", "geometry"]]
    # r5py exige des géométries Point simples — normaliser MultiPoint éventuels
    if not (points_frais.geometry.geom_type == "Point").all():
        n_multi = (points_frais.geometry.geom_type != "Point").sum()
        log.info("  %d géométries non-Point → conversion via centroid", n_multi)
        points_frais = points_frais.copy()
        points_frais.geometry = points_frais.geometry.centroid
    destinations = points_frais.to_crs("EPSG:4326")
    log.info("  %d destinations (%s)", len(destinations), destinations["id"].str.split("_").str[0].value_counts().to_dict())

    # ── Crow-flies : point frais le plus proche à vol d'oiseau ────────────────
    log.info("Calcul du point frais le plus proche (vol d'oiseau, EPSG:2154) …")
    dest_2154 = points_frais.to_crs("EPSG:2154").rename(columns={"id": "nearest_point_id"})

    nearest = gpd.sjoin_nearest(
        centroids_2154,
        dest_2154[["nearest_point_id", "geometry"]],
        how="left",
        distance_col="nearest_point_dist_m",
    ).drop_duplicates(subset="cell_id", keep="first")

    crow_flies = nearest.set_index("cell_id")[["nearest_point_id", "nearest_point_dist_m"]]
    log.info(
        "  Distance à vol d'oiseau — médiane : %.0f m / max : %.0f m",
        crow_flies["nearest_point_dist_m"].median(),
        crow_flies["nearest_point_dist_m"].max(),
    )

    # ── Construction du réseau de transport ───────────────────────────────────
    # Patch GTFS : calendar.txt vide fait planter R5
    log.info("Préparation GTFS …")
    gtfs_for_r5 = patch_gtfs(GTFS_FILE, GTFS_PATCHED)

    log.info("Construction du TransportNetwork (OSM + GTFS) …")
    log.info("  OSM  : %s (%.0f Mo)", OSM_FILE.name, OSM_FILE.stat().st_size / 1e6)
    log.info("  GTFS : %s (%.0f Mo)", gtfs_for_r5.name, gtfs_for_r5.stat().st_size / 1e6)

    network = r5py.TransportNetwork(str(OSM_FILE), [str(gtfs_for_r5)])
    log.info("  Réseau construit.")

    departure = next_monday_16h()
    log.info("Heure de départ de référence : %s", departure.isoformat())
    log.info("(Scénario de référence — GTFS actuel, pas reconstitution historique juin 2024)")

    # ── Calcul par lots ────────────────────────────────────────────────────────
    n = len(origins_r5py)
    n_batches = (n + BATCH_SIZE - 1) // BATCH_SIZE
    log.info(
        "Matrices de trajet : %d origines × %d destinations × 3 modes → %d lots",
        n, len(destinations), n_batches,
    )

    all_walk:    list[pd.Series] = []
    all_bike:    list[pd.Series] = []
    all_transit: list[pd.Series] = []

    modes_walk    = [r5py.TransportMode.WALK]
    modes_bike    = [r5py.TransportMode.BICYCLE]
    modes_transit = [r5py.TransportMode.WALK, r5py.TransportMode.TRANSIT]

    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)

    for batch_idx, i in enumerate(range(0, n, BATCH_SIZE)):
        batch = origins_r5py.iloc[i : i + BATCH_SIZE]
        end   = min(i + BATCH_SIZE, n) - 1

        # Checkpoint : reprendre depuis le disque si ce lot a déjà été calculé
        ckpt = CHECKPOINT_DIR / f"batch_{batch_idx:03d}.parquet"
        if ckpt.exists():
            log.info("  Lot %d/%d — checkpoint trouvé, chargement.", batch_idx + 1, n_batches)
            cp = pd.read_parquet(ckpt).set_index("from_id")
            all_walk.append(cp["walk_min"])
            all_bike.append(cp["bike_min"])
            all_transit.append(cp["transit_min"])
            continue

        log.info("  Lot %d/%d (origines %d–%d) …", batch_idx + 1, n_batches, i, end)

        log.info("    WALK (max %d min) …", MAX_WALK_MIN)
        walk_s = compute_min_times(network, batch, destinations, modes_walk, MAX_WALK_MIN, departure)

        log.info("    BICYCLE (max %d min) …", MAX_BIKE_MIN)
        bike_s = compute_min_times(network, batch, destinations, modes_bike, MAX_BIKE_MIN, departure)

        log.info("    WALK+TRANSIT (max %d min) …", MAX_TRANSIT_MIN)
        transit_s = compute_min_times(network, batch, destinations, modes_transit, MAX_TRANSIT_MIN, departure)

        # Sauvegarder le checkpoint
        cp_df = pd.DataFrame({
            "from_id":     walk_s.index,
            "walk_min":    walk_s.values,
            "bike_min":    bike_s.values,
            "transit_min": transit_s.values,
        })
        cp_df.to_parquet(ckpt, index=False)

        all_walk.append(walk_s)
        all_bike.append(bike_s)
        all_transit.append(transit_s)

    # ── Fusion ─────────────────────────────────────────────────────────────────
    log.info("Fusion des résultats …")
    result = pd.DataFrame({"cell_id": carreaux["cell_id"]}).set_index("cell_id")
    result["walk_min"]    = pd.concat(all_walk)
    result["bike_min"]    = pd.concat(all_bike)
    result["transit_min"] = pd.concat(all_transit)
    result = result.join(crow_flies)
    result = result.reset_index()

    # ── Statistiques ───────────────────────────────────────────────────────────
    log.info("Statistiques de couverture :")
    for col in ["walk_min", "bike_min", "transit_min"]:
        valid = result[col].notna()
        if valid.any():
            log.info(
                "  %-14s : %d/%d atteints  (min=%.0f  med=%.0f  max=%.0f min)",
                col, valid.sum(), len(result),
                result.loc[valid, col].min(),
                result.loc[valid, col].median(),
                result.loc[valid, col].max(),
            )
        else:
            log.warning("  %-14s : 0 valeurs — vérifier le réseau ou le GTFS.", col)

    n_unreachable_walk = result["walk_min"].isna().sum()
    if n_unreachable_walk > 0:
        log.info(
            "  Carreaux sans point frais à pied en %d min : %d (zones rurales périphériques)",
            MAX_WALK_MIN, n_unreachable_walk,
        )

    # ── Sauvegarde ─────────────────────────────────────────────────────────────
    log.info("Sauvegarde → %s", OUTPUT_FILE)
    result.to_parquet(OUTPUT_FILE, index=False)

    print()
    print("=" * 64)
    print("  05 — calcul des temps de trajet terminé")
    print("=" * 64)
    print(f"  Origines   : {n}")
    print(f"  Destinations : {len(destinations)}")
    print(f"  Départ de référence : {departure.isoformat()}")
    print()
    for col, label in [("walk_min", "Marche"), ("bike_min", "Vélo"), ("transit_min", "TC+marche")]:
        valid = result[col].notna()
        if valid.any():
            print(
                f"  {label:<12} : {valid.sum():>5} carreaux atteints"
                f"  (médiane {result.loc[valid, col].median():.0f} min)"
            )
        else:
            print(f"  {label:<12} : aucun carreau atteint")
    print()
    print(f"  Sortie : {OUTPUT_FILE.relative_to(BASE_DIR)}")
    print()


if __name__ == "__main__":
    main()
