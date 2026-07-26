"""
Tâche A2 — Ingestion de la population carroyée INSEE (Filosofi 200 m).

Source : https://www.insee.fr/fr/statistiques/7655475?sommaire=7655515

Étapes :
1. Télécharger le fichier carroyé (shapefile ou geopackage) millésime le plus récent disponible
   (2019 au moment des specs — vérifier si un millésime plus récent a été publié depuis).
2. Filtrer sur l'emprise de Toulouse Métropole.
3. Ne conserver que les variables utiles à la vulnérabilité (voir docs/etape2_specs_techniques.md
   §3 et le CLAUDE.md) : ind_65_79, ind_80p, men_pauv, log_av45, log_45_70, log_soc, ind (population
   totale), et les autres jugées pertinentes.
4. Attention au secret statistique : certains carreaux à faible effectif sont imputés
   (indicateur i_est_200) — à documenter, pas forcément à exclure.

Sortie attendue : un GeoDataFrame carreaux 200 m avec identifiant Inspire (cell_id) + variables
retenues, prêt à être fusionné avec la carte ICU rééchantillonnée (tâche A4).

TODO (Claude Code) : implémenter le téléchargement, le filtrage spatial, et la sélection de
colonnes. Documenter le choix final de pondération de la "vulnérabilité" (formule) directement
en commentaire ici, pour que ce soit visible et discutable.
"""

# TODO: implémenter.
