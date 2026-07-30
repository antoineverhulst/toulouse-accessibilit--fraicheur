"""
Tâche A4 — Réconciliation de grille et préparation des points frais.

Deux sous-tâches indépendantes :

A) Réconciliation ICU → INSEE (exposition)
   Rééchantillonne la carte ICU 150 m (catégorielle, 931 polygones) sur la grille INSEE 200 m
   par interpolation surfacique pondérée :
   - overlay intersection ICU × Filosofi
   - moyenne pondérée du rang ICU par aire d'intersection par carreau INSEE
   - normalisation exposition = exposition_brute / 3  (0 = pas d'anomalie, 1 = anomalie ≥ 3 °C)
   → data/processed/carreaux_base.gpkg

B) Préparation points_frais.geojson
   Fusionne 4 sources (lieux rafraîchis + espaces verts ≥ 5000 m² + piscines + lacs des bases
   de loisirs) et croise les lieux rafraîchis avec access_erp pour déterminer l'accessibilité
   PMR. Pour les piscines, pmr_accessible vient directement du champ natif accessibilite_psh
   (plus fiable qu'une jointure spatiale). Les espaces verts et les lacs sont snappés sur le
   réseau piéton OSM (grands polygones, centroïde souvent hors réseau).
   → data/processed/points_frais.geojson
"""

import json
import logging
import subprocess
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.ops import nearest_points

# ── Chemins ────────────────────────────────────────────────────────────────────

BASE_DIR      = Path(__file__).parent.parent
RAW_DIR       = BASE_DIR / "data" / "raw"
PROCESSED_DIR = BASE_DIR / "data" / "processed"

# Entrées
ICU_FILE          = RAW_DIR / "carte_icu.geojson"
FILOSOFI_FILE     = RAW_DIR / "filosofi_200m.gpkg"
LIEUX_FILE        = RAW_DIR / "lieux_rafraichis.geojson"
ESPACES_VERTS_FILE = RAW_DIR / "espaces_verts.geojson"
PISCINES_FILE     = RAW_DIR / "piscines.geojson"
LACS_FILE         = RAW_DIR / "lacs_bases_loisirs.geojson"
ACCESS_ERP_FILE   = RAW_DIR / "access_erp.geojson"
MANIFEST_FILE     = RAW_DIR / "manifest.json"

# Sorties
CARREAUX_FILE     = PROCESSED_DIR / "carreaux_base.gpkg"
POINTS_FRAIS_FILE = PROCESSED_DIR / "points_frais.geojson"

# CRS de travail pour les calculs d'aire et les jointures spatiales
CRS_METRIC = "EPSG:2154"  # RGF93 / Lambert-93

# Mapping valeurs ICU texte → rang ordinal (0–3)
# Source : CLAUDE.md §Décisions verrouillées + manifest.json
ICU_RANK = {
    "0":      0,
    "<2":     1,
    "[2;3[":  2,
    ">=3":    3,
}

# Distance maximale (mètres) pour la jointure spatiale PMR
PMR_MAX_DIST_M = 50.0

# Seuil de superficie (m²) retenu pour les espaces verts candidats "point frais".
# Validé sur la distribution réelle des surfaces (EPSG:2154) : ~385 entités / 4288
# au-dessus de ce seuil (9.0%) — cf. docs/schema_geojson.md §2 pour le détail des
# percentiles et la justification du choix.
SURFACE_MIN_M2 = 5000.0

# Réseau piéton OSM — snap des grands polygones (espaces verts, lacs)
OSM_FILE             = RAW_DIR       / "toulouse_metropole.osm.pbf"  # produit par 03
HIGHWAY_FILTERED_PBF = PROCESSED_DIR / "highway_ways.osm.pbf"
HIGHWAY_GEOJSON      = PROCESSED_DIR / "highway_ways.geojson"

# Types de voies non accessibles à pied (exclus du snap)
HIGHWAY_EXCLUDE = {"motorway", "motorway_link", "trunk", "trunk_link"}

# Distance maximale de snap (mètres) — fallback centroïde au-delà
MAX_SNAP_DIST_M = 500


# ── Logging ────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)


# ── Réseau piéton OSM — snap espaces verts ─────────────────────────────────────

