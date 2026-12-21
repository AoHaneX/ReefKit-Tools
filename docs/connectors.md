# Connecteurs

## Ce que déclare un connecteur

| Élément | Où |
| --- | --- |
| identifiant, nom, plage de versions prises en charge, description CLI | attributs de la classe (`id`, `name`, `compatible`, `cli`) |
| état et version | `probe()` : `available`, `not_installed`, `disabled`, `not_configured`, `incompatible`, `connection_error` |
| outils MCP et commandes CLI | `tools()` : chaque `ToolSpec` (nom, description, paramètres Pydantic, permission `read`/`write`, fonction) ; la CLI appelle les mêmes outils |
| permissions et dépendances | `read_only`, `enabled` et les réglages de sa section de configuration |

`reefkit-tools connectors list` montre l'état, la version et les outils de chacun.

## Shrimp'It

**Pilote** `shrimpit-mcp` (serveur MCP stdio de Shrimp'It) en sous-processus, avec `--allow-dir` = vos dossiers autorisés.
Versions prises en charge : `>=1.3,<2` (lue avec `shrimpit-mcp --version`, puis contrôlée à la connexion).

**Détection** : réglage `shrimpit.command` (liste : programme et arguments) ; sinon `shrimpit-mcp.exe` à côté de
l'installation que ReefKit Launcher a enregistrée (`state.json`, ou clé de désinstallation Inno), sinon dans le `PATH`.
En développement : `reefkit-tools config set shrimpit.command '["<python>", "-m", "shrimpit.mcp_server"]'`.

**À savoir** : le programme `ShrimpIt.exe` du launcher **ne contient pas** le serveur MCP (il est distribué à part, en ZIP
ou `.mcpb`). Tant que ce n'est pas changé, il faut le placer à côté de l'application ou dans le `PATH`.
Garanties de Shrimp'It conservées : originaux jamais modifiés, 25 mégapixels en entrée, 400 en sortie, 100 fichiers par appel.

## Claminder

**Pilote** le connecteur MCP officiel, sans client Python ni accès aux bases :

| Mode | Réglages | Détail |
| --- | --- | --- |
| `stdio` (défaut) | `command` (sinon `Claminder.exe --mcp-stdio` détecté par le launcher), `home`, `local_db` | lance le connecteur local avec le jeton dans son environnement |
| `http` | `url` (`https://…/mcp`) | jeton en `Authorization: Bearer` ; `http` accepté pour `localhost` seulement |

Dans les deux modes : `token_env` = nom de la variable d'environnement qui contient le jeton `clm_…`.
Versions prises en charge : `>=0.1,<1`. Lecture seule par défaut : `config set claminder.read_only false` pour écrire.

Ce qui est exposé : voir [mcp.md](mcp.md#outils). Les erreurs que Claminder renvoie *dans* un résultat (`{"error": …}`,
par exemple `unauthorized`) deviennent de vraies erreurs (`permission_denied` ou `tool_error`). Un jeton refusé au
démarrage du connecteur local se voit comme `connection_error` (Claminder s'arrête) ; le détail est dans
`logs\claminder.log`.

Exemple de mise en route, avec un jeton créé dans Claminder (*Paramètres › Agents IA*) :

```powershell
$env:CLAMINDER_MCP_TOKEN = "clm_…"          # ou variable d'environnement utilisateur, jamais dans un fichier du dépôt
reefkit-tools config set claminder.mode http
reefkit-tools config set claminder.url https://claminder.example.org/mcp
reefkit-tools doctor --deep
```

Pour tester sans votre compte : le dépôt Claminder a `scripts/smoke_mcp_stdio.py` (base et compte fictifs dans un dossier
temporaire) ; `tests/e2e/test_claminder_real.py` fait de même avec ReefKit Tools.

## OctoTap

OctoTap n'a pas encore d'interface sans fenêtre : le connecteur **produit des fichiers** que son importeur officiel
accepte, dans `octotap.workspace` (défaut : `%LOCALAPPDATA%\ReefKit\Tools\octotap\macros`). Aucun lien avec l'application
installée ; l'état est donc toujours `available`.

- **Validation** : copie figée (« vendored ») de `keys.py` et `models.py` d'OctoTap 1.0.0, modules purs sans Qt, donc
  mêmes règles, mêmes limites (5 000 actions, 24 h de délai max, etc.). `scripts/sync-octotap.ps1` la met à jour.
  `tests/e2e/test_octotap_contract.py` vérifie qu'elle est identique aux sources **et** que `AppService.import_macros`
  d'OctoTap (avec `FakeBackend` et un `OCTOTAP_DATA_DIR` temporaire) accepte un fichier produit par ReefKit Tools.
- **Format** : `{"format": "octotap.macros", "version": 1, "macros": [...]}` ; un fichier = une macro, un export = plusieurs.
- **« Une macro avec deux secondes entre chaque action »** : `delay_between_actions_ms: 2000` règle l'intervalle fixe de la
  macro (le temps entre deux actions, selon le moteur d'OctoTap).
- **Pas de planification** : l'importeur d'OctoTap ne reprend que les macros ; les planifications ne sont pas produites.
- **Pas de modification de macros existantes dans OctoTap** : ReefKit Tools ne voit que son dossier.
  Pour modifier : `octotap_get_macro`, puis `octotap_save_macro` avec `overwrite=true` et `confirm=true`.

## Maturité

| Connecteur | Vérifié | Pas vérifié | Maturité |
| --- | --- | --- | --- |
| Shrimp'It | 4 opérations sur le **vrai** serveur 1.3.0 (développement), dossiers, originaux intacts, panne et délai de sous-processus | détection via le launcher en conditions réelles ; `shrimpit-mcp.exe` n'est pas livré avec l'application | **élevée côté ReefKit Tools** ; production conditionnée à la distribution de `shrimpit-mcp.exe` |
| Claminder | lecture, proposition, application sur le **vrai** connecteur 0.1.0 avec compte fictif (stdio) ; HTTP + jeton sur un serveur factice | HTTP contre le vrai serveur ; OAuth ; l'exe `Claminder.exe --mcp-stdio` ; application non publiée | **moyenne** (bêta) |
| OctoTap | validation = règles d'OctoTap ; importeur officiel accepte les fichiers (FakeBackend) | import dans l'application graphique ; exécution (hors périmètre) | **partielle par conception** : fichiers seulement |

## Ajouter une application

Exemple : SquidLink. Trois points d'entrée, aucun changement du cœur :

1. **Réglages** : dans `core/configuration.py`, ajouter `class SquidlinkConfig(ConnectorConfig)` et un champ `squidlink` dans
   `ConnectorsConfig`.
2. **Connecteur** : `connectors/squidlink.py`, une classe qui hérite de `Connector` (`id = "squidlink"`) avec `probe()` et
   `tools()`. Selon l'application :
   - elle a un serveur MCP : s'inspirer de `shrimpit.py` (`McpHost` + `StdioServerParameters`) ;
   - elle n'en a pas : produire des fichiers, comme `octotap/`, ou lui en faire exposer un d'abord.
3. **Enregistrement** : l'ajouter à `connector_classes()` dans `core/registry.py`.

Chaque outil : nom préfixé (`squidlink_…`), description courte, paramètres Pydantic avec `extra="forbid"`, permission
`read` ou `write`. Toute écriture doit passer par la confirmation de l'application, ou par `confirm=true` si
l'application n'en a pas. Ajouter ensuite : un faux serveur dans `tests/fakes/`, les tests d'états et de permissions
(copier `tests/test_shrimpit.py`), une ligne dans les tableaux de [mcp.md](mcp.md) et de ce document, et une entrée dans la
CLI (`_squidlink()` dans `cli.py`, qui doit seulement construire `(outil, arguments)`).
