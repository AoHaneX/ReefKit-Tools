# Interface en ligne de commande

`reefkit-bridge --help` et `reefkit-bridge <commande> --help` donnent l'aide complète (en français).

Options communes, valables avant ou après la commande : `--json` (sortie JSON, y compris pour les erreurs) et
`--dry-run` (simule : valide tout, appelle les outils d'écriture sans rien modifier).

## Codes de sortie

| Code | Sens |
| --- | --- |
| 0 | succès |
| 1 | échec de l'outil ou de certains fichiers (traitement par lots : `failed > 0`), validation qui trouve des problèmes (`valid: false`), erreur interne |
| 2 | usage incorrect de la commande |
| 3 | permission refusée (connecteur désactivé ou en lecture seule, chemin hors des dossiers autorisés) |
| 4 | connecteur indisponible (non installé, non configuré, incompatible) |
| 5 | connexion perdue, impossible, ou délai dépassé |
| 6 | entrée invalide (argument, JSON, nom de fichier) |
| 7 | fichier de configuration invalide |

Sans `--json`, les erreurs vont sur la sortie d'erreur (`Error [code]: message`, puis `Hint:`) ; avec `--json`, elles
sortent sur la sortie standard sous la forme `{"error": {"code", "message", "hint"}}`. Aucune sortie ne contient de jeton.

## Diagnostic et configuration

```powershell
reefkit-bridge doctor [--deep]            # version, configuration, état de chaque connecteur
reefkit-bridge connectors list            # états et outils proposés
reefkit-bridge connectors refresh         # nouvelle détection des applications
reefkit-bridge connectors enable|disable <id>
reefkit-bridge connectors read-only <id> on|off

reefkit-bridge config show | path
reefkit-bridge config set <connecteur.clé> <valeur>     # ex. claminder.url https://…/mcp
reefkit-bridge config unset <connecteur.clé>
reefkit-bridge config add-dir <dossier>                 # autorise un dossier pour Shrimp'It
reefkit-bridge config remove-dir <dossier>
reefkit-bridge config revoke <connecteur>               # désactive et efface ses accès
reefkit-bridge config reset
```

Les valeurs de `config set` sont lues en JSON, sinon comme texte. Une clé inconnue est refusée : un jeton ne peut pas
être enregistré, il n'existe aucune clé pour cela.

## Shrimp'It

```powershell
reefkit-bridge shrimpit info
reefkit-bridge shrimpit compress image.png --quality 80 [--format webp] [-o dossier] [-r]
reefkit-bridge shrimpit convert  image.png --format webp
reefkit-bridge shrimpit resize   image.png --width 1600 [--height 900] [--no-keep-ratio] [--mode photo|illustration]
reefkit-bridge shrimpit upscale  image.png --scale 2 --mode pixel_art
```

Les fichiers de sortie sont de nouveaux fichiers ; les originaux ne sont jamais modifiés. Les chemins relatifs sont
convertis en chemins absolus ; ils doivent se trouver dans un dossier autorisé. `--allow-dir <dossier>` autorise un
dossier pour une seule commande (c'est vous qui le tapez ; un assistant ne peut pas le faire).

## Claminder

```powershell
reefkit-bridge claminder context
reefkit-bridge claminder tasks list [--limit 20] [--fields id,title]
reefkit-bridge claminder tasks search "ReefKit" [--tag x] [--status x]
reefkit-bridge claminder tasks get T7HHUA T2BBBB
reefkit-bridge claminder plan [2026-01-31]
reefkit-bridge claminder birthdays | checklists [nom] | trash | proposals
reefkit-bridge claminder propose ops.json [--summary "…"]     # prépare un lot, ne change rien
reefkit-bridge claminder apply <lot> [--selection "tout sauf 2"] [--yes]
```

Les commandes d'écriture n'existent que si `claminder.read_only` vaut `false`. `apply` demande confirmation, sauf avec
`--yes` ; sans terminal et sans `--yes`, il refuse.

## OctoTap

```powershell
reefkit-bridge octotap macros list
reefkit-bridge octotap macros get <fichier>
reefkit-bridge octotap macros validate macro.json
reefkit-bridge octotap macros save macro.json --delay-ms 2000 [--file nom] [--overwrite]   # aperçu seulement
reefkit-bridge octotap macros save macro.json --delay-ms 2000 --confirm                    # écrit le fichier
reefkit-bridge octotap macros duplicate <fichier> "Nouveau nom" --confirm
reefkit-bridge octotap macros export [fichiers…] --out lot --confirm
```

Rien n'est écrit sans `--confirm`. Les fichiers vont dans l'espace de travail du Bridge ; importez-les ensuite depuis
OctoTap. `validate` accepte n'importe quel fichier JSON ; `save` accepte une macro seule ou un export OctoTap complet.

## Appel direct d'un outil

```powershell
reefkit-bridge call shrimpit_info
reefkit-bridge call claminder_search_tasks --args '{"query":"rapport","limit":5}'
```

Même entrée que le serveur MCP : utile pour reproduire ce que fait un assistant.
