"""
Tâche A3 — Extraction d'un extrait OSM (PBF) pour Toulouse Métropole.

r5py a besoin d'un fichier .osm.pbf couvrant la zone d'étude pour construire son réseau de
routage marche/vélo. Source : Geofabrik, extrait Haute-Garonne (département 31, inclut tout
Toulouse Métropole, ~60-80 Mo — bien plus léger que l'Occitanie complète ~300 Mo).

Étapes :
1. Télécharger haute_garonne.osm.pbf si absent (avec progression).
2. Découper sur l'emprise Toulouse Métropole via osmium extract --bbox.
3. Vérifier que le fichier produit est non-vide et logger sa taille.

Pré-requis : osmium-tool installé (brew install osmium-tool).
"""

import logging
import subprocess
import sys
from pathlib import Path

# ── Configuration ──────────────────────────────────────────────────────────────

RAW_DIR = Path(__file__).parent.parent / "data" / "raw"

# Source Geofabrik Midi-Pyrénées (ancienne région pré-2016 incluant Toulouse).
# Geofabrik France utilise encore le découpage des régions pré-2016 (pas "occitanie").
# Le lien `-latest` est un alias redirigé vers le fichier daté le plus récent.
GEOFABRIK_URL = (
    "https://download.geofabrik.de/europe/france/midi-pyrenees-latest.osm.pbf"
)
SOURCE_FILE  = RAW_DIR / "midi_pyrenees.osm.pbf"
OUTPUT_FILE  = RAW_DIR / "toulouse_metropole.osm.pbf"

# Emprise Toulouse Métropole (WGS84) — identique à 02_ingest_population_filosofi.py
# Format osmium extract --bbox : lon_min,lat_min,lon_max,lat_max
TM_BBOX_WGS84 = (1.10, 43.35, 1.75, 43.85)


# ── Logging ────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)


# ── Helpers ────────────────────────────────────────────────────────────────────

MIN_PBF_SIZE_BYTES = 10 * 1024 * 1024  # 10 Mo minimum — un PBF valide est bien plus grand


def download_with_curl(url: str, dest: Path, skip_if_exists: bool = True) -> None:
    """
    Télécharge un fichier avec curl (progress bar intégrée).
    curl gère correctement les User-Agent et les redirections, contrairement à requests
    qui se fait bloquer par Geofabrik.
    Skip si le fichier existe déjà ET est suffisamment grand (> MIN_PBF_SIZE_BYTES).
    """
    if skip_if_exists and dest.exists() and dest.stat().st_size > MIN_PBF_SIZE_BYTES:
        log.info(
            "  Fichier déjà présent (%.1f Mo) — téléchargement ignoré : %s",
            dest.stat().st_size / 1e6, dest.name,
        )
        return

    if dest.exists():
        log.info(
            "  Fichier existant trop petit (%.1f Ko) — suppression et re-téléchargement.",
            dest.stat().st_size / 1024,
        )
        dest.unlink()

    dest.parent.mkdir(parents=True, exist_ok=True)
    log.info("  curl → %s", url)

    cmd = [
        "curl",
        "--location",          # suit les redirections
        "--progress-bar",      # barre de progression simple
        "--output", str(dest),
        url,
    ]
    result = subprocess.run(cmd)
    if result.returncode != 0:
        raise RuntimeError(f"curl a échoué (code {result.returncode}) pour {url}")

    actual_size = dest.stat().st_size
    if actual_size < MIN_PBF_SIZE_BYTES:
        dest.unlink()
        raise RuntimeError(
            f"Fichier téléchargé trop petit ({actual_size / 1024:.0f} Ko) — "
            "probablement une page d'erreur HTML. Vérifier l'URL Geofabrik."
        )
    log.info("  → %s téléchargé (%.1f Mo)", dest.name, actual_size / 1e6)


def run_osmium_extract(source: Path, dest: Path, bbox: tuple) -> None:
    """
    Découpe un fichier .osm.pbf sur une bounding box via osmium extract.
    bbox = (lon_min, lat_min, lon_max, lat_max) en WGS84.
    """
    lon_min, lat_min, lon_max, lat_max = bbox
    bbox_str = f"{lon_min},{lat_min},{lon_max},{lat_max}"

    cmd = [
        "osmium", "extract",
        "--bbox", bbox_str,
        "--output", str(dest),
        "--overwrite",
        str(source),
    ]
    log.info("  Commande : %s", " ".join(cmd))

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        log.error("  osmium stderr : %s", result.stderr)
        raise RuntimeError(
            f"osmium extract a échoué (code {result.returncode}). "
            "Vérifiez que osmium-tool est installé (brew install osmium-tool)."
        )
    if result.stderr:
        log.info("  osmium : %s", result.stderr.strip())


# ── Main ───────────────────────────────────────────────────────────────────────

def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    # ── 1. Téléchargement de la source Haute-Garonne ───────────────────────────
    log.info("[OSM] Téléchargement Haute-Garonne depuis Geofabrik …")
    download_with_curl(GEOFABRIK_URL, SOURCE_FILE)

    log.info(
        "  Source : %s (%.1f Mo)",
        SOURCE_FILE.name,
        SOURCE_FILE.stat().st_size / 1e6,
    )

    # ── 2. Découpage sur l'emprise Toulouse Métropole ──────────────────────────
    log.info("[OSM] Découpage sur l'emprise Toulouse Métropole …")
    log.info(
        "  bbox WGS84 : lon %.2f–%.2f / lat %.2f–%.2f",
        TM_BBOX_WGS84[0], TM_BBOX_WGS84[2],
        TM_BBOX_WGS84[1], TM_BBOX_WGS84[3],
    )

    run_osmium_extract(SOURCE_FILE, OUTPUT_FILE, TM_BBOX_WGS84)

    # ── 3. Vérification du fichier produit ─────────────────────────────────────
    if not OUTPUT_FILE.exists() or OUTPUT_FILE.stat().st_size == 0:
        raise RuntimeError(
            f"Le fichier de sortie est absent ou vide : {OUTPUT_FILE}. "
            "Vérifier les logs osmium ci-dessus."
        )

    size_mb = OUTPUT_FILE.stat().st_size / 1e6
    log.info("  ✓ %s produit (%.1f Mo)", OUTPUT_FILE.name, size_mb)

    if size_mb < 1:
        log.warning(
            "  Fichier très petit (%.1f Mo) — vérifier que la bbox est correcte "
            "et que le fichier source n'est pas corrompu.",
            size_mb,
        )

    print()
    print("=" * 64)
    print("  Extraction OSM — terminée")
    print("=" * 64)
    print(f"  Source     : {SOURCE_FILE.name}  ({SOURCE_FILE.stat().st_size / 1e6:.1f} Mo)")
    print(f"  Sortie     : {OUTPUT_FILE.name}  ({size_mb:.1f} Mo)")
    print(f"  Bbox WGS84 : {TM_BBOX_WGS84}")
    print(f"  Chemin     : {OUTPUT_FILE}")
    print()


if __name__ == "__main__":
    main()
