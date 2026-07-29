"""
00_test_r5py.py — Spike de validation de l'environnement r5py.

Test minimal : deux points dans l'hyper-centre de Toulouse (bbox ~300 m autour
du Capitole), mode WALK uniquement, pas de GTFS.

Succès attendu : temps de trajet entre 3 et 10 minutes.
À supprimer ou conserver comme outil de diagnostic après validation.
"""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
import geopandas as gpd
import pandas as pd
from shapely.geometry import Point

# ---------------------------------------------------------------------------
# 1. JAVA_HOME — r5py (via JPype) doit trouver le JDK avant l'import
# ---------------------------------------------------------------------------
JAVA_HOME = "/opt/homebrew/opt/openjdk@21"
if not os.environ.get("JAVA_HOME"):
    os.environ["JAVA_HOME"] = JAVA_HOME
    print(f"[env] JAVA_HOME forcé à : {os.environ['JAVA_HOME']}")
else:
    print(f"[env] JAVA_HOME déjà défini : {os.environ['JAVA_HOME']}")

# Ajouter le bin du JDK au PATH si nécessaire
jdk_bin = Path(os.environ["JAVA_HOME"]) / "bin"
if str(jdk_bin) not in os.environ.get("PATH", ""):
    os.environ["PATH"] = str(jdk_bin) + os.pathsep + os.environ.get("PATH", "")

# ---------------------------------------------------------------------------
# 2. Import r5py (télécharge le jar R5 au premier run si absent)
# ---------------------------------------------------------------------------
print("\n[r5py] Import en cours (peut télécharger le jar R5 au premier run)…")
try:
    import r5py
except Exception as exc:
    print(f"[ERREUR] Impossible d'importer r5py : {exc}")
    sys.exit(1)
print(f"[r5py] Version importée avec succès : {r5py.__version__}")

# ---------------------------------------------------------------------------
# 3. Fichier OSM
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
OSM_PBF = PROJECT_ROOT / "data" / "raw" / "test_hypercentre.osm.pbf"

if not OSM_PBF.exists():
    print(f"[ERREUR] Fichier OSM introuvable : {OSM_PBF}")
    print("  → Lancer d'abord : scripts/download_test_osm.sh")
    sys.exit(1)
print(f"\n[osm] Fichier trouvé : {OSM_PBF} ({OSM_PBF.stat().st_size / 1024:.0f} KB)")

# ---------------------------------------------------------------------------
# 4. Réseau de transport
# ---------------------------------------------------------------------------
print("\n[r5py] Construction du TransportNetwork…")
network = r5py.TransportNetwork(str(OSM_PBF))
print("[r5py] Réseau construit.")

# ---------------------------------------------------------------------------
# 5. Origines / destinations (deux points dans la bbox 43.603-43.606, 1.442-1.447)
# ---------------------------------------------------------------------------
# Place du Capitole (nord-ouest de la bbox)
ORIGIN = {"id": "capitole", "lat": 43.6044, "lon": 1.4438}
# Angle sud-est de la bbox (~400 m à pied)
DEST = {"id": "angle_se", "lat": 43.6032, "lon": 1.4465}

origins = gpd.GeoDataFrame(
    [{"id": ORIGIN["id"]}],
    geometry=[Point(ORIGIN["lon"], ORIGIN["lat"])],
    crs="EPSG:4326",
)
destinations = gpd.GeoDataFrame(
    [{"id": DEST["id"]}],
    geometry=[Point(DEST["lon"], DEST["lat"])],
    crs="EPSG:4326",
)

# ---------------------------------------------------------------------------
# 6. Heure de départ — prochain lundi à 8h (r5py exige une date future)
# ---------------------------------------------------------------------------
today = datetime.now()
days_until_monday = (7 - today.weekday()) % 7 or 7  # au moins le prochain lundi
departure = datetime(today.year, today.month, today.day, 8, 0, 0) + timedelta(days=days_until_monday)
print(f"\n[r5py] Heure de départ : {departure.isoformat()}")

# ---------------------------------------------------------------------------
# 7. Calcul de la matrice de temps de trajet (mode WALK)
# ---------------------------------------------------------------------------
print("[r5py] Calcul TravelTimeMatrix (WALK)…")
computer = r5py.TravelTimeMatrix(
    network,
    origins=origins,
    destinations=destinations,
    departure=departure,
    transport_modes=[r5py.TransportMode.WALK],
    max_time=timedelta(minutes=30),
)
result = computer

# ---------------------------------------------------------------------------
# 8. Affichage du résultat
# ---------------------------------------------------------------------------
print("\n[résultat]")
print(result.to_string(index=False))

travel_time = result["travel_time"].iloc[0]
if pd.isna(travel_time):
    print("\n[AVERTISSEMENT] Résultat NaN — les deux points sont peut-être hors réseau piéton.")
    print("  Vérifier que les coordonnées sont bien dans la bbox du fichier .pbf.")
    sys.exit(1)

print(f"\n[OK] Temps de trajet Capitole → angle SE : {travel_time} minutes")
print("[OK] r5py est opérationnel. Passer à 03_extract_osm.py et 05_compute_travel_times_r5py.py.")
