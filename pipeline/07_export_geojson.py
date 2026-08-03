"""
Tâche A7 — Export final.

Intrants :
- data/processed/carreaux_enriched.gpkg   (tâche A6)
- data/processed/points_frais.geojson     (tâche A4)

Sorties :
- data/processed/carreaux.geojson         (schéma §1 — polygones)
- data/processed/points_frais.geojson     (schéma §2 — points, ré-écrit pour normalisation)

Avant chaque écriture, des assertions vérifient que toutes les propriétés attendues par
docs/schema_geojson.md sont présentes. AssertionError si une propriété est manquante.

Les deux fichiers sont exportés en WGS84 (EPSG:4326) pour un usage direct dans Leaflet.

Note sur la taille des fichiers :
  Si carreaux.geojson dépasse ~10 Mo, envisager une simplification des géométries avec
  geopandas `.simplify(tolerance, preserve_topology=True)` (tolerance en degrés, ~0.00005
  pour ~5 m en Lambert-93 converti) ou un découpage en tuiles vectorielles.
  Ce choix est délibérément laissé à une étape B2 une fois le volume réel connu.
"""

import logging
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely


# ── Chemins ──────────────────────────────────────────────────────────────────────

BASE_DIR  = Path(__file__).parent.parent
PROC_DIR  = BASE_DIR / "data" / "processed"

INPUT_CARREAUX  = PROC_DIR / "carreaux_enriched.gpkg"
INPUT_POINTS    = PROC_DIR / "points_frais.geojson"
OUTPUT_CARREAUX = PROC_DIR / "carreaux.geojson"
OUTPUT_POINTS   = PROC_DIR / "points_frais.geojson"  # même chemin — ré-écrit après validation

# ── Schéma attendu — source : docs/schema_geojson.md ─────────────────────────────

# §1 — carreaux.geojson
CARREAUX_PROPS: list[str] = [
    "cell_id",
    "population",
    "exposition",
    "exposition_brute",
    "icu_date",
    "walk_min",
    "bike_min",
    "transit_min",
    "nearest_point_id_walk",
    "nearest_point_id_bike",
    "nearest_point_id_transit",
    "nearest_point_dist_m",
    "vulnerabilite",
    "pct_65plus",
    "pct_pauvre",
    "pct_bati_av70",
]

# §2 — points_frais.geojson
POINTS_FRAIS_PROPS: list[str] = ["id", "name", "type", "pmr_accessible"]

CRS_OUT = "EPSG:4326"  # WGS84 — requis pour Leaflet

# Précision des coordonnées en sortie (décimales). 6 décimales ≈ 11 cm en WGS84 —
# largement suffisant pour une grille à 200 m de résolution, et réduit sensiblement
# la taille des GeoJSON (shapefile/gpkg source en Lambert-93 produit ~15 décimales
# après reprojection, sans intérêt géométrique au-delà du mètre).
COORD_DECIMALS = 6

# ── Logging ──────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)


# ── Validation du schéma ──────────────────────────────────────────────────────────

def assert_schema(gdf: gpd.GeoDataFrame, expected: list[str], label: str) -> None:
    """
    Vérifie que toutes les propriétés attendues sont présentes dans le GeoDataFrame.
    Lève AssertionError avec la liste des champs manquants si ce n'est pas le cas.
    """
    missing = [p for p in expected if p not in gdf.columns]
    assert not missing, (
        f"[{label}] Propriétés manquantes par rapport au schéma docs/schema_geojson.md :\n"
        f"  Manquantes : {missing}\n"
        f"  Disponibles : {[c for c in gdf.columns if c != 'geometry']}"
    )
    log.info(
        "  ✓ Schéma [%s] : toutes les %d propriétés attendues sont présentes.",
        label, len(expected),
    )


# ── Précision des coordonnées ──────────────────────────────────────────────────────