def build_pedestrian_network(osm_file: Path) -> gpd.GeoDataFrame:
    """
    Extrait les voies piétonnes depuis le fichier OSM et retourne un GeoDataFrame
    de LineStrings en EPSG:2154, excluant les voies non accessibles à pied.

    Idempotent : skip les appels osmium si HIGHWAY_GEOJSON existe déjà.
    """
    if not HIGHWAY_GEOJSON.exists():
        log.info("[OSM] Extraction des voies highway depuis %s …", osm_file.name)
        subprocess.run(
            ["osmium", "tags-filter", str(osm_file), "w/highway",
             "-o", str(HIGHWAY_FILTERED_PBF), "--overwrite"],
            check=True,
        )
        log.info("[OSM] Export GeoJSON → %s …", HIGHWAY_GEOJSON.name)
        subprocess.run(
            ["osmium", "export", str(HIGHWAY_FILTERED_PBF),
             "-o", str(HIGHWAY_GEOJSON), "--overwrite"],
            check=True,
        )
    else:
        log.info("[OSM] %s déjà présent — skip osmium.", HIGHWAY_GEOJSON.name)

    log.info("[OSM] Chargement du réseau piéton …")
    highway_gdf = gpd.read_file(HIGHWAY_GEOJSON)
    highway_gdf = highway_gdf.to_crs(CRS_METRIC)

    # Conserver uniquement les LineStrings avec une valeur highway
    if "highway" in highway_gdf.columns:
        n_avant = len(highway_gdf)
        highway_gdf = highway_gdf[
            highway_gdf.geometry.geom_type == "LineString"
        ].copy()
        highway_gdf = highway_gdf[
            ~highway_gdf["highway"].isin(HIGHWAY_EXCLUDE)
        ].copy()
        log.info(
            "[OSM] %d voies piétonnes conservées (sur %d totales, exclus : %s)",
            len(highway_gdf), n_avant, HIGHWAY_EXCLUDE,
        )
    else:
        log.warning("[OSM] Colonne 'highway' absente — aucun filtrage de type.")

    return highway_gdf.reset_index(drop=True)


def snap_polygons_to_network(
    polygons_2154: gpd.GeoDataFrame,
    highway_gdf: gpd.GeoDataFrame,
    label: str = "polygones",
) -> gpd.GeoSeries:
    """
    Pour chaque polygone, retourne le point de sa frontière le plus proche
    d'une voie piétonne OSM (dans MAX_SNAP_DIST_M). Fallback centroïde sinon.

    Générique : utilisé pour tout point frais représenté par un grand polygone
    (espaces verts, lacs des bases de loisirs) dont le centroïde tombe souvent
    hors du réseau piéton (ex. milieu d'un plan d'eau).
    """
    sindex = highway_gdf.sindex
    entry_points = []
    n_fallback = 0

    for geom in polygons_2154.geometry:
        boundary = geom.boundary
        candidates_idx = list(sindex.query(geom.buffer(MAX_SNAP_DIST_M)))

        if candidates_idx:
            candidates_union = highway_gdf.iloc[candidates_idx].geometry.unary_union
            entry_pt, _ = nearest_points(boundary, candidates_union)
        else:
            log.warning(
                "  [%s] Pas de réseau piéton à %d m — fallback centroïde", label, MAX_SNAP_DIST_M
            )
            entry_pt = geom.centroid
            n_fallback += 1

        entry_points.append(entry_pt)

    n_total = len(entry_points)
    log.info(
        "[B] snap_polygons_to_network (%s) : %d points snap, %d fallbacks centroïde (%.1f%%)",
        label, n_total - n_fallback, n_fallback,
        100 * n_fallback / n_total if n_total else 0,
    )
    return gpd.GeoSeries(entry_points, crs=CRS_METRIC)


# ── Partie A — Réconciliation ICU → INSEE ──────────────────────────────────────

