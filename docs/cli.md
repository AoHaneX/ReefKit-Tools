# Interface en ligne de commande

`reefkit-tools --help` et `reefkit-tools <commande> --help` donnent l'aide complète (en français).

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
reefkit-tools doctor [--deep]            # version, configuration, état de chaque connecteur
reefkit-tools connectors list            # états et outils proposés
reefkit-tools connectors refresh         # nouvelle détection des applications
reefkit-tools connectors enable|disable <id>
reefkit-tools connectors read-only <id> on|off

reefkit-tools config show | path
reefkit-tools config set <connecteur.clé> <valeur>     # ex. claminder.url https://…/mcp
reefkit-tools config unset <connecteur.clé>
reefkit-tools config add-dir <dossier>                 # autorise un dossier à toutes les applications
reefkit-tools config remove-dir <dossier>
reefkit-tools config revoke <connecteur>               # désactive et efface ses accès
reefkit-tools config reset
```

Exemple : `config set octotap.profile_read true` active la lecture (seule) de votre profil OctoTap.
Les valeurs de `config set` sont lues en JSON, sinon comme texte. Une clé inconnue est refusée : un jeton ne peut pas
être enregistré, il n'existe aucune clé pour cela.

## Shrimp'It

```powershell
reefkit-tools shrimpit info
reefkit-tools shrimpit compress image.png --quality 80 [--format webp] [-o dossier] [-r]
reefkit-tools shrimpit convert  image.png --format webp
reefkit-tools shrimpit resize   image.png --width 1600 [--height 900] [--no-keep-ratio] [--mode photo|illustration]
reefkit-tools shrimpit upscale  image.png --scale 2 --mode pixel_art
```

Les fichiers de sortie sont de nouveaux fichiers ; les originaux ne sont jamais modifiés. Les chemins relatifs sont
convertis en chemins absolus ; ils doivent se trouver dans un dossier autorisé. `--allow-dir <dossier>` autorise un
dossier pour une seule commande (c'est vous qui le tapez ; un assistant ne peut pas le faire).

## CoralPick

```powershell
reefkit-tools coralpick state                                   # couleur active, favoris, historique, palettes
reefkit-tools coralpick palette show "Illustration marine"
reefkit-tools coralpick palette save "Mer" "#08406E" "#F2674A" [--confirm]
reefkit-tools coralpick palette load "Mer" [--confirm]
reefkit-tools coralpick favorite add ["#08406E"]                # sans couleur : la couleur active
reefkit-tools coralpick harmonies ["#F2674A"]
reefkit-tools coralpick extract image.png [--count 10] [--save-as "Nom"] [--confirm]
reefkit-tools coralpick compare "#08406E" "#1B998B"            # Delta E 2000
reefkit-tools coralpick contrast "#FFFFFF" "#08406E"           # WCAG AA / AAA
reefkit-tools coralpick export css --name "Mer" [-o theme.css] [--confirm]
reefkit-tools coralpick export qss --color "#08406E" --color "#FFFFFF" -o theme.qss
```

Formats : `json`, `css` (variables), `qss` (PySide6 / Qt), `tailwind` (thème v4), `txt` (liste HEX), `png` (nuancier,
`-o` obligatoire). `--confirm` n'est nécessaire que pour remplacer une palette ou un fichier existant, ou pour charger une
palette par-dessus des couleurs non enregistrées. `--allow-dir <dossier>` autorise un dossier pour une seule commande.

## SardiPing

```powershell
reefkit-tools sardiping status                       # tourne-t-il ? (ne le démarre pas)
reefkit-tools sardiping network                      # état, latence, pertes, débit utilisé et dernier débit mesuré
reefkit-tools sardiping usage [--seconds 300]        # débit utilisé, moyenne et pic
reefkit-tools sardiping volume --seconds 86400       # octets reçus et envoyés (ou --since / --until, secondes epoch)
reefkit-tools sardiping apps --limit 10              # octets par programme (la première lecture dure ~20 s)
reefkit-tools sardiping latency | outages | speeds | stats [--days 7]
reefkit-tools sardiping adapters                     # les cartes réseau que Windows connaît
reefkit-tools sardiping diagnose                     # puis : reefkit-tools sardiping result
reefkit-tools sardiping speedtest --kind quick       # utilise des données ; puis : sardiping result
reefkit-tools sardiping download --size-mb 50        # téléchargement réel ; --size-mb est obligatoire
reefkit-tools sardiping restart --scope wifi         # coupe la connexion ; refusé tant que SardiPing ne l'autorise pas
reefkit-tools sardiping restart-result               # running, puis ok / down / denied / timeout / busy / none / failed
```

`--dry-run` décrit un lancement (test, redémarrage) sans l'envoyer. Une commande autre que `status` démarre SardiPing en
arrière-plan s'il est fermé (`sardiping.start_app`, vrai par défaut ; jamais en lecture seule) ; `result`, `cancel` et
`restart-result` ne le démarrent pas. Le délai par défaut est 120 s (`sardiping.timeout_s`).

## JellyTimer

Même logique que le serveur MCP (`Hub.call_tool`) : un groupe par outil, `action` en premier argument, les paramètres de l'action
en `--set CLÉ=VALEUR` (valeur JSON ou texte, répétable) ou `--args '{...}'`. Un JellyTimer fermé est démarré en arrière-plan
(sauf `jellytimer.start_app` faux ou lecture seule).

```powershell
reefkit-tools jellytimer status                                      # ne démarre pas JellyTimer
reefkit-tools jellytimer timer create --set seconds=300 --set name="Thé"
reefkit-tools jellytimer timer pause --id "Thé"
reefkit-tools jellytimer timer delete --id "Thé" [--confirm]          # sans --confirm : aperçu, rien n'est supprimé
reefkit-tools jellytimer alarm create --set time=07:30 --set 'days=["lundi","mercredi"]' --set name="Réveil"
reefkit-tools jellytimer session start_pomodoro --set focus_min=50 --set goal="thèse"
reefkit-tools jellytimer session start_nap --set rest_min=20 --set margin_min=5
reefkit-tools jellytimer stopwatch start
reefkit-tools jellytimer sound import --set path="C:\Sons\ding.wav" --set name="Ding" [--allow-dir C:\Sons]
reefkit-tools jellytimer list timers|alarms|occurrences|rings|sessions|programs|sounds|history|stopwatch [--id X] [--limit 20]
reefkit-tools jellytimer list history --set status=completed --set since=2026-12-01
reefkit-tools jellytimer stats --days 30 [--compare]
reefkit-tools jellytimer export history --format csv -o C:\Docs\historique.csv [--confirm]
reefkit-tools jellytimer settings --set master_volume=60
reefkit-tools --dry-run jellytimer timer create --set seconds=60    # montre l'appel, ne l'envoie pas
```

Actions de chaque groupe : `reefkit-tools jellytimer <groupe> --help` (`timer`, `alarm`, `stopwatch`, `session`, `program`,
`sound`, `ring`). `--confirm` n'est nécessaire que pour une suppression ou pour remplacer un fichier.

## SeaV

Un groupe par outil MCP (`status`, `profile`, `library`, `search`, `items`, `import`, `document`, `appearance`, `validate`,
`export`) : `reefkit-tools seav <outil> <action> [--cv ID] [--library CODE] [--confirm] [--set CLÉ=VALEUR] [--args '{...}'] [--allow-dir DOSSIER]`.
Mêmes paramètres, mêmes validations et mêmes refus que par MCP. Les chemins sont rendus absolus.

```powershell
reefkit-tools seav status                                           # à lire en premier
reefkit-tools seav search list --set status=a_confirmer             # ce qui attend l'utilisateur
reefkit-tools seav import preview --args '{"data": {"nom": "Camille", "competences": [{"titre": "Langages", "elements": ["Rust"]}]}}'
reefkit-tools seav import apply --set path="C:\CV\mon-cv.md" --allow-dir C:\CV
reefkit-tools seav document create --set name="Offre Rust" --set title="Développeuse Rust"
reefkit-tools seav document reword --cv offre-rust --args '{"entries": [{"id": "mission-1", "text": "Conception d'un service Rust."}]}'
reefkit-tools seav document delete --cv offre-rust [--confirm]      # sans --confirm : aperçu, rien n'est supprimé
reefkit-tools seav document list --set type=unique --set provenance=assistant
reefkit-tools seav document delete_unique [--confirm]               # tous les CV uniques ; sans --confirm : la liste, rien n'est supprimé
reefkit-tools seav document fill --cv offre-rust --set verify=true --set advice=true   # pages, mots, % occupé, place restante
reefkit-tools seav document optimize --cv offre-rust --set goal=une_page --set apply=false   # mise en page seule, rien n'est enregistré
reefkit-tools seav document optimize --cv offre-rust --set goal=une_page --set target_fill=92 --set priority=lisibilite --set advice=true   # remplir à 92 %, texte d'abord, puis ce qu'on pourrait ajouter
reefkit-tools seav validate final --cv offre-rust
reefkit-tools seav export pdf --cv offre-rust --set dest_dir="C:\CV\pdf" --allow-dir C:\CV
reefkit-tools --dry-run seav items archive --set ids='["m1"]'       # SeaV vérifie, n'écrit rien
```

## Manta Layers

```powershell
reefkit-tools config add-dir C:\Projets                               # dossier autorisé, pour toutes les applications
reefkit-tools connectors read-only mantalayers off                     # nécessaire pour écrire
reefkit-tools mantalayers inspect projet.manta
reefkit-tools mantalayers layers projet.manta [--kind text] [--name-contains logo] [--limit 50] [--offset 0]
reefkit-tools mantalayers validate projet.manta
reefkit-tools mantalayers layout projet.manta [--ops lot.json]          # débordements, chevauchements
reefkit-tools mantalayers plan projet.manta --ops lot.json              # ne crée rien
reefkit-tools mantalayers preview projet.manta [--ops lot.json] [-o apercu.png]
reefkit-tools mantalayers apply projet.manta --ops lot.json --sha256 <empreinte du plan> [--plan-sha256 …] [--output v2.manta] [--yes]
reefkit-tools mantalayers create nouveau.manta --width 1600 --height 900 --background "#102030" [--ops lot.json] [--yes]
reefkit-tools mantalayers export projet.manta image.png [--format png|jpeg|webp|gif|apng] [--yes]
```

Sans `--yes`, `apply`, `create` et `export` décrivent ce qu'ils écriraient. Un projet existant n'est jamais modifié : `apply`
écrit un nouveau fichier (`<nom>-v2.manta` par défaut) et refuse d'écraser. `--ops` lit une liste d'opérations JSON
(`-` = entrée standard) ; `reefkit-tools call mantalayers_describe_operations` les décrit. Les autres outils (`export_layers`,
`generate_variants`, `render_region`, `measure_text`…) passent par `reefkit-tools call <outil> --args '{…}'`.

## Claminder

```powershell
reefkit-tools claminder context
reefkit-tools claminder tasks list [--limit 20] [--fields id,title]
reefkit-tools claminder tasks search "ReefKit" [--tag x] [--status x]
reefkit-tools claminder tasks get T7HHUA T2BBBB
reefkit-tools claminder plan [2026-01-31]
reefkit-tools claminder birthdays | checklists [nom] | trash | proposals
reefkit-tools claminder propose ops.json [--summary "…"]     # prépare un lot, ne change rien
reefkit-tools claminder apply <lot> [--selection "tout sauf 2"] [--yes]
```

Les commandes d'écriture n'existent que si `claminder.read_only` vaut `false`. `apply` demande confirmation, sauf avec
`--yes` ; sans terminal et sans `--yes`, il refuse.

## OctoTap

```powershell
reefkit-tools octotap macros list
reefkit-tools octotap macros get <fichier>
reefkit-tools octotap macros validate macro.json
reefkit-tools octotap macros save macro.json --delay-ms 2000 [--file nom] [--overwrite]   # aperçu seulement
reefkit-tools octotap macros save macro.json --delay-ms 2000 --confirm                    # écrit le fichier
reefkit-tools octotap macros duplicate <fichier> "Nouveau nom" --confirm
reefkit-tools octotap macros export [fichiers…] --out lot --confirm
```

Rien n'est écrit sans `--confirm`. Les fichiers vont dans l'espace de travail de ReefKit Tools ; importez-les ensuite depuis
OctoTap. `validate` accepte n'importe quel fichier JSON ; `save` accepte une macro seule ou un export OctoTap complet.

## Appel direct d'un outil

```powershell
reefkit-tools call shrimpit_info
reefkit-tools call claminder_search_tasks --args '{"query":"rapport","limit":5}'
```

Même entrée que le serveur MCP : utile pour reproduire ce que fait un assistant.
