# ReefKit Bridge — règles pour les agents

- Ce dossier est un dépôt Git indépendant. Ne jamais lancer `git init` à la racine de `!BlueShrimp` ou de `Reefkit`.
- Ne pas modifier les dépôts voisins (`Shrimpit`, `Claminder`, `OctoTap`, `reefkit`) : documenter le changement
  nécessaire dans `docs/launcher-integration.md` ou `docs/connectors.md`.
- Aucun chemin absolu propre à ce PC dans le code ou la documentation distribuée. Les tests `e2e` retrouvent les dépôts
  voisins par chemin relatif et se sautent s'ils sont absents.
- Aucun secret (jeton, mot de passe, adresse privée) dans le dépôt, les journaux, les exemples ou les réponses MCP.
- Commentaires du code en anglais ; documentation utilisateur en français.
- Une seule implémentation par fonctionnalité : la CLI et MCP passent par `Bridge.call_tool`.
- Aucun outil ne doit permettre d'exécuter une commande, du code, ou de modifier les permissions.
- Commits : `feat|fix|chore: phrase` en anglais, sans mention d'outil d'IA. Ne pas commiter ni pousser sans demande.
  Ne jamais commiter de rapport d'audit.

## Commandes

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev,build]"
powershell -NoProfile -File .\scripts\check.ps1          # lint + tests (ajouter -Fast pour sauter les e2e)
powershell -NoProfile -File .\scripts\build_windows.ps1  # exécutable, ZIP, SHA256SUMS.txt
```

## Où modifier quoi

| Besoin | Fichier |
| --- | --- |
| Ajouter une application | [docs/connectors.md](docs/connectors.md#ajouter-une-application) |
| Changer un réglage ou son défaut | `src/reefkit_bridge/core/configuration.py` |
| Permissions, états, appel d'un outil | `src/reefkit_bridge/core/registry.py` |
| Numéro de version | `src/reefkit_bridge/__init__.py` (seule source) |
| Mettre à jour la copie des modèles OctoTap | `scripts/sync-octotap.ps1` |
