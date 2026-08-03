"""
Tâche B4 — Découpage des tracés détaillés par carreau, pour chargement à la demande.

Contexte : data/processed/itineraries_detailed.geojson (21 471 entités, 132,9 Mo brut)
est trop lourd pour être chargé d'un coup au démarrage de la webapp, comme carreaux.geojson.
Mesuré (pas supposé) : même simplifié à 10 m, le fichier monolithique reste 2 à 19 s de
chargement selon la connexion. Ce script le découpe en un fichier par carreau, pour que
webapp/index.html ne charge que le tracé du carreau cliqué, au moment du clic.

Choix validés avec l'utilisateur :
- Tolérance de simplification : 10 m (shapely.simplify, preserve_topology=True). Testé
  contre 3 m / 5 m : 10 m donne le meilleur gain de poids (23,3 Mo / 13,8% des points
  restants) pour une déviation géométrique (Hausdorff max 10 m, moyenne 8,65 m) encore
  sous le pixel au zoom d'affichage des carreaux (13 → ~13,8 m/px) et de quelques pixels
  seulement au zoom le plus serré utilisé par l'appli (16 → ~1,73 m/px).
- Regroupement par cell_id (pas par cell_id+mode séparément) : un carreau a au plus 3
  entrées (marche/vélo/TC) à regrouper dans un seul fichier, pour éviter un aller-retour
  réseau supplémentaire quand l'utilisateur bascule de mode sur un carreau déjà sélectionné.
  Poids moyen par fichier attendu : quelques Ko (voir le récapitulatif en sortie pour le
  chiffre réel mesuré après découpage — vérifié empiriquement, pas supposé).
- Structure plate : data/processed/itineraries/{cell_id}.geojson — 11 075 fichiers
  (carreaux distincts sur l'union marche/vélo/TC), aucun souci de volumétrie identifié pour
  un hébergement statique type GitHub Pages à cette échelle (pas de sharding nécessaire).

Intrant :
- data/processed/itineraries_detailed.geojson (sortie de 08_compute_detailed_itineraries.py)

Sortie :
- data/processed/itineraries/{cell_id}.geojson — un FeatureCollection par carreau,
  une Feature par mode disponible (walk/bike/transit). Champs identiques à
  itineraries_detailed.geojson (mode, dest_id, source, detailed_min, matrix_min).

Écriture en JSON natif (pas geopandas.to_file) : à 11 075 fichiers, le coût fixe par
appel d'un driver GDAL/pyogrio devient significatif — la sérialisation manuelle est
nettement plus rapide pour un grand nombre de petits fichiers.

Ce script est un enrichissement optionnel, indépendant de 05/06/07 : ne modifie aucun
fichier existant, n'est pas (encore) branché dans la webapp.
"""

import json
import logging
import math
import shutil
import sys
import time
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely

# ── Chemins ──────────────────────────────────────────────────────────────────────

BASE_DIR = Path(__file__).parent.parent
PROC_DIR = BASE_DIR / "data" / "processed"

INPUT_FILE = PROC_DIR / "itineraries_detailed.geojson"
OUTPUT_DIR = PROC_DIR / "itineraries"

# Tolérance de simplification (mètres, EPSG:2154) — validée avec l'utilisateur.
SIMPLIFY_TOLERANCE_M = 10

# Précision des coordonnées en sortie — identique à 07_export_geojson.py et
# 08_compute_detailed_itineraries.py (6 décimales ≈ 11 cm).
COORD_DECIMALS = 6

PROPERTY_COLS = ["cell_id", "mode", "dest_id", "source", "detailed_min", "matrix_min"]

# ── Logging ────────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)


# ── Helpers ──────────────────────────────────────────────────────────────────────────

def clean_value(v):
    """None/NaN -> None (JSON null), sinon la valeur telle quelle. Évite les littéraux
    NaN/Infinity que Python json accepte mais que JSON.parse() côté navigateur rejette."""
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    return v


