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

**Installation par le launcher** : à partir de la version de Shrimp'It qui livre son serveur MCP dans l'application, le
fichier est `mcp\shrimpit-mcp.exe` à côté de `ShrimpIt.exe` ; ReefKit Tools le trouve sans réglage. Une version de
Shrimp'It plus ancienne n'a pas ce fichier : `doctor` dit alors « non installé » (voir `shrimpit.command` pour pointer
ailleurs). Le serveur MCP seul reste disponible à part (`ShrimpIt-MCP-vX.Y.Z-win64.zip`).
Garanties de Shrimp'It conservées : originaux jamais modifiés, 25 mégapixels en entrée, 400 en sortie, 100 fichiers par appel.

## CoralPick

**Demande à CoralPick** (`CoralPick.exe --api requête.json réponse.json`) : ReefKit Tools ne contient aucun calcul de
couleur. CoralPick 1.1.0 ou plus (`>=1.1,<2`), lu dans `_internal\coralpick\assets\agent.json` à côté de l'exécutable : une
version plus ancienne n'est **jamais lancée**, elle apparaît `incompatible`.

**Détection** : réglage `coralpick.command` (développement : `["<python>", "-m", "coralpick"]`) ; sinon `CoralPick.exe` de
l'installation enregistrée par le launcher ou par son installeur, sinon dans le `PATH`.

| Situation | Effet d'une écriture |
| --- | --- |
| CoralPick ouvert | la demande passe par son tube local : la fenêtre applique, affiche et enregistre elle-même |
| CoralPick fermé | `settings.json` est mis à jour sous un verrou que la fenêtre prend aussi en s'ouvrant |
| CoralPick jamais ouvert | refus explicite : ouvrez-le une fois (un assistant du Microsoft Store écrirait dans une copie privée) |
| `settings.json` illisible | refus : il n'est jamais remplacé par les valeurs par défaut |

