# Toulouse + Fraîche — Pièges à chaleur

Cartographie des zones de Toulouse Métropole où il est le plus difficile d'échapper aux îlots de
chaleur urbains, en croisant exposition à la chaleur, accessibilité (marche/vélo/transport en
commun) aux points frais, et vulnérabilité de la population.

## Où trouver quoi

- `docs/etape1_collecte.md` — recherche initiale et définition du problème.
- `docs/etape2_specs_techniques.md` — architecture retenue.
- `docs/etape3_specs_dev.md` — **découpage des tâches de développement + guide d'utilisation de
  Claude Code**. Commencez par là.
- `docs/schema_geojson.md` — le contrat de données entre le pipeline et l'application web.
- `webapp-mockup/index.html` — maquette d'interface déjà validée (données fictives).
- `pipeline/` — scripts Python du pipeline de données (squelettes à implémenter, un par tâche).
- `webapp/` — destination de l'application finale (à construire à partir de la maquette).
- `CLAUDE.md` — contexte persistant lu automatiquement par Claude Code.

## Démarrer

```bash
pip install -r requirements.txt --break-system-packages   # ou dans un venv
cd toulouse-fraiche
claude
```

Voir `docs/etape3_specs_dev.md` pour la suite (installation de Claude Code si besoin, ordre des
tâches, prompts prêts à l'emploi).
