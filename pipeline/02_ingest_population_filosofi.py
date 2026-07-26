"""
Tâche A2 — Ingestion de la population carroyée INSEE (Filosofi 200 m).

Source : https://www.insee.fr/fr/statistiques/7655475?sommaire=7655515

Étapes :
1. Télécharger le fichier carroyé (GeoPackage) millésime le plus récent disponible
   (2019 au moment des specs — vérifier si un millésime plus récent a été publié depuis).
2. Filtrer sur l'emprise de Toulouse Métropole.
3. Ne conserver que les variables utiles à la vulnérabilité (voir docs/etape2_specs_techniques.md
   §3 et le CLAUDE.md) : ind_65_79, ind_80p, men_pauv, log_av45, log_45_70, log_soc, ind (population
   totale), et les autres jugées pertinentes.
4. Attention au secret statistique : certains carreaux à faible effectif sont imputés
   (indicateur i_est_200) — à documenter, pas forcément à exclure.

Sortie attendue : un GeoDataFrame carreaux 200 m avec identifiant Inspire (cell_id) + variables
retenues, prêt à être fusionné avec la carte ICU rééchantillonnée (tâche A4).
"""

# ── Millésime retenu ────────────────────────────────────────────────────────────
#
# Millésime 2019 — le seul publié par l'INSEE à la granularité 200 m (revenus 2019).
# Vérifié le 2026-07-26 sur https://www.insee.fr/fr/statistiques/7655475?sommaire=7655515
# Aucun millésime 2020+ n'était disponible à cette date pour la grille 200 m.
# (Le carroyage 1 km existe en millésimes plus récents, mais le projet utilise le 200 m
#  comme grille de référence — voir CLAUDE.md §Décisions verrouillées.)
#
MILLESIME = 2019

import logging
import sys
import tempfile
import zipfile
from pathlib import Path

import geopandas as gpd
import py7zr
import requests
from pyproj import Transformer

# ── Chemins et URLs ─────────────────────────────────────────────────────────────

RAW_DIR = Path(__file__).parent.parent / "data" / "raw"

# GeoPackage = format retenu (fichier unique, pas de fichiers compagnons .dbf/.prj,
# compatible geopandas/fiona, supporte les filtres spatiaux bbox à la lecture).
DOWNLOAD_URL = (
    f"https://www.insee.fr/fr/statistiques/fichier/7655475/"
    f"Filosofi{MILLESIME}_carreaux_200m_gpkg.zip"
)
ZIP_FILENAME    = f"filosofi_{MILLESIME}_carreaux_200m_gpkg.zip"
OUTPUT_FILENAME = "filosofi_200m.gpkg"

# ── Colonnes à conserver ────────────────────────────────────────────────────────
#
# Sélection minimale pour couvrir les 3 dimensions de vulnérabilité retenues
# (voir docs/etape2_specs_techniques.md §5 et docs/schema_geojson.md) :
#
#   Âge         : ind_65_79, ind_80p  (personnes âgées exposées aux canicules)
#   Revenus     : men_pauv, men       (taux de pauvreté ; men est le dénominateur)
#   Bâti ancien : log_av45, log_45_70 (logements sans climatisation probable ;
#                                      construction avant 1970 = bâti mal isolé)
#   Logement social : log_soc         (corrélé à la précarité et au bâti collectif)
#
# ind         = population totale (numérateur de tous les pourcentages)
# i_est_200   = indicateur d'imputation statistique (0 = donnée directe ; 1 = valeur
#               synthétique calculée pour respecter le secret statistique) — conservé
#               pour permettre aux étapes suivantes d'en tenir compte si nécessaire.
#
COLUMNS = [
    "idcar_200m",  # Identifiant Inspire CRS3035RES200mNxxxxxxExxxxxx → renommé cell_id
    "ind",         # Nombre d'individus (population totale du carreau)
    "men",         # Nombre de ménages (dénominateur pour pct_pauvre)
    "ind_65_79",   # Individus 65-79 ans
    "ind_80p",     # Individus 80 ans et plus
    "men_pauv",    # Ménages sous le seuil de pauvreté
    "log_av45",    # Logements construits avant 1945
    "log_45_70",   # Logements construits entre 1945 et 1970
    "log_soc",     # Logements sociaux (HLM)
    "i_est_200",   # Indicateur d'imputation (secret statistique)
]

