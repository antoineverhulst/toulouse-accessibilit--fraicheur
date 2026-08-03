"""
Tâche A6 — Calcul des indicateurs finaux par carreau.

Intrants :
- data/processed/carreaux_base.gpkg     (tâche A4 : grille INSEE + exposition ICU + Filosofi)
- data/processed/travel_times.parquet   (tâche A5 : temps de trajet r5py)

Sortie :
- data/processed/carreaux_enriched.gpkg (tous les champs nécessaires à l'export A7)

─── Indicateurs calculés ───────────────────────────────────────────────────────

  pct_65plus (%) = (ind_65_79 + ind_80p) / ind × 100
    Part de la population âgée de 65 ans et plus dans le carreau.

  pct_pauvre (%) = men_pauv / men × 100
    Part des ménages sous le seuil de pauvreté.
    NaN si men == 0 (aucun ménage déclaré dans le carreau).

  pct_bati_av70 (%) = (log_av45 + log_45_70) / men × 100
    Part des logements construits avant 1970 — proxy de bâti mal isolé thermiquement.
    men utilisé comme dénominateur (≈ résidences principales) faute de colonne log_total
    dans le fichier Filosofi 200 m. NaN si men == 0.
    NaN sur l'ensemble du carreau si log_av45 et log_45_70 sont absents du fichier source
    (certaines variables bâti ne sont publiées par l'INSEE qu'à la résolution 1 km).

  vulnerabilite (0–1) = (1/3) × norm(pct_65plus)
                      + (1/3) × norm(pct_pauvre)
                      + (1/3) × norm(pct_bati_av70)
    Indice composite — pondération égale (1/3 chacun), ajustable côté application web.
    Normalisation min-max sur l'ensemble des carreaux, indépendante par composante.
    Les NaN de pct_pauvre et pct_bati_av70 reçoivent 0 pour la normalisation.
    Si pct_bati_av70 est entièrement NaN (colonnes absentes), la composante est exclue
    et la pondération se replie sur 0.5 / 0.5 entre pct_65plus et pct_pauvre.

  exposition_brute : valeur float continue (moyenne pondérée d'interpolation surfacique A4).

  exposition = exposition_brute / 3  → valeur continue dans [0, 1]

Le "déficit d'accès" n'est PAS pré-calculé en un score unique : walk_min/bike_min/transit_min
sont conservés séparément. C'est l'application web qui les transforme selon le mode choisi
par l'utilisateur, conformément à la maquette validée (webapp-mockup/).
"""

import logging
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd


# ── Chemins ──────────────────────────────────────────────────────────────────────

BASE_DIR  = Path(__file__).parent.parent
PROC_DIR  = BASE_DIR / "data" / "processed"

CARREAUX_FILE = PROC_DIR / "carreaux_base.gpkg"
TRAVEL_FILE   = PROC_DIR / "travel_times.parquet"
OUTPUT_FILE   = PROC_DIR / "carreaux_enriched.gpkg"

# ── Logging ──────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)


# ── Helpers ───────────────────────────────────────────────────────────────────────

def minmax_norm(series: pd.Series) -> pd.Series:
    """
    Normalisation min-max sur [0, 1].
    Retourne une série de 0.0 si min == max (cas dégénéré à documenter).
    """
    mn, mx = series.min(), series.max()
    if mx == mn:
        log.warning(
            "  min == max (%.3f) pour '%s' — normalisation triviale, toutes les valeurs = 0.",
            mn, series.name,
        )
        return pd.Series(0.0, index=series.index, dtype="float64")
    return (series - mn) / (mx - mn)


# ── Calcul de la vulnérabilité ────────────────────────────────────────────────────

