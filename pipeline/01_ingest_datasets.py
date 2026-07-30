"""
Tâche A1 — Ingestion des jeux de données ouverts.

Télécharge et sauvegarde bruts (dans data/raw/) les jeux de données suivants :
- vagues-de-chaleur-lieux-rafraichis  (data.toulouse-metropole.fr)
- espaces-verts                      (data.toulouse-metropole.fr)
- piscines                           (data.toulouse-metropole.fr)
- lacs-des-bases-de-loisirs           (data.toulouse-metropole.fr)
- access-erp-vt                      (data.toulouse-metropole.fr)
- réseau cyclable : vérifier d'abord si "aménagements-cyclables" existe (remplace
  reseau-cyclable-et-vert, déprécié en sept. 2026) ; sinon se rabattre sur l'ancien.
- carte-icu                          (observatoire-climat.toulouse-metropole.fr)
- tisseo-gtfs                        (data.toulouse-metropole.fr, fichier zip GTFS statique)

Notes :
- Les portails sont sous OpenDataSoft : l'export direct se fait généralement via
  /api/explore/v2.1/catalog/datasets/{dataset_id}/exports/geojson (à confirmer par script,
  les schémas exacts n'ont pas pu être inspectés en amont car rendus en JavaScript).
- Prévoir une gestion d'erreurs claire (dataset renommé/indisponible) et un log de ce qui a
  été récupéré, avec la date de téléchargement (pour traçabilité, cf. icu_date dans le schéma).

Résultats de la vérification préalable (2026-07-26) :
  - amenagements-cyclables : introuvable sur le portail (total_count=0). La fiche de
    reseau-cyclable-et-vert indique bien qu'il le remplacera, mais le jeu n'est pas encore
    publié. → fallback sur reseau-cyclable-et-vert.
  - carte-icu : 931 enregistrements (1 polygone de 150 m par carreau), scénario unique
    (nuit juin 2024). Le champ `icu` est catégoriel (intervalles texte : "[2;3[", "<2"…),
    pas une valeur continue en °C. Un seul instantané disponible — le pipeline est paramétré
    par ICU_DATE pour absorber de futurs instantanés dès qu'ils seront publiés.
"""

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

# ── Configuration ──────────────────────────────────────────────────────────────

PORTAL = "https://data.toulouse-metropole.fr/api/explore/v2.1/catalog/datasets"
RAW_DIR = Path(__file__).parent.parent / "data" / "raw"

# Seul instantané ICU disponible (nuit juin 2024, résolution 150 m).
# Le dataset ne contient pas de champ date par enregistrement ; valeur issue des métadonnées.
# Ce paramètre est propagé dans le manifest pour être repris par les étapes suivantes.
ICU_DATE = "2024-06-01T22:30:00+02:00"

# Datasets téléchargés via l'export GeoJSON standard OpenDataSoft
DATASETS_GEOJSON = [
    ("vagues-de-chaleur-lieux-rafraichis", "lieux_rafraichis.geojson"),
    ("espaces-verts",                      "espaces_verts.geojson"),
    ("piscines",                           "piscines.geojson"),
    ("lacs-des-bases-de-loisirs",          "lacs_bases_loisirs.geojson"),
    ("access-erp-vt",                      "access_erp.geojson"),
    ("carte-icu",                          "carte_icu.geojson"),
]

# Réseau cyclable — ordre de priorité (premier disponible gagne)
# amenagements-cyclables (BNAC) est préféré mais n'est pas encore publié (vérifié 2026-07-26).
# reseau-cyclable-et-vert est déprécié, désactivation prévue septembre 2026.
CYCLABLE_CANDIDATES = [
    ("amenagements-cyclables",  "reseau_cyclable.geojson"),
    ("reseau-cyclable-et-vert", "reseau_cyclable.geojson"),
]

# GTFS Tisséo — export alternatif zip (pas un export GeoJSON)
GTFS_EXPORT_ID = "utf_8tisseo_gtfs_v2_zip"
GTFS_FILENAME  = "tisseo_gtfs.zip"


# ── Logging ────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)


# ── Helpers ────────────────────────────────────────────────────────────────────

def probe_dataset(dataset_id: str) -> int | None:
    """
    Vérifie si un dataset existe sur le portail.
    Retourne son nombre de records si disponible, None sinon.
    """
    url = f"{PORTAL}/{dataset_id}"
    try:
        r = requests.get(url, timeout=(10, 30))
        if r.status_code == 200:
            return r.json().get("metas", {}).get("default", {}).get("records_count")
        return None
    except requests.RequestException:
        return None


def download_geojson(dataset_id: str, dest: Path) -> int:
    """
    Télécharge l'export GeoJSON complet d'un dataset OpenDataSoft et le sauvegarde.
    Retourne le nombre de features.
    Lève une exception en cas d'erreur HTTP ou de timeout.
    """
    url = f"{PORTAL}/{dataset_id}/exports/geojson"
    log.info("  GET %s", url)
    r = requests.get(url, timeout=(10, 300), stream=True)
    r.raise_for_status()

    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "wb") as f:
        for chunk in r.iter_content(chunk_size=65536):
            f.write(chunk)

    with open(dest, encoding="utf-8") as f:
        data = json.load(f)
    return len(data.get("features", []))


def download_binary(url: str, dest: Path) -> int:
    """
    Télécharge un fichier binaire en streaming.
    Retourne la taille en octets.
    """
    log.info("  GET %s", url)
    r = requests.get(url, timeout=(10, 300), stream=True)
    r.raise_for_status()

    dest.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    with open(dest, "wb") as f:
        for chunk in r.iter_content(chunk_size=65536):
            f.write(chunk)
            size += len(chunk)
    return size


# ── Main ───────────────────────────────────────────────────────────────────────