# ── Emprise géographique ────────────────────────────────────────────────────────
#
# Toulouse Métropole (78 communes) en WGS84, avec ~5 km de marge pour ne pas
# rogner les carreaux en bordure d'agglomération.
# La grille Filosofi est nativement en EPSG:3035 (LAEA Europe) — la conversion est
# faite à la volée avec pyproj avant le filtrage spatial.
#
# Plage EPSG:3035 de référence déduite des identifiants (ex. schéma_geojson.md §1) :
#   N ≈ 2 545 000 – 2 590 000  /  E ≈ 3 185 000 – 3 248 000
#
TM_BBOX_WGS84 = (1.10, 43.35, 1.75, 43.85)  # (lon_min, lat_min, lon_max, lat_max)

# ── Logging ─────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)


# ── Helpers ──────────────────────────────────────────────────────────────────────

def bbox_wgs84_to_crs(lon_min: float, lat_min: float, lon_max: float, lat_max: float, target_epsg: int) -> tuple:
    """Convertit un bbox WGS84 (lon/lat) vers le CRS cible (any_xy=True)."""
    t = Transformer.from_crs("EPSG:4326", f"EPSG:{target_epsg}", always_xy=True)
    x_min, y_min = t.transform(lon_min, lat_min)
    x_max, y_max = t.transform(lon_max, lat_max)
    return (x_min, y_min, x_max, y_max)


def download_with_progress(url: str, dest: Path, skip_if_exists: bool = True) -> None:
    """
    Télécharge un fichier en streaming avec une barre de progression minimale.
    Si `skip_if_exists` et que le fichier existe déjà, le téléchargement est ignoré.
    """
    if skip_if_exists and dest.exists():
        log.info("  Fichier déjà présent — téléchargement ignoré : %s", dest.name)
        return

    log.info("  GET %s", url)
    r = requests.get(url, timeout=(15, 600), stream=True)
    r.raise_for_status()

    total = int(r.headers.get("content-length", 0))
    dest.parent.mkdir(parents=True, exist_ok=True)
    downloaded = 0

    with open(dest, "wb") as f:
        for chunk in r.iter_content(chunk_size=65_536):
            f.write(chunk)
            downloaded += len(chunk)
            if total:
                pct = downloaded / total * 100
                print(
                    f"\r  {pct:5.1f}%  ({downloaded / 1e6:.0f} / {total / 1e6:.0f} Mo)",
                    end="",
                    flush=True,
                )
    print()
    log.info("  → %s téléchargé (%.1f Mo)", dest.name, downloaded / 1e6)


# ── Main ─────────────────────────────────────────────────────────────────────────