def reconcile_icu_to_insee() -> gpd.GeoDataFrame:
    """
    Rééchantillonne la carte ICU 150 m sur la grille INSEE 200 m
    par interpolation surfacique pondérée.

    Normalisation : exposition = exposition_brute / 3
      exposition_brute est la moyenne pondérée des rangs ICU (0–3) intersectant le carreau.
      La division par 3 (valeur maximale possible) ramène la valeur dans [0, 1].
      Les carreaux hors emprise ICU reçoivent NaN.

    Retourne le GeoDataFrame Filosofi enrichi de : exposition_brute, exposition, icu_date.
    """
    # ── 1. Chargement des données ───────────────────────────────────────────────
    log.info("[A] Chargement carte_icu.geojson …")
    icu = gpd.read_file(ICU_FILE)
    log.info("    %d polygones ICU, CRS=%s", len(icu), icu.crs)

    # Vérifier les valeurs du champ icu
    valeurs_icu = icu["icu"].unique()
    log.info("    Valeurs ICU observées : %s", sorted(str(v) for v in valeurs_icu))
    valeurs_inconnues = [v for v in valeurs_icu if str(v) not in ICU_RANK]
    if valeurs_inconnues:
        log.warning("    Valeurs ICU non mappées (seront exclues) : %s", valeurs_inconnues)

    log.info("[A] Chargement filosofi_200m.gpkg …")
    filosofi = gpd.read_file(FILOSOFI_FILE)
    log.info("    %d carreaux Filosofi, CRS=%s", len(filosofi), filosofi.crs)

    # ── 2. Mapper ICU texte → rang entier ──────────────────────────────────────
    icu = icu.copy()
    icu["rang"] = icu["icu"].map(lambda v: ICU_RANK.get(str(v), np.nan))

    n_non_mappe = icu["rang"].isna().sum()
    if n_non_mappe > 0:
        log.warning("    %d polygones ICU sans rang mappé — exclus de l'interpolation.", n_non_mappe)
        icu = icu[icu["rang"].notna()].copy()

    # ── 3. Reprojection en EPSG:2154 (même CRS que Filosofi) ──────────────────
    log.info("[A] Reprojection ICU en %s …", CRS_METRIC)
    icu_2154 = icu[["rang", "geometry"]].to_crs(CRS_METRIC)

    # Filosofi est déjà en EPSG:2154 d'après le script 02
    if str(filosofi.crs) != CRS_METRIC:
        log.info("    Reprojection Filosofi en %s …", CRS_METRIC)
        filosofi = filosofi.to_crs(CRS_METRIC)

    # ── 4. Intersection ICU × Filosofi ─────────────────────────────────────────
    log.info("[A] Calcul de l'overlay intersection …")
    # make_valid=True évite les erreurs sur géométries légèrement invalides
    inter = gpd.overlay(icu_2154, filosofi[["cell_id", "geometry"]], how="intersection", make_valid=True)
    log.info("    %d polygones d'intersection calculés.", len(inter))

    # ── 5. Moyenne pondérée par aire ────────────────────────────────────────────
    log.info("[A] Calcul de la moyenne pondérée par aire …")
    inter["aire"] = inter.geometry.area

    def weighted_mean(group):
        total_aire = group["aire"].sum()
        if total_aire == 0:
            return np.nan
        return (group["rang"] * group["aire"]).sum() / total_aire

    exposition_brute = (
        inter.groupby("cell_id")
        .apply(weighted_mean, include_groups=False)
        .rename("exposition_brute")
    )
    log.info(
        "    Carreaux avec exposition calculée : %d / %d",
        exposition_brute.notna().sum(), len(filosofi),
    )

    # ── 6. Lire icu_date depuis manifest.json ──────────────────────────────────
    icu_date = None
    if MANIFEST_FILE.exists():
        with open(MANIFEST_FILE, encoding="utf-8") as f:
            manifest = json.load(f)
        icu_date = manifest.get("icu_date") or manifest.get("datasets", {}).get("carte-icu", {}).get("icu_date")
    if icu_date:
        log.info("    icu_date = %s (depuis manifest.json)", icu_date)
    else:
        log.warning("    manifest.json absent ou icu_date manquant — champ laissé vide.")

    # ── 7. Normalisation et jointure ────────────────────────────────────────────
    # exposition = exposition_brute / 3  (ramène dans [0,1], 3 = rang max possible)
    exposition = (exposition_brute / 3).rename("exposition")

    # Left join : tous les carreaux Filosofi conservés ; hors emprise ICU → NaN
    result = filosofi.copy()
    result = result.join(exposition_brute, on="cell_id")
    result = result.join(exposition, on="cell_id")
    result["icu_date"] = icu_date  # même valeur sur tous les carreaux

    n_hors_emprise = result["exposition_brute"].isna().sum()
    log.info("    Carreaux hors emprise ICU (NaN) : %d", n_hors_emprise)

    log.info(
        "    exposition_brute — min=%.3f  max=%.3f  moy=%.3f",
        result["exposition_brute"].min(),
        result["exposition_brute"].max(),
        result["exposition_brute"].mean(),
    )

    return result