def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    downloaded_at = datetime.now(timezone.utc).isoformat()
    manifest: dict = {"downloaded_at": downloaded_at, "icu_date": ICU_DATE, "datasets": {}}
    summary: list[tuple[str, str, str]] = []

    # ── 1. Jeux de données GeoJSON standard ────────────────────────────────────
    for dataset_id, filename in DATASETS_GEOJSON:
        log.info("[%s]", dataset_id)
        dest = RAW_DIR / filename
        try:
            n = download_geojson(dataset_id, dest)
            entry: dict = {
                "file": filename,
                "features": n,
                "downloaded_at": downloaded_at,
            }
            if dataset_id == "carte-icu":
                # Scénario unique : 931 polygones de 150 m, nuit juin 2024.
                # Champ `icu` catégoriel (intervalles texte). Pas de champ date par feature.
                entry["icu_date"] = ICU_DATE
                entry["note"] = (
                    "Scénario unique (nuit juin 2024, résolution 150 m). "
                    "Champ `icu` catégoriel (intervalles texte, ex. \"[2;3[\"). "
                    "icu_date à propager aux étapes suivantes."
                )
                log.info(
                    "  → %d polygones ICU | scénario : %s | champ icu : catégoriel (intervalles texte)",
                    n, ICU_DATE,
                )
            else:
                log.info("  → %d features", n)
            manifest["datasets"][dataset_id] = entry
            summary.append((dataset_id, "OK", f"{n} features"))
        except Exception as exc:
            log.error("  ✗ Échec : %s", exc)
            manifest["datasets"][dataset_id] = {"file": filename, "error": str(exc)}
            summary.append((dataset_id, "ERREUR", str(exc)))

    # ── 2. Réseau cyclable (avec fallback) ─────────────────────────────────────
    log.info("[réseau cyclable]")
    cyclable_ok = False
    for dataset_id, filename in CYCLABLE_CANDIDATES:
        log.info("  Sondage %s …", dataset_id)
        count = probe_dataset(dataset_id)
        if count is None:
            log.info("  %s : introuvable sur le portail.", dataset_id)
            continue

        is_deprecated = dataset_id == "reseau-cyclable-et-vert"
        if is_deprecated:
            log.warning(
                "  amenagements-cyclables introuvable → fallback sur %s "
                "(%d records, jeu déprécié, désactivation sept. 2026).",
                dataset_id, count,
            )
        else:
            log.info("  %s trouvé (%d records).", dataset_id, count)

        dest = RAW_DIR / filename
        try:
            n = download_geojson(dataset_id, dest)
            entry = {
                "dataset_id": dataset_id,
                "file": filename,
                "features": n,
                "deprecated": is_deprecated,
                "downloaded_at": downloaded_at,
            }
            if is_deprecated:
                entry["note"] = (
                    "Jeu déprécié. À remplacer par amenagements-cyclables (schéma BNAC) "
                    "dès que ce dernier sera publié sur le portail."
                )
            manifest["datasets"]["reseau_cyclable"] = entry
            label = f"{dataset_id} (⚠ déprécié)" if is_deprecated else dataset_id
            summary.append((label, "OK", f"{n} features"))
            log.info("  → %d features", n)
            cyclable_ok = True
            break
        except Exception as exc:
            log.error("  ✗ Échec pour %s : %s", dataset_id, exc)

    if not cyclable_ok:
        log.error("  Aucun jeu de données cyclable disponible.")
        manifest["datasets"]["reseau_cyclable"] = {"error": "Aucun dataset disponible"}
        summary.append(("réseau cyclable", "ERREUR", "Aucun dataset disponible"))

    # ── 3. GTFS Tisséo ─────────────────────────────────────────────────────────
    log.info("[tisseo-gtfs]")
    gtfs_url = f"{PORTAL}/tisseo-gtfs/alternative_exports/{GTFS_EXPORT_ID}"
    dest = RAW_DIR / GTFS_FILENAME
    try:
        size_bytes = download_binary(gtfs_url, dest)
        manifest["datasets"]["tisseo-gtfs"] = {
            "file": GTFS_FILENAME,
            "size_bytes": size_bytes,
            "downloaded_at": downloaded_at,
            "note": (
                "GTFS actuel (non daté juin 2024). À traiter comme scénario de référence, "
                "pas une reconstitution historique exacte — cf. docs/etape2_specs_techniques.md §7."
            ),
        }
        log.info("  → %s (%.1f Mo)", GTFS_FILENAME, size_bytes / 1_000_000)
        summary.append(("tisseo-gtfs", "OK", f"{size_bytes / 1_000_000:.1f} Mo"))
    except Exception as exc:
        log.error("  ✗ Échec GTFS : %s", exc)
        manifest["datasets"]["tisseo-gtfs"] = {"file": GTFS_FILENAME, "error": str(exc)}
        summary.append(("tisseo-gtfs", "ERREUR", str(exc)))

    # ── 4. Sauvegarde du manifest ───────────────────────────────────────────────
    manifest_path = RAW_DIR / "manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    log.info("Manifest écrit : %s", manifest_path)

    # ── 5. Récapitulatif ───────────────────────────────────────────────────────
    print()
    print("=" * 64)
    print(f"  Ingestion terminée — {downloaded_at}")
    print("=" * 64)
    col = max(len(name) for name, _, _ in summary) + 2
    for name, status, detail in summary:
        icon = "✓" if status == "OK" else "✗"
        print(f"  {icon}  {name:<{col}} {detail}")
    print()

    errors = [r for r in summary if r[1] != "OK"]
    if errors:
        sys.exit(f"{len(errors)} erreur(s) lors de l'ingestion — voir les logs ci-dessus.")


if __name__ == "__main__":
    main()