def compute_vulnerability(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    Ajoute pct_65plus, pct_pauvre, pct_bati_av70 et vulnerabilite au GeoDataFrame.

    Formule documentée dans le module docstring et conservée telle quelle pour
    permettre à l'application web de ré-implémenter la pondération côté client
    à partir des composantes brutes exposées séparément.
    """
    gdf = gdf.copy()

    # Vérifier les colonnes Filosofi obligatoires
    required = ["ind_65_79", "ind_80p", "men_pauv", "men"]
    missing_cols = [c for c in required if c not in gdf.columns]
    if missing_cols:
        sys.exit(
            f"Colonnes Filosofi manquantes pour le calcul de vulnérabilité : {missing_cols}\n"
            "  → Vérifier la tâche A2 (02_ingest_population_filosofi.py)."
        )

    men_safe = gdf["men"].fillna(0).replace(0, np.nan)

    # ── pct_65plus ────────────────────────────────────────────────────────────
    ind_65p = gdf["ind_65_79"].fillna(0) + gdf["ind_80p"].fillna(0)
    gdf["pct_65plus"] = (ind_65p / gdf["population"] * 100).clip(0, 100)

    # ── pct_pauvre ────────────────────────────────────────────────────────────
    # NaN si men == 0 (pas de ménage déclaré dans ce carreau)
    gdf["pct_pauvre"] = (gdf["men_pauv"].fillna(0) / men_safe * 100).clip(0, 100)

    # ── pct_bati_av70 ─────────────────────────────────────────────────────────
    # Logements construits avant 1970 = log_av45 + log_45_70.
    # Dénominateur : men (≈ résidences principales), faute de colonne log_total à 200 m.
    # Les colonnes peuvent être absentes si l'INSEE ne les publie qu'à la résolution 1 km.
    has_av45  = "log_av45"  in gdf.columns
    has_45_70 = "log_45_70" in gdf.columns

    if has_av45 or has_45_70:
        log_bati = (
            gdf["log_av45"].fillna(0)  if has_av45  else pd.Series(0.0, index=gdf.index)
        ) + (
            gdf["log_45_70"].fillna(0) if has_45_70 else pd.Series(0.0, index=gdf.index)
        )
        gdf["pct_bati_av70"] = (log_bati / men_safe * 100).clip(0, 100)
        if not has_av45:
            log.warning("  log_av45 absent — pct_bati_av70 basé sur log_45_70 uniquement.")
        if not has_45_70:
            log.warning("  log_45_70 absent — pct_bati_av70 basé sur log_av45 uniquement.")
    else:
        log.warning(
            "  log_av45 et log_45_70 absents du fichier source (variables bâti non publiées "
            "au 200 m ?) — pct_bati_av70 = NaN, composante exclue de vulnerabilite."
        )
        gdf["pct_bati_av70"] = np.nan

    # ── vulnerabilite ─────────────────────────────────────────────────────────
    # NaN → 0 pour la normalisation (absence de ménage ≠ vulnérabilité élevée).
    v1 = minmax_norm(gdf["pct_65plus"].rename("pct_65plus"))
    v2 = minmax_norm(gdf["pct_pauvre"].fillna(0).rename("pct_pauvre"))

    bati_all_nan = gdf["pct_bati_av70"].isna().all()
    if bati_all_nan:
        # Repli 2 composantes si les colonnes bâti sont absentes du fichier Filosofi 200 m
        log.warning("  pct_bati_av70 entièrement NaN — vulnerabilite calculée sur 2 composantes (0.5/0.5).")
        gdf["vulnerabilite"] = (0.5 * v1 + 0.5 * v2).clip(0.0, 1.0)
    else:
        v3 = minmax_norm(gdf["pct_bati_av70"].fillna(0).rename("pct_bati_av70"))
        gdf["vulnerabilite"] = ((v1 + v2 + v3) / 3).clip(0.0, 1.0)

    log.info(
        "  pct_65plus    — min=%.1f%%  moy=%.1f%%  max=%.1f%%",
        gdf["pct_65plus"].min(), gdf["pct_65plus"].mean(), gdf["pct_65plus"].max(),
    )
    log.info(
        "  pct_pauvre    — min=%.1f%%  moy=%.1f%%  max=%.1f%%  NaN=%d",
        gdf["pct_pauvre"].min(), gdf["pct_pauvre"].mean(), gdf["pct_pauvre"].max(),
        int(gdf["pct_pauvre"].isna().sum()),
    )
    if not bati_all_nan:
        log.info(
            "  pct_bati_av70 — min=%.1f%%  moy=%.1f%%  max=%.1f%%  NaN=%d",
            gdf["pct_bati_av70"].min(), gdf["pct_bati_av70"].mean(),
            gdf["pct_bati_av70"].max(), int(gdf["pct_bati_av70"].isna().sum()),
        )
    log.info(
        "  vulnerabilite  — min=%.3f  moy=%.3f  max=%.3f  (%s)",
        gdf["vulnerabilite"].min(), gdf["vulnerabilite"].mean(), gdf["vulnerabilite"].max(),
        "3 composantes" if not bati_all_nan else "2 composantes (bâti absent)",
    )

    return gdf


# ── Main ──────────────────────────────────────────────────────────────────────────

def main() -> None:
    PROC_DIR.mkdir(parents=True, exist_ok=True)

    print()
    print("=" * 64)
    print("  06_compute_indices.py — Calcul des indicateurs")
    print("=" * 64)
    print()

    for f in [CARREAUX_FILE, TRAVEL_FILE]:
        if not f.exists():
            sys.exit(
                f"Fichier manquant : {f}\n"
                "  → Exécuter les étapes précédentes d'abord."
            )

    # ── Chargement ────────────────────────────────────────────────────────────
    log.info("Chargement carreaux_base.gpkg …")
    carreaux = gpd.read_file(CARREAUX_FILE)
    log.info(
        "  %d carreaux, CRS=%s",
        len(carreaux), carreaux.crs,
    )
    log.info(
        "  Colonnes : %s",
        [c for c in carreaux.columns if c != "geometry"],
    )

    log.info("Chargement travel_times.parquet …")
    travel = pd.read_parquet(TRAVEL_FILE)
    log.info("  %d lignes, colonnes : %s", len(travel), list(travel.columns))

    # ── Renommage ind → population ────────────────────────────────────────────
    # Filosofi utilise "ind" ; le schéma GeoJSON (docs/schema_geojson.md §1) attend "population".
    if "ind" in carreaux.columns:
        carreaux = carreaux.rename(columns={"ind": "population"})
        log.info("  Renommage 'ind' → 'population'.")
    elif "population" not in carreaux.columns:
        sys.exit(
            "Colonne 'ind' ou 'population' introuvable dans carreaux_base.gpkg.\n"
            "  → Vérifier la tâche A2."
        )

    # ── exposition / exposition_brute ────────────────────────────────────────
    # exposition_brute est conservé tel quel : c'est la moyenne pondérée continue
    # produite par l'interpolation surfacique de A4 (ex. 1.73 pour un carreau à
    # cheval sur deux catégories ICU). Arrondir ici détruirait cette nuance.
    # exposition = exposition_brute / 3  →  normalisé dans [0, 1] en continu.
    if "exposition_brute" in carreaux.columns:
        carreaux["exposition"] = (carreaux["exposition_brute"] / 3).clip(0.0, 1.0)
        log.info(
            "  exposition_brute (float continu) — min=%.3f  moy=%.3f  max=%.3f  NaN=%d",
            carreaux["exposition_brute"].min(),
            carreaux["exposition_brute"].mean(),
            carreaux["exposition_brute"].max(),
            int(carreaux["exposition_brute"].isna().sum()),
        )
        log.info(
            "  exposition              — min=%.3f  moy=%.3f  max=%.3f",
            carreaux["exposition"].min(),
            carreaux["exposition"].mean(),
            carreaux["exposition"].max(),
        )
    else:
        log.warning(
            "  Colonne 'exposition_brute' absente — vérifier la tâche A4 (04_reconcile_grid.py)."
        )

    # ── Calcul des indicateurs de vulnérabilité ───────────────────────────────
    log.info("Calcul des indicateurs de vulnérabilité …")
    carreaux = compute_vulnerability(carreaux)

    # ── Jointure temps de trajet ──────────────────────────────────────────────
    log.info("Jointure avec les temps de trajet (travel_times.parquet) …")
    travel_cols = [
        "walk_min", "bike_min", "transit_min",
        "nearest_point_id_walk", "nearest_point_id_bike", "nearest_point_id_transit",
        "nearest_point_dist_m",
    ]
    available_travel_cols = [c for c in travel_cols if c in travel.columns]
    missing_travel = [c for c in travel_cols if c not in travel.columns]
    if missing_travel:
        log.warning("  Colonnes manquantes dans travel_times.parquet : %s", missing_travel)

    travel_idx = travel.set_index("cell_id")[available_travel_cols]
    carreaux = carreaux.join(travel_idx, on="cell_id")

    # S'assurer que les colonnes manquantes existent (avec NaN)
    for col in missing_travel:
        carreaux[col] = np.nan

    n_total = len(carreaux)
    for col in ["walk_min", "bike_min", "transit_min"]:
        n_valid = int(carreaux[col].notna().sum())
        log.info("  %-14s : %d/%d carreaux atteints", col, n_valid, n_total)

    for mode_col in ["nearest_point_id_walk", "nearest_point_id_bike", "nearest_point_id_transit"]:
        n_no_nearest = int(carreaux[mode_col].isna().sum())
        if n_no_nearest > 0:
            log.info("  %d carreau(x) sans %s (mode inatteignable).", n_no_nearest, mode_col)

    # ── Sauvegarde ────────────────────────────────────────────────────────────
    log.info("Sauvegarde → %s", OUTPUT_FILE)
    carreaux.to_file(OUTPUT_FILE, driver="GPKG")
    log.info(
        "  ✓ %d carreaux, colonnes : %s",
        len(carreaux),
        [c for c in carreaux.columns if c != "geometry"],
    )

    # ── Récapitulatif ─────────────────────────────────────────────────────────
    n_walk    = int(carreaux["walk_min"].notna().sum())
    n_bike    = int(carreaux["bike_min"].notna().sum())
    n_transit = int(carreaux["transit_min"].notna().sum())

    print()
    print("=" * 64)
    print("  Calcul des indices — terminé")
    print("=" * 64)
    print(f"  Carreaux traités          : {n_total}")
    print(f"  Carreaux avec walk_min    : {n_walk}")
    print(f"  Carreaux avec bike_min    : {n_bike}")
    print(f"  Carreaux avec transit_min : {n_transit}")
    print()
    if "exposition_brute" in carreaux.columns:
        print(
            f"  exposition_brute (float) — "
            f"moy={carreaux['exposition_brute'].mean():.3f}  "
            f"max={carreaux['exposition_brute'].max():.3f}"
        )
    print(
        f"  vulnerabilite — moy={carreaux['vulnerabilite'].mean():.3f}"
        f"  max={carreaux['vulnerabilite'].max():.3f}"
    )
    print()
    print(f"  Sortie : {OUTPUT_FILE.relative_to(BASE_DIR)}")
    print()


if __name__ == "__main__":
    main()