def geometry_to_geojson_dict(geom, decimals: int) -> dict:
    """
    Convertit une géométrie shapely (LineString ou MultiLineString) en dict GeoJSON,
    avec coordonnées explicitement arrondies à `decimals` décimales.

    shapely.set_precision() snappe déjà la géométrie sur une grille en amont (précision
    "physique"), mais les float64 qui en résultent ne sont pas forcément de "propres"
    décimales une fois repassés par repr() — sans cet arrondi explicite au moment de la
    sérialisation, JSON produirait des valeurs du type 1.5235360000000001 au lieu de
    1.523536, ce qui regonflerait inutilement le poids des fichiers.
    """
    if geom.geom_type == "LineString":
        coords = [[round(x, decimals), round(y, decimals)] for x, y in geom.coords]
        return {"type": "LineString", "coordinates": coords}
    elif geom.geom_type == "MultiLineString":
        lines = [
            [[round(x, decimals), round(y, decimals)] for x, y in line.coords]
            for line in geom.geoms
        ]
        return {"type": "MultiLineString", "coordinates": lines}
    else:
        raise ValueError(f"Type de géométrie inattendu : {geom.geom_type}")


# ── Main ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    print()
    print("=" * 64)
    print("  09_split_itineraries_by_cell.py — Découpage par carreau")
    print("=" * 64)
    print()

    if not INPUT_FILE.exists():
        sys.exit(f"Fichier manquant : {INPUT_FILE}\n  → Exécuter 08_compute_detailed_itineraries.py d'abord.")

    log.info("Chargement %s …", INPUT_FILE.name)
    gdf = gpd.read_file(INPUT_FILE)
    log.info("  %d entités, %d carreaux distincts", len(gdf), gdf["cell_id"].nunique())

    # ── Simplification (EPSG:2154, précision métrique) ─────────────────────────────
    log.info("Simplification (tolérance = %d m) …", SIMPLIFY_TOLERANCE_M)
    t0 = time.time()
    gdf_2154 = gdf.to_crs("EPSG:2154")
    gdf_2154["geometry"] = gdf_2154.geometry.simplify(SIMPLIFY_TOLERANCE_M, preserve_topology=True)
    gdf = gdf_2154.to_crs("EPSG:4326")
    log.info("  Simplifié en %.1f s.", time.time() - t0)

    n_points_before = sum(
        len(g.coords) if g.geom_type == "LineString" else sum(len(l.coords) for l in g.geoms)
        for g in gpd.read_file(INPUT_FILE).geometry
    )
    n_points_after = sum(
        len(g.coords) if g.geom_type == "LineString" else sum(len(l.coords) for l in g.geoms)
        for g in gdf.geometry
    )
    log.info(
        "  Points : %d → %d (%.1f%% conservés)",
        n_points_before, n_points_after, 100 * n_points_after / n_points_before,
    )

    # ── Découpage par carreau ────────────────────────────────────────────────────────
    if OUTPUT_DIR.exists():
        log.info("Suppression du dossier de sortie existant %s …", OUTPUT_DIR)
        shutil.rmtree(OUTPUT_DIR)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    log.info("Écriture d'un fichier par carreau → %s …", OUTPUT_DIR)
    t0 = time.time()
    n_files = 0
    file_sizes = []
    for cell_id, group in gdf.groupby("cell_id"):
        features = []
        for _, row in group.iterrows():
            props = {col: clean_value(row[col]) for col in PROPERTY_COLS}
            features.append({
                "type": "Feature",
                "geometry": geometry_to_geojson_dict(row.geometry, COORD_DECIMALS),
                "properties": props,
            })
        feature_collection = {"type": "FeatureCollection", "features": features}

        out_path = OUTPUT_DIR / f"{cell_id}.geojson"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(feature_collection, f, separators=(",", ":"))

        file_sizes.append(out_path.stat().st_size)
        n_files += 1

    elapsed = time.time() - t0
    log.info("  %d fichiers écrits en %.1f s.", n_files, elapsed)

    total_bytes = sum(file_sizes)
    sizes_sorted = sorted(file_sizes)
    median_size = sizes_sorted[len(sizes_sorted) // 2]

    print()
    print("=" * 64)
    print("  Découpage — terminé")
    print("=" * 64)
    print()
    print(f"  Fichiers écrits       : {n_files}")
    print(f"  Poids total du dossier : {total_bytes / 1e6:.1f} Mo")
    print(f"  Poids moyen / fichier  : {total_bytes / n_files / 1000:.2f} Ko")
    print(f"  Poids médian / fichier : {median_size / 1000:.2f} Ko")
    print(f"  Poids min / max        : {min(file_sizes) / 1000:.2f} Ko / {max(file_sizes) / 1000:.2f} Ko")
    print()
    print(f"  Dossier produit : {OUTPUT_DIR.relative_to(BASE_DIR)}/")
    print()


if __name__ == "__main__":
    main()
