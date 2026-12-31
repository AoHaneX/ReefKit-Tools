# Serveur MCP

`reefkit-tools mcp` démarre un serveur MCP en **stdio** : le client le lance, parle sur son entrée et sa sortie
standard, et il s'arrête avec la session. Aucun port réseau. Seul le protocole passe par la sortie standard ; les
journaux vont sur la sortie d'erreur.

## Outils

Seuls les outils des applications **disponibles**, **autorisées** et (pour l'écriture) **non en lecture seule** sont
proposés. Les noms sont préfixés par l'application.

| Outil | Rôle | Écriture |
| --- | --- | --- |
| `reefkit_status` | version, état des connecteurs ; `refresh=true` relit la configuration et détecte à nouveau | non |
| `reefkit_list_connectors` | chaque connecteur : état, version, détail, outils | non |
| `shrimpit_info` | dossiers autorisés, formats, limites | non |
| `shrimpit_compress_images` `_convert_images` `_resize_images` `_upscale_images` | traitement d'images (nouveaux fichiers) | oui |
| `coralpick_get_state` `_get_palette` `_harmonies` | couleur active, favoris, historique, palettes, harmonies | non |
| `coralpick_extract_colors` | couleurs dominantes d'une image et leur proportion ; `save_as` les enregistre | non (`save_as` : oui) |
| `coralpick_compare_colors` `_check_contrast` | écart Delta E 2000 ; contraste WCAG AA/AAA | non |
| `coralpick_save_palette` `_add_favorite` `_load_palette` `_export_palette` | écriture ; **remplacer demande `confirm=true`** | oui |
| `sardiping_status` `_network` `_usage` `_volume` `_apps` `_latency` `_outages` `_speed_history` `_statistics` `_adapters` | état de la connexion, débit utilisé, volume, consommation par programme (nom seulement), pannes, tests passés, cartes réseau ; `sardiping_status` ne démarre jamais SardiPing | non |
| `sardiping_test_result` `_restart_result` | avancement d'un test ou d'un redémarrage (identifiant, sinon le dernier) | non |
| `sardiping_diagnose` `_speedtest` `_download` `_test_cancel` | diagnostic, test de débit ou téléchargement réel (utilisent des données, dans les limites choisies dans SardiPing), annulation de **son propre** test | oui |
| `sardiping_restart` | redémarre les cartes réseau (`scope` ou `name`) : **coupe la connexion** ; refusé tant que l'utilisateur ne l'a pas autorisé dans SardiPing, et Windows demande son accord à l'écran | oui |
| `jellytimer_status` `_list` `_stats` | état de JellyTimer (sans le démarrer), liste ou détail des minuteurs, alarmes, sessions, programmes, sons, historique, chronomètre ; statistiques | non |
| `jellytimer_timer` `_alarm` `_stopwatch` `_session` `_program` `_sound` `_ring` | pilotent l'application qui tourne (un paramètre `action`) ; **une suppression demande `confirm=true`**, sauf accord déjà donné dans la demande | oui |
| `jellytimer_settings` `_export` | volume, son par défaut, fenêtres ; export de l'historique ou des tours dans un dossier autorisé | oui |
| `seav_status` `_search` `_validate` | état des données de SeaV (à lire en premier), recherche et lecture de la bibliothèque, contrôle d'un CV ou des données | non |
| `seav_profile` `_library` `_items` `_import` `_document` `_appearance` `_themes` `_export` | pilotent SeaV (un paramètre `action`) : profil, bibliothèques, éléments et sous-éléments, import de données, CV (composition d'un CV entier en un appel, choix élément par élément, diagnostic, amélioration autonome sur copie avec sauvegarde et restauration, vérification du vrai PDF) et reformulations, apparence, thèmes, PDF et sauvegardes ; `compact=true` raccourcit toute réponse ; **remplacer ou supprimer demande `confirm=true`**, ce qu'un assistant ajoute reste « à confirmer » | oui |
| `claminder_context` | **à appeler en premier** : date, fuseau, étiquettes, mode d'écriture | non |
| `claminder_search_tasks` `_get_tasks` `_get_day_plan` `_list_birthdays` `_list_checklists` `_list_trash` `_list_proposals` | consultation | non |
| `claminder_propose_changes` | prépare un lot numéroté ; avec `preapproved=true` (accord déjà donné dans la demande), le crée et l'applique en un appel | oui |
| `claminder_apply_proposal` | applique un lot, avec l'accord de l'utilisateur (après le lot, ou donné à l'avance) | oui |
| `octotap_list_macros` `_get_macro` `_validate_macro` | consultation et validation de macros | non |
| `octotap_save_macro` `_duplicate_macro` `_export_macros` | écriture de fichiers de macros, **seulement avec `confirm=true`** | oui |
| `octotap_list_profile_macros` `_get_profile_macro` | lecture de votre vrai profil OctoTap ; **absents tant que `octotap.profile_read` n'est pas activé** | non |

Non exposés volontairement : l'export et l'import de masse et le « scan » de conversations de Claminder, la purge et
les suppressions définitives, toute exécution de macro, toute modification de la configuration.

### Frugalité

- Descriptions courtes ; schémas sans titres superflus ; JSON compact, champs vides retirés.
- Pagination (`limit`, `offset`) et sélection de champs (`fields`) côté Claminder.
- Pas de contenu complet de fichier. Seuls les aperçus de Manta Layers renvoient une image (contenu `image` MCP, PNG de 1,5 Mo au plus, jamais
  en base64 dans le JSON) ; avec un client qui ignore les images, le JSON seul reste utilisable.
- Manta Layers publie 19 outils : leur liste pèse environ 27 000 caractères (≈ 7 000 jetons), à mettre en regard du gain ;
  `mantalayers_describe_operations` décrit les 34 opérations à la demande au lieu de les inclure dans chaque schéma.
- Mesure à la livraison de la version 0.1.0 initiale : la liste de **tous** les outils (les 23 d'alors, rien de masqué) pèse environ 10 800 caractères, soit ≈ 2 700 jetons ;
  avec Shrimp'It et OctoTap seuls, environ 6 800 caractères.

### Réponses et erreurs

Une réponse réussie contient le JSON compact en texte et en `structuredContent`. Une erreur est un résultat `isError` dont
le texte est `{"error":{"code","message","hint"}}` ; les codes sont ceux de la [CLI](cli.md#codes-de-sortie)
(`permission_denied`, `unavailable`, `invalid_input`, `connection_error`, `timeout`, `tool_error`…).

Côté Claminder, l'application d'un lot exige l'accord explicite de l'utilisateur, qui peut venir après le lot ou avant,
dans sa demande :

- accord après : le texte du lot est montré à l'utilisateur, et `claminder_apply_proposal` n'est appelé qu'ensuite ;
- accord déjà donné (« je prévalide », « ajoute-les directement »…) : l'assistant ne redemande rien et appelle
  `claminder_propose_changes` avec `preapproved: true` et une `idempotency_key` ; Claminder crée et applique le lot
  (`status`, `created`), sans effet sur les demandes suivantes. Un avertissement ou une suppression définitive
  d'anniversaire (`confirmation_reason`) laisse le lot en attente : il faut alors l'accord de l'utilisateur ;
- si la réponse contient `auto_applied: true`, Claminder a appliqué lui-même un lot d'ajouts parce que l'utilisateur l'a
  réglé ainsi (option permanente, distincte) : ReefKit Tools ne fait que le rapporter.

Le comportement est celui du serveur MCP de Claminder (HTTP ou stdio) : ReefKit Tools ne fait que transmettre `preapproved`
(jamais de lui-même), et reste soumis à `read_only` et au mode essai à blanc (`dry_run` n'applique rien).

### Délais, arrêt, actualisation

- Chaque connecteur a un délai par appel (`timeout_s` : 180 s Shrimp'It, 120 s Manta Layers et SardiPing, 30 s Claminder, 60 s sinon). Un appel trop long
  est interrompu et son sous-processus est arrêté. Les clients ont aussi leur propre délai : voir leur documentation.
- Fin de session = arrêt de tous les sous-processus (testé).
- **Actualisation** : ReefKit Tools relit `config.json` avant chaque requête s'il a changé. Les clients qui reçoivent la
  notification `tools/list_changed` (testé en mode « handshake » du SDK) la reçoivent ; les autres voient la nouvelle
  liste à leur prochain `tools/list`. Repli universel : redémarrer le serveur depuis le client.
- Un outil masqué est aussi **refusé** s'il est appelé (client resté sur une ancienne liste).

## Connecter un client

Dans tous les cas la configuration du client est la même, **sans dossier ni secret** : les permissions sont dans la
configuration de ReefKit Tools. Avec le launcher, le chemin permanent est `%LOCALAPPDATA%\ReefKit\bin\reefkit-tools\reefkit-tools.exe` (voir le [guide de connexion](connexion-assistants.md), qui contient aussi un prompt de configuration automatique).

> **Seuls les résultats de la colonne « Statut » ont été vérifiés** (21 décembre 2026, sur un PC Windows 11, avec
> l'exécutable compilé installé dans un dossier contenant des espaces et un accent). Ne comptez pas sur une compatibilité
> qui n'y est pas écrite ; vérifiez la forme de la configuration dans la documentation actuelle de chaque client.

| Client | Statut | Configuration |
| --- | --- | --- |
| SDK Python MCP 2.4.1 | **testé** : sessions stdio réelles (mode « handshake » et mode moderne), serveur Python et exécutable | `Client(StdioServerParameters(command="reefkit-tools.exe", args=["mcp"]))` |
| Claude Code 2.1.353 | **connexion testée** : `claude mcp list` affiche « ✔ Connected » avec le chemin permanent du launcher ; **appel d'un outil par le modèle non testé** (le processus imbriqué n'avait pas de session valide) | `claude mcp add --transport stdio --scope user reefkit -- "C:\…\reefkit-tools.exe" mcp` |
| Codex CLI 0.167 | **testé de bout en bout** (21 décembre 2026) : un modèle a appelé `shrimpit_compress_images` via `reefkit` et produit un WebP (1 172 476 → 21 928 octets). En mode non interactif l'appel exige l'approbation de l'outil ; il a réussi avec `-c 'mcp_servers.reefkit.default_tools_approval_mode="approve"'` pour cette exécution seule | `codex mcp add reefkit -- "C:\…\reefkit-tools.exe" mcp`, ou `[mcp_servers.reefkit]` avec `command` et `args = ['mcp']` dans `config.toml` ; augmenter `tool_timeout_sec` pour les gros lots |
| Claude Desktop | **configuré, non testé en session** : l'entrée a été ajoutée sans toucher aux autres serveurs, mais l'application doit être redémarrée pour la lire | dans `claude_desktop_config.json`, objet `mcpServers` : `"reefkit": {"command": "C:\\…\\reefkit-tools.exe", "args": ["mcp"]}` |
| Google Antigravity | **configuré, non testé en session** (pas d'automatisation fiable de son interface) | entrée `reefkit` dans `mcpServers` du fichier de configuration MCP (`~/.gemini/config/mcp_config.json` sur le PC de vérification) ; `timeoutSeconds` pour les gros lots |
| Grok Build | **non testé** avec un Grok Build réel (forme utilisée par la connexion automatique du launcher) | `grok mcp add -s user reefkit -- "C:\…\reefkit-tools.exe" mcp`, puis `grok mcp doctor reefkit` |
| Autres clients MCP | non testé | tout client stdio : commande `reefkit-tools.exe`, argument `mcp` |

Ne remplacez jamais un fichier de configuration entier : ajoutez la seule entrée `reefkit`. Si vous aviez déjà ajouté
`shrimpit-mcp` directement à un client, retirez-le pour que l'assistant ne voie pas deux serveurs d'images.

Les clients web (ChatGPT, Claude, Gemini dans un navigateur) n'acceptent que des serveurs MCP distants : ReefKit Tools est un
programme local et ne leur convient pas.

## Vérifier

1. `reefkit-tools doctor`.
2. Dans l'assistant : « Appelle `reefkit_status` » puis « liste les connecteurs ».
3. Sans client, un test complet de session : `.venv\Scripts\python -m pytest tests\test_mcp_session.py`
   (avec `REEFKIT_TOOLS_EXE` pour viser l'exécutable compilé).
