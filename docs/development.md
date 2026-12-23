# Développement

## Mise en place

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev,build]"
```

Python 3.12 minimum (3.12 et 3.13 validés, CI Windows). Dépendances d'exécution : `mcp` (>=2.3,<3, identique à Shrimp'It et Claminder),
`pydantic`, `packaging`. Outils : `pytest`, `ruff`, `pyinstaller` (6.22). Versions installées lors du développement :
mcp 2.4.0, pydantic 2.14.4, anyio 4.16.0, pytest 9.2.0, ruff 0.17.8.

## Vérifier

```powershell
powershell -NoProfile -File .\scripts\check.ps1          # ruff + pytest complet
powershell -NoProfile -File .\scripts\check.ps1 -Fast    # sans les tests e2e
```

| Famille | Fichiers | Ce qu'ils prouvent |
| --- | --- | --- |
| unitaires | `test_configuration`, `test_permissions_and_discovery`, `test_registry` | configuration, chemins, détection, états, permissions, panne isolée |
| connecteurs | `test_shrimpit`, `test_claminder`, `test_coralpick`, `test_octotap` | avec de **faux serveurs MCP** (`tests/fakes/`) : transfert, refus, délais, pannes, arrêt des processus, HTTP + jeton |
| CLI | `test_cli` | codes de sortie, JSON, absence de secrets, simulation |
| session MCP | `test_mcp_session` | un vrai processus, une vraie session stdio avec le client officiel : outils, schémas, erreurs, cohérence avec la CLI, notifications, arrêt |
| e2e | `tests/e2e/` | contre les **vraies** applications voisines (`../Shrimpit`, `../Claminder`, `../OctoTap`, et CoralPick via `CORALPICK_SOURCE`) ; sautés si absentes |

Aucun test ne touche à vos données : `REEFKIT_TOOLS_HOME`, `REEFKIT_HOME` et `LOCALAPPDATA` sont redirigés vers un
dossier temporaire, Claminder utilise une base et un jeton fictifs créés à la volée, OctoTap un `FakeBackend` et un
`OCTOTAP_DATA_DIR` temporaire (le garde-fou d'OctoTap interdit toute injection d'entrée réelle).

Tester l'exécutable compilé : construire, puis

```powershell
$env:REEFKIT_TOOLS_EXE = "$PWD\dist\reefkit-tools.exe"
.venv\Scripts\python -m pytest tests\test_mcp_session.py
```

## Construire

```powershell
powershell -NoProfile -File .\scripts\build_windows.ps1
```

Produit `release\reefkit-tools.exe` (un seul fichier, console), `release\ReefKitTools-vX.Y.Z-win64.zip` (l'exécutable
est à la racine, comme l'attend le launcher) et `release\SHA256SUMS.txt` (`<sha256>  <nom>`, ASCII, fins de ligne LF). La
version vient de `src/reefkit_tools/__init__.py`, seule source.

## Essayer avec les applications voisines

```powershell
reefkit-tools config set shrimpit.command '["C:\\chemin\\Shrimpit\\.venv\\Scripts\\python.exe", "-m", "shrimpit.mcp_server"]'
reefkit-tools config add-dir "$env:TEMP\essai"
```

Pour un essai sans toucher à votre profil : `$env:REEFKIT_TOOLS_HOME = "$env:TEMP\tools-essai"`.

## Journaux

`REEFKIT_TOOLS_LOG=debug` active les journaux de ReefKit Tools (sortie d'erreur, secrets masqués). Les journaux des applications
pilotées sont dans `%LOCALAPPDATA%\ReefKit\Tools\logs\`.

## Mettre à jour les modèles d'OctoTap

```powershell
powershell -NoProfile -File .\scripts\sync-octotap.ps1 -Source ..\OctoTap
```

Puis relancer les tests : le test de contrat compare la copie aux sources.