# ── Partie B — Préparation points_frais.geojson ────────────────────────────────

def prepare_points_frais() -> gpd.GeoDataFrame:
    """
    Fusionne lieux rafraîchis, espaces verts (≥ SURFACE_MIN_M2), piscines et lacs des bases
    de loisirs en un GeoDataFrame unifié. Croise les lieux rafraîchis avec access_erp pour
    déterminer pmr_accessible (les piscines utilisent leur champ natif accessibilite_psh).
    """

    # ── 1. Lieux rafraîchis ────────────────────────────────────────────────────
    log.info("[B] Chargement lieux_rafraichis.geojson …")
    lieux = gpd.read_file(LIEUX_FILE)
    log.info("    %d lieux, colonnes : %s", len(lieux), list(lieux.columns))

    # Identifier la colonne de nom (nom_immeuble ou colonne similaire)
    nom_col_lieux = None
    for candidate in ["nom_immeuble", "nom", "name", "libelle"]:
        if candidate in lieux.columns:
            nom_col_lieux = candidate
            break
    if nom_col_lieux is None:
        log.warning("    Aucune colonne de nom trouvée dans lieux_rafraichis — nom = None.")

    # Normaliser MultiPoint → Point (artefact du portail OpenDataSoft)
    lieux_geom = lieux.geometry.centroid

    lieux_gdf = gpd.GeoDataFrame({
        "id":   [f"clim_{i+1:04d}" for i in range(len(lieux))],
        "name": lieux[nom_col_lieux] if nom_col_lieux else None,
        "type": "climatise",
        "pmr_accessible": None,
        "geometry": lieux_geom,
    }, crs=lieux.crs)

    # ── 2. Espaces verts (filtrés ≥ SURFACE_MIN_M2, snap au réseau piéton) ─────
    log.info("[B] Chargement espaces_verts.geojson …")
    espaces = gpd.read_file(ESPACES_VERTS_FILE)
    log.info("    %d espaces verts totaux, colonnes : %s", len(espaces), list(espaces.columns))

    # Filtrage par superficie réelle (EPSG:2154) — écarte les micro-espaces verts
    # (ronds-points, bandes végétalisées) qui n'ont pas d'usage réaliste comme
    # repère de fraîcheur. Seuil validé sur la distribution réelle, cf. SURFACE_MIN_M2.
    espaces_2154_all = espaces.to_crs(CRS_METRIC)
    mask_surface = espaces_2154_all.geometry.area >= SURFACE_MIN_M2
    n_avant = len(espaces)
    espaces = espaces[mask_surface].reset_index(drop=True)
    espaces_2154 = espaces_2154_all[mask_surface].reset_index(drop=True)
    log.info(
        "    Espaces verts ≥ %.0f m² : %d / %d (%.1f%%)",
        SURFACE_MIN_M2, len(espaces), n_avant, 100 * len(espaces) / n_avant if n_avant else 0,
    )

    # Points d'entrée sur le réseau piéton (frontière du polygone snappée au réseau OSM)
    highway_gdf = build_pedestrian_network(OSM_FILE)
    entry_pts_2154 = snap_polygons_to_network(espaces_2154, highway_gdf, label="espaces verts")
    entry_pts_wgs84 = entry_pts_2154.to_crs("EPSG:4326")

    nom_col_espaces = None
    for candidate in ["nom", "name", "libelle", "dénomination"]:
        if candidate in espaces.columns:
            nom_col_espaces = candidate
            break

    espaces_gdf = gpd.GeoDataFrame({
        "id":   [f"vert_{i+1:04d}" for i in range(len(espaces))],
        "name": espaces[nom_col_espaces].values if nom_col_espaces else [None] * len(espaces),
        "type": "vert",
        "pmr_accessible": None,
        "geometry": entry_pts_wgs84.values,
    }, crs="EPSG:4326")

    # ── 3. Piscines ─────────────────────────────────────────────────────────────
    log.info("[B] Chargement piscines.geojson …")
    piscines = gpd.read_file(PISCINES_FILE)
    log.info("    %d piscines, colonnes : %s", len(piscines), list(piscines.columns))

    # Nom : nom_equipement (le bassin précis) en priorité, sinon nom_installation.
    def pick_piscine_name(row):
        for col in ("nom_equipement", "nom_installation"):
            val = row.get(col)
            if pd.notna(val) and str(val).strip():
                return val
        return None

    piscines_names = piscines.apply(pick_piscine_name, axis=1)

    # pmr_accessible : champ natif accessibilite_psh (0/1), utilisé directement —
    # plus fiable qu'une jointure spatiale avec access-erp-vt pour cette source.
    piscines_pmr = piscines["accessibilite_psh"].apply(
        lambda v: bool(int(v)) if pd.notna(v) else None
    )
    log.info(
        "    PMR accessible (accessibilite_psh) : %d oui / %d non / %d null",
        (piscines_pmr == True).sum(), (piscines_pmr == False).sum(), piscines_pmr.isna().sum(),
    )

    # Normaliser MultiPoint → Point (artefact du portail OpenDataSoft)
    piscines_geom = piscines.geometry.centroid

    piscines_gdf = gpd.GeoDataFrame({
        "id":   [f"piscine_{i+1:04d}" for i in range(len(piscines))],
        "name": piscines_names.values,
        "type": "piscine",
        "pmr_accessible": piscines_pmr.values,
        "geometry": piscines_geom.values,
    }, crs=piscines.crs)

    # ── 4. Lacs des bases de loisirs (toutes conservées, snap au réseau piéton) ─
    log.info("[B] Chargement lacs_bases_loisirs.geojson …")
    lacs = gpd.read_file(LACS_FILE)
    log.info("    %d lacs, colonnes : %s", len(lacs), list(lacs.columns))
    log.info(
        "    Surface native (champ 'surface') : %.0f m² au total — pas de recalcul.",
        lacs["surface"].sum(),
    )

    lacs_2154 = lacs.to_crs(CRS_METRIC)
    entry_pts_lacs_2154 = snap_polygons_to_network(lacs_2154, highway_gdf, label="lacs")
    entry_pts_lacs_wgs84 = entry_pts_lacs_2154.to_crs("EPSG:4326")

    # Normalisation de la casse du nom (ex. "la ramée" / "La Ramée" → "La Ramée")
    lacs_names = lacs["id"].astype(str).str.title()

    lacs_gdf = gpd.GeoDataFrame({
        "id":   [f"lac_{i+1:04d}" for i in range(len(lacs))],
        "name": lacs_names.values,
        "type": "lac",
        "pmr_accessible": None,  # pas de notion pertinente pour un plan d'eau en plein air
        "geometry": entry_pts_lacs_wgs84.values,
    }, crs="EPSG:4326")

    # ── 5. Croisement PMR (lieux rafraîchis × access_erp) ─────────────────────
    log.info("[B] Chargement access_erp.geojson …")
    erp = gpd.read_file(ACCESS_ERP_FILE)
    log.info("    %d ERP, colonnes : %s", len(erp), list(erp.columns))

    # Identifier la colonne PMR dans access_erp
    pmr_col = None
    for candidate in [
        "access_pmr", "accessibilite_pmr", "pmr", "accessibilite",
        "handicap", "acc_pmr", "acces_pmr",
    ]:
        if candidate in erp.columns:
            pmr_col = candidate
            break

    if pmr_col is None:
        log.warning(
            "    Aucune colonne PMR identifiée dans access_erp — pmr_accessible = null pour les lieux."
        )
        log.info("    Colonnes disponibles : %s", list(erp.columns))
    else:
        log.info("    Colonne PMR utilisée : '%s'", pmr_col)
        log.info("    Valeurs PMR uniques : %s", erp[pmr_col].unique().tolist()[:10])

    # Jointure spatiale nearest (max 50 m) en EPSG:2154
    lieux_2154 = lieux_gdf.to_crs(CRS_METRIC)
    erp_2154   = erp.to_crs(CRS_METRIC)

    if pmr_col is not None:
        joined = gpd.sjoin_nearest(
            lieux_2154[["id", "geometry"]],
            erp_2154[["geometry", pmr_col]],
            how="left",
            max_distance=PMR_MAX_DIST_M,
            distance_col="_dist_pmr",
        )
        # En cas de doublons (plusieurs ERP équidistants), conserver la première occurrence
        joined = joined.drop_duplicates(subset="id", keep="first")

        # Déterminer pmr_accessible : True si la valeur indique une accessibilité complète
        valeurs_positives = {"oui", "true", "1", "accessible", "complet", "totalement accessible"}
        def map_pmr(val) -> bool | None:
            if pd.isna(val):
                return None
            return str(val).lower().strip() in valeurs_positives

        pmr_map = joined.set_index("id")[pmr_col].map(map_pmr)
        lieux_gdf = lieux_gdf.copy()
        lieux_gdf["pmr_accessible"] = lieux_gdf["id"].map(pmr_map)
        n_pmr_ok = lieux_gdf["pmr_accessible"].eq(True).sum()
        n_pmr_non = lieux_gdf["pmr_accessible"].eq(False).sum()
        n_pmr_null = lieux_gdf["pmr_accessible"].isna().sum()
        log.info(
            "    PMR accessible : %d oui / %d non / %d null (pas d'ERP à %d m)",
            n_pmr_ok, n_pmr_non, n_pmr_null, int(PMR_MAX_DIST_M),
        )

    # ── 6. Fusion et export ────────────────────────────────────────────────────
    log.info("[B] Fusion des 4 sources …")
    # S'assurer que tous les GeoDataFrames sont en WGS84 avant concaténation
    lieux_gdf    = lieux_gdf.to_crs("EPSG:4326")
    espaces_gdf  = espaces_gdf.to_crs("EPSG:4326")
    piscines_gdf = piscines_gdf.to_crs("EPSG:4326")
    lacs_gdf     = lacs_gdf.to_crs("EPSG:4326")

    points_frais = pd.concat(
        [lieux_gdf, espaces_gdf, piscines_gdf, lacs_gdf],
        ignore_index=True,
    )
    points_frais = gpd.GeoDataFrame(points_frais, crs="EPSG:4326")

    log.info("    %d points frais au total :", len(points_frais))
    for t, n in points_frais["type"].value_counts().items():
        log.info("      %-12s : %d", t, n)

    return points_frais