def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    zip_path    = RAW_DIR / ZIP_FILENAME
    output_path = RAW_DIR / OUTPUT_FILENAME

    # ── 1. Téléchargement ──────────────────────────────────────────────────────
    log.info("[Filosofi %d] Téléchargement du GeoPackage …", MILLESIME)
    download_with_progress(DOWNLOAD_URL, zip_path)

    # ── 2. Extraction vers un répertoire temporaire ────────────────────────────
    log.info("[Filosofi %d] Extraction de l'archive …", MILLESIME)
    # Le GeoPackage INSEE est en EPSG:2154 (RGF93 / Lambert-93), pas EPSG:3035.
    # Les identifiants idcar_200m sont encodés en EPSG:3035 (convention Inspire) mais
    # les géométries sont stockées en Lambert-93 — filtre spatial à faire dans ce CRS.
    FILE_EPSG = 2154
    bbox_file = bbox_wgs84_to_crs(*TM_BBOX_WGS84, target_epsg=FILE_EPSG)
    log.info(
        "  Bbox Toulouse Métropole (EPSG:%d / Lambert-93) :"
        "  X %.0f–%.0f  /  Y %.0f–%.0f",
        FILE_EPSG, bbox_file[0], bbox_file[2], bbox_file[1], bbox_file[3],
    )

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)

        # Étape 2a — extraire le .zip (peut contenir un .gpkg ou un .7z imbriqué)
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(tmp_path)
            log.info("  Contenu du zip : %s", [m.filename for m in zf.infolist()])

        # Étape 2b — si l'archive contient un .7z (packaging INSEE habituel), l'extraire
        seven_z_files = list(tmp_path.glob("**/*.7z"))
        if seven_z_files:
            log.info("  Archive .7z détectée — extraction avec py7zr …")
            for sz in seven_z_files:
                with py7zr.SevenZipFile(sz, mode="r") as sz_file:
                    sz_file.extractall(path=tmp_path)
                log.info("  → extrait : %s", sz.name)

        gpkg_files = list(tmp_path.glob("**/*.gpkg"))
        if not gpkg_files:
            raise FileNotFoundError(
                "Aucun fichier .gpkg trouvé après extraction. "
                "Vérifier le contenu du zip et adapter le script si le format a changé."
            )
        gpkg_path = gpkg_files[0]
        log.info("  Lecture de %s avec filtre spatial …", gpkg_path.name)

        # geopandas/fiona supporte le paramètre bbox (dans le CRS natif du fichier)
        # pour ne charger en mémoire que les carreaux qui intersectent l'emprise.
        gdf = gpd.read_file(gpkg_path, bbox=bbox_file)

    log.info("  %d carreaux chargés dans l'emprise Toulouse Métropole.", len(gdf))

    # ── 3. Sélection des colonnes ──────────────────────────────────────────────
    available = set(gdf.columns)
    missing   = [c for c in COLUMNS if c not in available]
    if missing:
        log.warning(
            "  Colonnes demandées mais absentes du dataset source : %s", missing
        )
        log.warning(
            "  (Certaines variables bâti peuvent être absentes du fichier 200 m "
            "si elles ne sont publiées qu'à la résolution 1 km.)"
        )

    keep = [c for c in COLUMNS if c in available] + ["geometry"]
    gdf  = gdf[keep].copy()

    # ── 4. Filtrage sur les carreaux habités (ind > 0) ─────────────────────────
    # Les carreaux non habités ou à population inconnue ne sont pas pertinents
    # pour l'analyse de vulnérabilité. En pratique, Filosofi ne publie que les
    # carreaux habités (ind ≥ 1), mais on le garantit ici explicitement.
    n_avant = len(gdf)
    gdf = gdf[gdf["ind"] > 0].reset_index(drop=True)
    n_apres = len(gdf)
    log.info(
        "  Carreaux habités (ind > 0) : %d (sur %d dans l'emprise).",
        n_apres, n_avant,
    )

    # ── 5. Renommage de l'identifiant Inspire → cell_id ───────────────────────
    if "idcar_200m" in gdf.columns:
        gdf = gdf.rename(columns={"idcar_200m": "cell_id"})
    else:
        log.warning(
            "  Colonne 'idcar_200m' absente — vérifier le nom exact dans le fichier source."
        )

    # ── 6. Rapport sur le secret statistique ──────────────────────────────────
    if "i_est_200" in gdf.columns:
        n_imputed = int((gdf["i_est_200"] == 1).sum())
        log.info(
            "  Secret statistique — carreaux imputés (i_est_200 = 1) : %d / %d (%.1f %%).",
            n_imputed, n_apres, 100 * n_imputed / n_apres if n_apres else 0,
        )
        log.info(
            "  Ces carreaux sont conservés : leurs valeurs sont synthétiques mais "
            "fiables pour l'analyse agrégée à l'échelle de la métropole."
        )

    # ── 7. Sauvegarde ──────────────────────────────────────────────────────────
    log.info("  Sauvegarde → %s", output_path)
    gdf.to_file(output_path, driver="GPKG")

    n_cols = len(gdf.columns) - 1  # hors géométrie
    log.info(
        "  ✓ %d carreaux habités, %d variable(s) + géométrie — Filosofi %d.",
        n_apres, n_cols, MILLESIME,
    )

    print()
    print("=" * 64)
    print(f"  Filosofi {MILLESIME} — ingestion terminée")
    print("=" * 64)
    print(f"  Carreaux habités (Toulouse Métropole) : {n_apres}")
    print(f"  Variables retenues : {', '.join(c for c in gdf.columns if c != 'geometry')}")
    print(f"  Sortie : {output_path.relative_to(Path(__file__).parent.parent)}")
    print()


if __name__ == "__main__":
    main()