Une palette contient 10 couleurs au plus. Remplacer une palette ou un fichier, ou charger par-dessus des couleurs non
enregistrées, renvoie `needs_confirmation` sans rien faire tant que `confirm` n'est pas donné. Images et exports doivent
être dans un dossier autorisé (`config add-dir`, les mêmes que pour Shrimp'It). Extraction : pixels transparents ignorés,
couleurs proches (ΔE 2000 < 8) réunies, proportion = part réelle de l'image (la somme peut être inférieure à 100 %).

## SardiPing

**Demande à SardiPing** (`SardiPing.exe --api requête.json réponse.json`) : ReefKit Tools ne mesure rien, il interroge
**l'application qui tourne** (une seule surveillance, une seule base, une seule file de tests). SardiPing 1.0.0 ou plus
(`>=1.0,<2`), lu dans `_internal\sardiping\assets\agent.json` à côté de l'exécutable : une version sans ce fichier n'est
**jamais lancée**, elle apparaît `incompatible`.

**Détection** : réglage `sardiping.command` (développement : `["<python>", "-m", "sardiping"]`, sondé par `app.status`, sans
démarrer l'application) ; sinon `SardiPing.exe` de l'installation enregistrée par le launcher (clé `sardiping`) ou par son
installeur (AppId `{6CF2534F-AE91-4B01-86B8-D05B77311BB1}`), sinon dans le `PATH`. `doctor --deep` appelle `app.status`.

| Situation | Effet d'une demande |
| --- | --- |
| SardiPing ouvert (fenêtre ou zone de notification) | la demande passe par son canal local (réservé au même utilisateur Windows) |
| SardiPing fermé, `sardiping.start_app` vrai (défaut), connecteur pas en lecture seule | il est démarré en arrière-plan, **hors du processus de l'assistant** : fermer la connexion n'arrête pas la surveillance ; la réponse porte `app_started: true`. Un SardiPing qui vient de démarrer n'a pas d'historique |
| SardiPing fermé, démarrage interdit | erreur `unavailable` |
| `sardiping_status`, `_test_result`, `_restart_result`, `_test_cancel` | ne démarrent jamais SardiPing : ils parlent de ce qui tournait |
| « Assistants IA » décoché dans les Réglages de SardiPing | `permission_denied` (case cochée par défaut ; un assistant ne peut pas la modifier) |
| Un SardiPing trop ancien pour un outil | `unavailable` avec « Update SardiPing » (la 1.0.0 n'a pas `_apps`, `_adapters`, `_restart`) |

**Outils** (17, un par opération de SardiPing) :

| Outil | Rôle | Écriture |
| --- | --- | --- |
| `sardiping_status` | tourne-t-il, version, test en cours, limites accordées aux assistants | non |
| `sardiping_network` | état maintenant, latence, pertes, DNS, HTTPS ; débit **utilisé** et dernier débit **mesuré** (jamais mélangés) | non |
| `sardiping_usage` | débit utilisé moyen et pic sur 10 s à 1 h | non |
| `sardiping_volume` | octets reçus et envoyés par toute la connexion (jusqu'à 60 jours), d'après le compteur de Windows | non |
| `sardiping_apps` | octets par programme (nom seulement, jamais le chemin), part, connexions ; 1 h à 30 jours ; **~20 s la première fois** (plus si Windows est occupé : redemander) | non |
| `sardiping_latency` `_outages` `_speed_history` `_statistics` | latence, pannes, tests passés, disponibilité et moyennes | non |
| `sardiping_adapters` | cartes réseau que Windows connaît (sans adresse) | non |
| `sardiping_diagnose` `_speedtest` `_download` | lancent une opération (utilise des données, plafonds de l'utilisateur) ; rendent un identifiant à suivre avec `sardiping_test_result` | oui |
| `sardiping_test_result` `_test_cancel` | avancement ; annulation de **son propre** test seulement | non / oui |
| `sardiping_restart` | redémarre les cartes d'une portée (`wired`, `wifi`, `all`) ou **une carte par son nom exact** ; suivre avec `sardiping_restart_result` | oui |

**Le redémarrage des cartes** est le seul outil qui touche à Windows, et il coupe la connexion. Garde-fous, tous dans
SardiPing : réglage « Autoriser un assistant à redémarrer les cartes réseau » **décoché par défaut** (`permission_denied`
sinon, avec la marche à suivre pour l'utilisateur), refus pendant un test de débit ou un autre redémarrage, carte réelle
listée par Windows seulement, et **invite de Windows sur l'écran de l'utilisateur** à chaque fois (l'assistant ne peut pas la
valider ; refusée, le résultat est `denied`). ReefKit Tools y ajoute le mode essai (`--dry-run`) et la lecture seule.
Résultat de `sardiping_restart_result` : `ok`, `down` (redémarrée mais pas revenue après 30 s), `denied`, `timeout`,
`busy`, `none` (aucune carte de ce type : rien demandé à Windows), `failed`.

**Opérations longues** : `diagnose`, `speedtest` et `download` rendent tout de suite `{"id","state":"running","poll_with":…}` ;
l'assistant interroge `sardiping_test_result` jusqu'à `done`, `failed` ou `cancelled`. Le test continue si l'assistant se
déconnecte. **Lectures lentes** (`volume`, `apps`, `adapters`) : Windows PowerShell, une trentaine de secondes la première
fois ; le délai du connecteur (120 s) les couvre.

**Réglages** (`sardiping.*`) : `enabled`, `read_only` (faux par défaut : en lecture seule, les cinq outils actifs
disparaissent et un SardiPing fermé n'est pas démarré), `timeout_s` (120), `start_app` (vrai), `command` (développement).
Aucun dossier : aucun outil ne lit ni n'écrit de fichier.

## Manta Layers

**Pilote** `mantalayers-mcp` (serveur MCP stdio de Manta Layers, qui utilise le modèle et le moteur de rendu de l'éditeur
sans fenêtre) avec `--allow-dir` = vos dossiers autorisés, et `--read-only` tant que le connecteur est en lecture seule.
ReefKit Tools ne lit ni n'écrit lui-même de fichier `.manta`. Versions prises en charge : `>=1.3,<2`.

**Outils** : 19, tous préfixés `mantalayers_` (inspection, plan et application d'un lot d'opérations, aperçus, exports,
variantes). La liste est un **catalogue généré** (`connectors/mantalayers_catalog.py`, produit par
`scripts/sync_mantalayers.py` depuis le serveur) : elle est connue sans démarrer Manta Layers, et un test `e2e` échoue si
elle diffère du vrai serveur. Les paramètres sont contrôlés ici (champs connus et obligatoires) puis par le serveur
(types, bornes, propriétés inconnues refusées).

**Réglages** (`mantalayers.*`) : `enabled`, `read_only` (**vrai par défaut**),
`timeout_s` (120), `command` (développement). Dossiers : ceux de `reefkit-tools config add-dir <dossier>`, communs à toutes
les applications. Écriture : `reefkit-tools connectors read-only mantalayers off`.

**Détection** : `mantalayers.command` ; sinon `mcp\mantalayers-mcp.exe` à côté de `MantaLayers.exe` (état du launcher, puis
registre Inno Setup). Sans ce fichier (Manta Layers antérieur à 1.3.0) : « non installé ». Le diagnostic profond
(`doctor --deep`) vérifie aussi la version du serveur en marche et la version du contrat d'outils.

**Aperçus** : `mantalayers_render_preview`, `_render_layer` et `_render_region` renvoient une image **PNG** (contenu
`image` MCP, 2048 px au plus, 1,5 Mo au plus) en plus du JSON ; les autres connecteurs ne sont pas concernés. La CLI n'affiche
pas l'image : elle indique `images_omitted`, et `mantalayers preview -o fichier.png` écrit le PNG dans un dossier autorisé.

**Chemins vérifiés ici** : les arguments `source`, `template`, `path`, `paths` (lecture) et `output`, `output_dir` (écriture),
à toute profondeur (donc aussi dans les opérations), sont rendus absolus, résolus (liens et jonctions) et refusés hors
des dossiers autorisés *avant* d'appeler le serveur. Un test vérifie que chaque champ de chemin du catalogue est couvert.
`--dry-run` force `confirm=false` : le serveur décrit sans écrire.

**Ce que fait la CLI** : `mantalayers info | inspect | validate | layout | animation | layers | plan | apply | create |
preview | export`, plus `call <outil> --args '{…}'` pour tout le reste (voir [cli.md](cli.md)).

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

Pour tester sans votre compte : `tests/e2e/test_claminder_real.py` crée une base et un compte fictifs dans un dossier
temporaire, puis exerce le **vrai** connecteur de Claminder en stdio (lecture, proposition, application, jeton refusé)
et le **vrai** serveur HTTP de Claminder sur `127.0.0.1` (mode `http`, jeton Bearer valide puis refusé).

ReefKit Tools ne contourne jamais les services de Claminder : c'est le lot proposé (`propose_changes`) puis appliqué
(`apply_proposal`, ou d'un coup avec `preapproved` quand l'utilisateur a prévalidé dans sa demande) qui fait foi, avec la clé d'idempotence de Claminder. Claminder n'est pas encore publié : sur un PC où il n'est pas
installé, il n'apparaît ni dans les connecteurs, ni dans le diagnostic, ni dans l'aide de la CLI.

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
- **Modifier une macro du dossier de ReefKit Tools** : `octotap_get_macro`, puis `octotap_save_macro` avec `overwrite=true`
  et `confirm=true`.
- **Lire votre vrai profil OctoTap (facultatif, désactivé par défaut)** : `reefkit-tools config set octotap.profile_read true`
  ajoute `octotap_list_profile_macros` et `octotap_get_profile_macro`. La lecture ne fait que lire `macros.json`
  (`%LOCALAPPDATA%\BlueShrimp\OctoTap`, ou `octotap.profile_dir`, ou `OCTOTAP_DATA_DIR`) ; elle refuse un fichier d'un format
  plus récent ou illisible **sans le mettre en quarantaine** comme le fait OctoTap, donc elle ne peut rien modifier
  (test : empreintes et liste des fichiers inchangées, y compris sur un vrai profil créé par OctoTap avec `FakeBackend`).
  Les macros peuvent contenir du texte saisi : n'activez cette option que si vous acceptez que votre assistant le lise.
  Pour modifier une macro du profil, l'assistant en enregistre une **copie modifiée** dans le dossier de ReefKit Tools,
  que vous importez dans OctoTap : le profil n'est jamais écrit.

### Étude : une CLI ou une interface locale pour OctoTap

Ce qu'il faudrait pour lire **et écrire** le profil et planifier, sans fichiers à importer (constats tirés de la lecture
du code d'OctoTap 1.0.0, non exécutés) :

| Sujet | Constat | Conséquence |
| --- | --- | --- |
| Point d'entrée | `python -m octotap` n'accepte que `--background` et `--self-test` ; pas de `--version` ni de commandes | une CLI sans Qt (`octotap.cli`) construisant `AppService(FakeBackend(), dossier)` est la voie la plus simple |
| Verrou | seule l'interface est protégée (mutex nommé par dossier de données) ; les fichiers JSON n'ont pas de verrou | une écriture par la CLI pendant que l'interface est ouverte serait **perdue** (l'interface réécrit tout le fichier) : refuser d'écrire si le mutex existe |
| Lecture | `Collection.load()` copie en `*.corrupt-*.json` un fichier illisible ou plus récent | la CLI doit lire sans cette copie (c'est ce que fait la lecture de ReefKit Tools) |
| Format plus récent | il est mis en quarantaine puis **écrasé** à la sauvegarde suivante | à corriger côté OctoTap avant tout accès en écriture |
| Planification | `schedules.json`, refusée par le service pour la cible « fenêtre active » | possible seulement via le service d'OctoTap ; non proposée par ReefKit Tools |
| Distribution | l'exécutable est « fenêtre » (`console=False`) | un second exécutable console, ou un script, plutôt qu'un drapeau `--cli` |

Tant que ces points ne sont pas traités dans OctoTap, ReefKit Tools reste en **lecture seule sur le profil** et écrit des
fichiers à importer. Aucune macro n'est jamais exécutée par ReefKit Tools.

## Maturité

| Connecteur | Vérifié | Pas vérifié | Maturité |
| --- | --- | --- | --- |
| Shrimp'It | 4 opérations sur le **vrai** serveur, dossiers, originaux intacts, panne et délai de sous-processus ; détection et conversion avec le `mcp\shrimpit-mcp.exe` d'une archive Shrimp'It extraite comme le fait le launcher | installation par le launcher d'une release publiée de Shrimp'It qui contient ce fichier | **élevée** ; détection sans réglage à partir de Shrimp'It 1.4.0 |
| Manta Layers | création, inspection, plan, aperçu (image MCP), application dans une **nouvelle** version et export PNG sur le **vrai** serveur, dossier avec espaces et accents, refus hors dossier, serveur lancé en lecture seule ; contrat identique au serveur ; pannes, délai, sortie parasite et contrat différent avec un faux serveur | `mantalayers-mcp.exe` compilé et installé par le launcher (avec Python absent) ; client MCP réel d'un assistant recevant l'image | **élevée** côté logique, **à confirmer** côté installation |
| Claminder | lecture, proposition, application sur le **vrai** connecteur avec compte fictif (stdio), puis HTTP + jeton Bearer sur le **vrai** serveur en local | OAuth ; l'exe `Claminder.exe --mcp-stdio` ; serveur distant réel ; application non publiée | **moyenne** (bêta) |
| CoralPick | scénarios complets par MCP et CLI contre le **vrai** CoralPick et les deux exécutables construits, fenêtre ouverte et fermée | session avec un assistant réel ; fenêtre affichée à l'écran ; installeur | **élevée** ; demande CoralPick 1.1.0 ou plus |
| SardiPing | contre le **vrai** SardiPing (sans fenêtre, profil temporaire), démarré par la requête puis conservé après la fin de la session MCP : lectures (état, pannes, statistiques, débit utilisé), cartes réseau, consommation par programme (aucun chemin dans la réponse), diagnostic suivi jusqu'à son résultat, redémarrage **refusé** tant que le réglage est décoché (rien n'est redémarré) ; les 17 outils, le contrat et les erreurs avec un faux SardiPing | **redémarrage réel d'une carte avec l'invite de Windows** ; test de débit et téléchargement réels (non lancés) ; assistant réel ; SardiPing 1.0.0 publié n'a pas les outils `_apps`, `_adapters`, `_restart` ; deux « réponse illisible » passagères du canal local de SardiPing pendant la mise au point, jamais revues depuis (plus de 30 exécutions de ce test, dont 23 avec le canal tracé, et ~190 requêtes à froid dont sous charge maximale) : cause non trouvée ; la lecture par programme, elle, dépassait 90 s deux fois sur sept et a été accélérée côté SardiPing | **élevée** côté logique, **à confirmer** côté redémarrage réel |
| OctoTap | validation = règles d'OctoTap ; importeur officiel accepte les fichiers (FakeBackend) ; lecture d'un vrai profil créé par OctoTap, sans le modifier | import dans l'application graphique ; écriture dans le profil ; planification | **partielle par conception** : fichiers à importer, profil en lecture seule |

## Ajouter une application

Le cœur ne change pas : on ajoute un réglage, un connecteur et une ligne d'enregistrement.

```mermaid
flowchart TD
    A{"L'application expose-t-elle<br/>un serveur MCP ou une CLI ?"}
    A -->|"serveur MCP (stdio ou HTTP)"| M["Piloter le serveur : McpHost<br/>(modèle : shrimpit.py, claminder.py)"]
    A -->|"CLI stable avec sortie JSON"| L["Lancer la CLI comme programme séparé,<br/>arguments fixes, jamais de shell"]
    A -->|"rien"| F["Produire des fichiers à importer<br/>(modèle : octotap/) ou demander<br/>à l'application d'exposer une interface"]
    M --> R["connector_classes() dans core/registry.py"]
    L --> R
    F --> R
```

Exemple détaillé : **SquidLink** (supposons qu'il expose un serveur MCP `squidlink-mcp.exe`).

1. **Réglages** : dans `core/configuration.py`.

   ```python
   class SquidlinkConfig(ConnectorConfig):
       command: list[str] | None = None  # explicit launch command (development)


   class ConnectorsConfig(_Base):
       ...
       squidlink: SquidlinkConfig = SquidlinkConfig()
   ```

2. **Connecteur** : `connectors/squidlink.py`.

   ```python
   class SquidlinkConnector(Connector):
       id, name, compatible, cli = "squidlink", "SquidLink", ">=0.1,<1", "Synchronisation ReefKit"

       async def probe(self, deep: bool = False) -> Status: ...  # installé ? version ? configuré ?
       def tools(self) -> list[ToolSpec]:
           return [ToolSpec("squidlink_status", "État de la synchro.", NoParams, "read", self._status)]
   ```

   La détection passe par `discovery.launcher_install("squidlink")` puis `discovery.find_executable(...)` ; un
   serveur MCP est piloté avec `McpHost` (voir `shrimpit.py`).
3. **Enregistrement** : ajouter la classe à `connector_classes()` dans `core/registry.py`.
4. **CLI** : un groupe `squidlink` dans `cli.py` qui se limite à construire `(outil, arguments, "squidlink")`.
5. **Tests** : un faux serveur dans `tests/fakes/` (copier `fake_shrimpit.py`), les états et permissions (copier
   `tests/test_shrimpit.py`), et un test `e2e` contre la vraie application, qui se saute si elle est absente.
6. **Documentation** : une ligne dans les tableaux de [mcp.md](mcp.md) et de ce document, et le nom de l'application
   dans `docs/launcher-integration.md` (applications détectées).

Règles pour chaque outil : nom préfixé (`squidlink_…`), description courte, paramètres Pydantic avec `extra="forbid"`,
permission `read` ou `write`. Toute écriture passe par la confirmation de l'application, ou par `confirm=true` si
elle n'en a pas. Aucun outil n'exécute de commande libre ni ne modifie les permissions.

| Application | Cas | Ce qu'il faut d'abord côté application |
| --- | --- | --- |
| SquidLink | serveur MCP | l'exposer en stdio, avec `--version` |
| JellyTimer | à étudier | une interface sans fenêtre (CLI JSON ou serveur MCP) : sans elle, seulement des fichiers à importer |
| Atelier CV | à étudier | idem ; les exports PDF peuvent rester côté application |
| SharkSearch | à étudier | idem ; lecture seule d'abord |

Ces trois derniers cas sont des pistes, pas des engagements : aucune de ces applications n'a été examinée pour cette version.