# ── Main ───────────────────────────────────────────────────────────────────────

def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    print()
    print("=" * 64)
    print("  04_reconcile_grid.py — Réconciliation + points frais")
    print("=" * 64)
    print()

    # ── Partie A : carreaux avec exposition ICU ────────────────────────────────
    log.info("=== Partie A : Réconciliation ICU → INSEE ===")
    carreaux = reconcile_icu_to_insee()

    log.info("[A] Sauvegarde → %s", CARREAUX_FILE)
    carreaux.to_file(CARREAUX_FILE, driver="GPKG")
    log.info(
        "    ✓ %d carreaux, colonnes : %s",
        len(carreaux),
        [c for c in carreaux.columns if c != "geometry"],
    )

    print()

    # ── Partie B : points frais ────────────────────────────────────────────────
    log.info("=== Partie B : Préparation points_frais.geojson ===")
    points_frais = prepare_points_frais()

    # pmr_accessible : caster en dtype pandas "boolean" (nullable) avant l'écriture.
    # Un dtype object mêlant bool Python et None est sérialisé par le driver GeoJSON
    # en chaînes "True"/"False" au lieu de vrais booléens JSON — cast explicite requis.
    points_frais["pmr_accessible"] = points_frais["pmr_accessible"].astype("boolean")

    log.info("[B] Sauvegarde → %s", POINTS_FRAIS_FILE)
    points_frais.to_file(POINTS_FRAIS_FILE, driver="GeoJSON")
    log.info("    ✓ %d points frais", len(points_frais))

    # ── Récapitulatif ──────────────────────────────────────────────────────────
    print()
    print("=" * 64)
    print("  Réconciliation — terminée")
    print("=" * 64)
    print()
    print("  Partie A — carreaux_base.gpkg")
    print(f"    Carreaux : {len(carreaux)}")
    print(f"    Carreaux avec exposition : {carreaux['exposition_brute'].notna().sum()}")
    print(f"    exposition_brute (min/max/moy) : "
          f"{carreaux['exposition_brute'].min():.3f} / "
          f"{carreaux['exposition_brute'].max():.3f} / "
          f"{carreaux['exposition_brute'].mean():.3f}")
    print()
    print("  Partie B — points_frais.geojson")
    for t, n in points_frais["type"].value_counts().items():
        print(f"    {t:<12} : {n}")
    print(f"    Total         : {len(points_frais)}")
    print()
    print("  Fichiers produits :")
    print(f"    {CARREAUX_FILE.relative_to(BASE_DIR)}")
    print(f"    {POINTS_FRAIS_FILE.relative_to(BASE_DIR)}")
    print()


if __name__ == "__main__":
    main()