def round_coordinate_precision(gdf: gpd.GeoDataFrame, decimals: int = COORD_DECIMALS) -> gpd.GeoDataFrame:
    """
    Arrondit les coordonnées des géométries à `decimals` décimales (grille de précision
    shapely) pour éviter d'exporter les 15+ décimales issues de la reprojection.
    """
    grid_size = 10 ** (-decimals)
    gdf = gdf.copy()
    gdf["geometry"] = shapely.set_precision(gdf.geometry.values, grid_size=grid_size)
    return gdf


# ── Main ──────────────────────────────────────────────────────────────────────────

def main() -> None:
    PROC_DIR.mkdir(parents=True, exist_ok=True)

    print()
    print("=" * 64)
    print("  07_export_geojson.py — Export final")
    print("=" * 64)
    print()

    for f in [INPUT_CARREAUX, INPUT_POINTS]:
        if not f.exists():
            sys.exit(
                f"Fichier manquant : {f}\n"
                "  → Exécuter les étapes précédentes d'abord."
            )

    # ════════════════════════════════════════════════════════════════════════════
    # 1. carreaux.geojson
    # ════════════════════════════════════════════════════════════════════════════

    log.info("── carreaux.geojson ──────────────────────────────────────")
    log.info("Chargement %s …", INPUT_CARREAUX.name)
    carreaux = gpd.read_file(INPUT_CARREAUX)
    log.info("  %d carreaux, CRS=%s", len(carreaux), carreaux.crs)

    # ── Vérification du schéma (assertion) ────────────────────────────────────
    assert_schema(carreaux, CARREAUX_PROPS, "carreaux")

    # ── Sélection des colonnes du schéma ──────────────────────────────────────
    out_carreaux = carreaux[CARREAUX_PROPS + ["geometry"]].copy()

    # ── Typage strict ─────────────────────────────────────────────────────────
    # exposition_brute : float continu (moyenne pondérée d'interpolation surfacique A4).
    #   Pas d'arrondi ici — la valeur continue est la donnée utile.
    #   NaN → null en JSON pour les carreaux hors emprise ICU.
    # population : int (Filosofi garantit ind > 0 pour les carreaux retenus)
    out_carreaux["population"] = (
        out_carreaux["population"].round().astype("Int64")
    )
    # Les autres champs float (exposition, exposition_brute, walk_min…) → NaN = null en JSON.

    # ── Reprojection WGS84 ────────────────────────────────────────────────────
    if str(out_carreaux.crs) != CRS_OUT:
        log.info("  Reprojection %s → %s …", out_carreaux.crs, CRS_OUT)
        out_carreaux = out_carreaux.to_crs(CRS_OUT)
    else:
        log.info("  CRS déjà en %s.", CRS_OUT)

    # ── Précision des coordonnées ──────────────────────────────────────────────
    out_carreaux = round_coordinate_precision(out_carreaux)
    log.info("  Précision coordonnées arrondie à %d décimales.", COORD_DECIMALS)

    # ── Statistiques pré-export ────────────────────────────────────────────────
    n_carreaux    = len(out_carreaux)
    n_null_walk   = int(out_carreaux["walk_min"].isna().sum())
    n_null_expo   = int(out_carreaux["exposition_brute"].isna().sum())
    n_null_vuln   = int(out_carreaux["vulnerabilite"].isna().sum())

    log.info(
        "  Carreaux sans walk_min (inaccessibles à pied) : %d / %d",
        n_null_walk, n_carreaux,
    )
    log.info(
        "  Carreaux hors emprise ICU (exposition null)   : %d / %d",
        n_null_expo, n_carreaux,
    )

    # ── Écriture ──────────────────────────────────────────────────────────────
    log.info("Écriture → %s …", OUTPUT_CARREAUX)
    out_carreaux.to_file(OUTPUT_CARREAUX, driver="GeoJSON")
    size_car = OUTPUT_CARREAUX.stat().st_size / 1e6
    log.info("  ✓ %d carreaux exportés (%.1f Mo).", n_carreaux, size_car)

    if size_car > 10:
        log.warning(
            "  Fichier carreaux.geojson volumineux (%.1f Mo) — "
            "envisager une simplification de géométrie si le chargement Leaflet est lent "
            "(voir commentaire en tête de 07_export_geojson.py).",
            size_car,
        )

    # ════════════════════════════════════════════════════════════════════════════
    # 2. points_frais.geojson
    # ════════════════════════════════════════════════════════════════════════════

    log.info("── points_frais.geojson ──────────────────────────────────")
    log.info("Chargement %s …", INPUT_POINTS.name)
    points = gpd.read_file(INPUT_POINTS)
    log.info("  %d points, CRS=%s", len(points), points.crs)

    # ── Vérification du schéma (assertion) ────────────────────────────────────
    assert_schema(points, POINTS_FRAIS_PROPS, "points_frais")

    # ── Sélection des colonnes du schéma ──────────────────────────────────────
    out_points = points[POINTS_FRAIS_PROPS + ["geometry"]].copy()

    # pmr_accessible : le driver GeoJSON relit un champ booléen comme float64
    # (1.0 / 0.0 / NaN) — recaster en dtype pandas "boolean" (nullable) avant la
    # ré-écriture finale, sinon le JSON produit contiendrait 1.0/0.0/null au lieu
    # de true/false/null (et casserait les comparaisons `=== true` côté JS).
    out_points["pmr_accessible"] = out_points["pmr_accessible"].astype("boolean")

    # ── Reprojection WGS84 ────────────────────────────────────────────────────
    if str(out_points.crs) != CRS_OUT:
        log.info("  Reprojection %s → %s …", out_points.crs, CRS_OUT)
        out_points = out_points.to_crs(CRS_OUT)
    else:
        log.info("  CRS déjà en %s.", CRS_OUT)

    # ── Précision des coordonnées ──────────────────────────────────────────────
    out_points = round_coordinate_precision(out_points)
    log.info("  Précision coordonnées arrondie à %d décimales.", COORD_DECIMALS)

    n_points = len(out_points)
    type_counts = out_points["type"].value_counts().to_dict()
    n_pmr_ok   = int(out_points["pmr_accessible"].eq(True).sum())
    n_pmr_non  = int(out_points["pmr_accessible"].eq(False).sum())
    n_pmr_null = int(out_points["pmr_accessible"].isna().sum())

    # ── Écriture ──────────────────────────────────────────────────────────────
    log.info("Écriture → %s …", OUTPUT_POINTS)
    out_points.to_file(OUTPUT_POINTS, driver="GeoJSON")
    size_pts = OUTPUT_POINTS.stat().st_size / 1e6
    log.info("  ✓ %d points exportés (%.1f Mo).", n_points, size_pts)

    # ════════════════════════════════════════════════════════════════════════════
    # Récapitulatif
    # ════════════════════════════════════════════════════════════════════════════

    print()
    print("=" * 64)
    print("  Export final — terminé")
    print("=" * 64)
    print()
    print("  carreaux.geojson")
    print(f"    Carreaux exportés              : {n_carreaux}")
    print(f"    Sans walk_min (inaccessibles)  : {n_null_walk}")
    print(f"    Sans exposition ICU            : {n_null_expo}")
    print(f"    Sans vulnerabilite             : {n_null_vuln}")
    print(f"    Taille                         : {size_car:.1f} Mo")
    print()
    print("  points_frais.geojson")
    for t, n in sorted(type_counts.items()):
        print(f"    {t:<12} : {n}")
    print(f"    Total        : {n_points}")
    print(f"    PMR accessible : {n_pmr_ok} oui / {n_pmr_non} non / {n_pmr_null} null")
    print(f"    Taille         : {size_pts:.1f} Mo")
    print()
    print("  Fichiers produits :")
    print(f"    {OUTPUT_CARREAUX.relative_to(BASE_DIR)}")
    print(f"    {OUTPUT_POINTS.relative_to(BASE_DIR)}")
    print()


if __name__ == "__main__":
    main()
