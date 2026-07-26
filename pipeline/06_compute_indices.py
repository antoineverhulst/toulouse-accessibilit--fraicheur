"""
Tâche A6 — Calcul des indicateurs finaux par carreau.

À partir des sorties des tâches A2 (population/vulnérabilité), A4 (exposition) et A5 (temps de
trajet), calcule pour chaque carreau :

- `vulnerabilite` (0-1) : combinaison des variables Filosofi retenues (ind_65_79, ind_80p,
  men_pauv, log_av45...). Formule à documenter explicitement en commentaire (pondération égale
  au départ, ajustable — cf. maquette où ce point a été discuté avec l'utilisateur).
- Le "déficit d'accès" n'est PAS pré-calculé en une seule valeur : on garde walk_min/bike_min/
  transit_min séparés (cf. schéma), c'est l'application web qui les transforme en score selon le
  mode choisi par l'utilisateur — reste cohérent avec la maquette déjà validée.
- Population isolée : pas un champ par carreau, c'est un agrégat calculé côté application (déjà
  implémenté dans la maquette, à reprendre tel quel) à partir de `population` + `walk_min` (ou
  bike_min/transit_min selon le mode) + un seuil éditable.

Sortie attendue : GeoDataFrame carreaux complet, prêt pour l'export (tâche A7).

TODO (Claude Code) : implémenter, en gardant les 3 dimensions (exposition, accès, vulnérabilité)
séparées et calculables indépendamment côté client, conformément à la maquette.
"""

# TODO: implémenter.
