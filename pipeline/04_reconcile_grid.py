"""
Tâche A4 — Réconciliation de grille : carte ICU (150 m) → grille INSEE (200 m).

Principe (voir docs/etape2_specs_techniques.md §2) : interpolation surfacique pondérée. Pour
chaque carreau INSEE 200 m, la valeur ICU retenue est la moyenne des carreaux ICU 150 m
intersectés, pondérée par l'aire d'intersection.

Approche recommandée avec geopandas :
1. `gpd.overlay(carreaux_icu, carreaux_insee, how="intersection")` pour obtenir les polygones
   d'intersection.
2. Calculer l'aire de chaque polygone d'intersection.
3. Grouper par carreau INSEE, faire une moyenne pondérée par l'aire.

Sortie attendue : les carreaux INSEE 200 m enrichis d'une colonne `exposition_brute` (valeur ICU
rééchantillonnée) puis, après normalisation sur l'étendue observée, `exposition` (0-1).

Ne pas oublier de conserver `icu_date` (horodatage du scénario ICU utilisé) sur chaque carreau,
même si une seule valeur est disponible pour l'instant — cf. CLAUDE.md.

TODO (Claude Code) : implémenter la réconciliation, documenter en commentaire la formule de
normalisation retenue pour `exposition`.
"""

# TODO: implémenter.
