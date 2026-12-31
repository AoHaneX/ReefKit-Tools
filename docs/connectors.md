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

## JellyTimer

**Demande à JellyTimer** (`JellyTimer.exe --api requête.json réponse.json`) : ReefKit Tools ne contient ni horloge ni
minuteur, il pilote **l'application qui tourne** (une seule horloge : les fenêtres réduites et l'assistant voient la même
chose). JellyTimer 1.0.0 ou plus (`>=1.0,<2`), lu dans `_internal\jellytimer\assets\agent.json` à côté de l'exécutable : une
version plus ancienne n'est **jamais lancée**, elle apparaît `incompatible`.

**Détection** : réglage `jellytimer.command` (développement : `["<python>", "-m", "jellytimer"]`, sondé par `app.status`,
sans démarrer l'application) ; sinon `JellyTimer.exe` de l'installation enregistrée par le launcher (clé `jellytimer`) ou par
son installeur (AppId `{6CBE0493-0B43-4F21-8BD2-0EA1B35FBF4D}`), sinon dans le `PATH`. `doctor --deep` appelle `app.status`
(il ne démarre pas JellyTimer) et indique s'il tourne.

| Situation | Effet d'une demande |
| --- | --- |
| JellyTimer ouvert (fenêtre, zone de notification ou réduit) | la demande passe par son canal local (réservé au même utilisateur Windows) : l'application agit ; ses fenêtres réduites s'ouvrent comme à la main, sans afficher la fenêtre principale |
| JellyTimer fermé, `jellytimer.start_app` vrai (défaut), connecteur pas en lecture seule | il est démarré en arrière-plan, **hors du processus de l'assistant** : fermer la connexion n'arrête ni minuteur ni alarme ; la réponse porte `app_started: true` |
| JellyTimer fermé, démarrage interdit (`start_app` faux ou lecture seule) | erreur `unavailable` : JellyTimer n'est pas lancé |
| Horloge de l'application arrêtée | démarrer quoi que ce soit est refusé (`engine_unavailable`) : rien n'est annoncé « lancé » sans moteur capable de sonner |
| Aucun moteur audio sur le PC | le démarrage réussit avec `warnings` : la sonnerie n'affichera qu'une notification |
| « Assistants IA » décoché dans les Réglages de JellyTimer | `permission_denied` (case cochée par défaut ; elle n'est pas modifiable par un assistant) |

**Outils** (12, regroupés : un outil par domaine, un paramètre `action` ; chaque action n'accepte que ses paramètres et la
description de l'outil les liste) :

| Outil | Actions ou rôle | Écriture |
| --- | --- | --- |
| `jellytimer_status` | JellyTimer tourne-t-il, horloge, audio, minuteurs, chronomètre, sessions, sonneries, prochaines alarmes, réglages ; **ne démarre jamais** l'application | non |
| `jellytimer_list` | `kind` : minuteurs, alarmes, prochaines occurrences, sonneries en cours, sessions, programmes, sons (avec leurs usages), historique, chronomètre ; `id` pour le détail ; filtres, `limit`/`offset` | non |
| `jellytimer_stats` | temps de concentration par jour et par programme, comparaison de deux périodes | non |
| `jellytimer_timer` | create, start, resume, restart, pause, stop, reset, add_time, update, delete, popup | oui |
| `jellytimer_alarm` | create, create_many (tout ou rien, 50 au plus), update, duplicate, enable, disable, delete | oui |
| `jellytimer_stopwatch` | start, resume, pause, stop, reset, lap, delete_lap, popup | oui |
| `jellytimer_session` | start_pomodoro, start_nap, start_program (profil enregistré ou programme **temporaire**, jamais ajouté à la bibliothèque), pause, resume, next, stop, popup | oui |
| `jellytimer_program` | create, update, duplicate, favorite, delete | oui |
| `jellytimer_sound` | import (dossier autorisé), update (nom, catégorie, gain, début et fin), set_default, preview, stop_preview, delete | oui |
| `jellytimer_ring` | stop (une ou toutes), snooze | oui |
| `jellytimer_settings` | volume, son par défaut, report, précision, ajouts rapides, fenêtres et notifications ; **jamais** l'accès des assistants, le démarrage automatique ni les raccourcis | oui |
| `jellytimer_export` | historique (CSV, JSON) ou tours du chronomètre dans un fichier d'un dossier autorisé | oui |

**Politique de confirmation** (écrite dans les descriptions, pour que l'assistant la suive) : aucune confirmation pour
démarrer, suspendre, reprendre, arrêter ou modifier un minuteur, le chronomètre, une sieste, un Pomodoro, une sonnerie, ni
pour créer ou modifier une alarme ou un programme quand la demande est explicite. Une **suppression** (minuteur, alarmes,
programme, son) répond d'abord `needs_confirmation` avec un aperçu et **ne change rien** : l'assistant demande une fois,
sauf si l'utilisateur l'a déjà accordé (« je valide », « fais-le directement »), puis rappelle avec `confirm=true`, sans
redemander. Un nom qui correspond à plusieurs éléments (`ambiguous`, avec les candidats) ou un son inconnu (`not_found`, avec
les sons existants) se règlent en demandant à l'utilisateur. Ces règles ne contournent ni `read_only` ni les dossiers autorisés.

**Fenêtres réduites** : démarrer ouvre la fenêtre réduite native de JellyTimer (`show_popup=false` la garde fermée) ; les
actions faites depuis la fenêtre ou depuis l'assistant se reflètent des deux côtés. Un minuteur suspendu puis repris ne
rouvre pas de force une fenêtre fermée à la main.

**Fichiers** : un son à importer et un fichier d'export doivent être dans un dossier autorisé (`config add-dir`, les mêmes
que pour les autres applications). Les exports sont **écrits ici** (extension `.csv`, `.json` ou `.txt` selon le format) :
un fichier existant n'est remplacé qu'avec `confirm=true`. Aucune musique n'est jamais téléchargée.

**Réglages** (`jellytimer.*`) : `enabled`, `read_only` (faux par défaut), `timeout_s` (60), `start_app` (vrai), `command`
(développement). En lecture seule, les outils d'écriture disparaissent et un JellyTimer fermé n'est pas démarré.

## SeaV

**Demande à SeaV** (`SeaV.exe --api requête.json réponse.json`) : ReefKit Tools ne contient aucune logique de CV. SeaV
lit et écrit lui-même son espace de travail (fichiers YAML, écriture tout ou rien avec sauvegarde, verrou court), fenêtre
ouverte ou non : une fenêtre ouverte suit ce qu'écrit l'assistant. SeaV 0.2.0 ou plus (`>=0.2,<2`), lu dans
`_internal\seav\assets\agent.json` à côté de l'exécutable : une version plus ancienne n'est **jamais lancée**, elle
apparaît `incompatible`. SeaV n'est pas listé publiquement (accès caché par code dans ReefKit) : le connecteur n'est listé que sur un PC qui l'a, et la commande
`seav` n'apparaît pas dans l'aide.

**Détection** : réglage `seav.command` (développement : `["<python>", "-m", "seav"]`, sondé par `status.get`) ; sinon
`SeaV.exe` de l'installation enregistrée par le launcher (clé `seav`) ou par son installeur (AppId
`{4FE72B6D-DCC5-4334-8BC4-1BF720CD1821}`), sinon dans le `PATH`. `doctor --deep` lit l'état des données : un SeaV jamais
ouvert est `not_configured` (« ouvrez-le une fois »).

| Outil | Actions | Écrit |
| --- | --- | --- |
| `seav_status` | get (bibliothèques, CV, éléments à confirmer ou à traduire, révision, derniers changements), schema (genres et champs), journal, **preferences** (les réglages « Génération avec une IA » de la personne : stratégie, pages, remplissage visé, thème, mode de validation, consigne libre) | non |
| `seav_profile` | get, update (identité ; remplacer un champ rempli demande `confirm`), **set_preferences** (les réglages de génération, seulement à la demande de la personne ; la consigne libre ne passe jamais avant une permission ou une règle de sécurité) | oui |
| `seav_library` | list, create (`copy_from` marque les copies « à traduire »), update, delete, export, import | oui |
| `seav_search` | find (`mode: ranked` : une offre d'emploi en entrée, les éléments les plus pertinents d'abord, avec leurs meilleurs sous-éléments), similar (avant d'ajouter), duplicates, list (par genre, parent, statut), get (`fields`), translations (les versions d'un élément dans les autres langues : manquante, à traduire, à confirmer), **index** (toute la bibliothèque en lignes `[id, étiquette, drapeaux]` : identifiants stables, `depth: 1` ajoute les enfants, `since_revision` ne donne que ce qui a changé), **review** (ce qui attend, par source, avec la raison, et les contradictions gardées par un import) | non |
| `seav_items` | add (`trust`, `validation_mode`), update, set_status, confirm (par `ids`, `all` ou **par groupe** : `source`, `lot`, `origin`, `kinds`, `trust` ; sans `confirm=true` elle montre le groupe), **undo** (reprend un import, un ajout ou une confirmation groupée d'après son `lot`), **resolve** (tranche une contradiction : `keep` existing ou imported), **reassess** (relit ce qui attend contre les documents d'origine `sources` ; sans eux rien n'est déclaré vérifié), archive, delete, move, add_translation (enregistre une traduction **écrite par l'assistant**, à confirmer), link / unlink (relie ou détache deux versions, sans toucher aux textes) | oui |
| `seav_import` | template, preview (n'écrit rien), apply (JSON, Markdown ou fichier d'un dossier autorisé ; `validation_mode`, `trust`, `uncertain`, `detect_conflicts` ; la réponse donne `lot`, `usable_now`, `to_review`, `conflicts`) | oui |
| `seav_generate` | **generate** (un CV complet pour une offre en un appel : planifie, crée un NOUVEAU CV unique, sélectionne, pose thème et accroche, mesure et remplit ou réduit la page ; ne retire rien faute de mesure) et **plan** (les mêmes choix sans écrire, `explain`) ; `status` ready, ready_unmeasured ou needs_attention, `missing_skills`, `recommendations` | oui (ne crée qu'un CV) |
| `seav_document` | list (filtres `type`, `provenance`), get, preview (`parts`), **compose** (un CV entier en un appel, tout ou rien : création ou CV existant, réglages, sélection, reformulations, modèle d'apparence, contrôles), create (`type` : `reference` ou `unique`), rename, delete, delete_unique (suppression en lot des CV uniques seulement), set (dont `type`), select (dont `details` : les réalisations, acquis, technologies… que le CV imprime d'un élément), reword (reformulation **pour ce CV seulement**), **fill** (remplissage mesuré par une vraie impression : pages, mots, % de la dernière page, place restante, colonnes ; `verify`, `advice`), **unused** (ce que la bibliothèque a et que le CV n'imprime pas), **compare** (deux CV côte à côte, ou un CV contre une de ses sauvegardes : `with_backup` ; `layout_diff` pour les seules différences de mise en page, `measure` pour les pages, le remplissage et les problèmes des deux), **diagnose** (`cv`, `cvs` ou `all` : par CV les pages, le remplissage, les colonnes, la taille du texte, ce que la bibliothèque pourrait encore ajouter et les problèmes avec un identifiant stable ; ne liste que les CV à traiter ; `detail: ids` pour le moins cher), **suggest** (ce qui tiendrait, classé face au titre et à `offer` ; rien n'est ajouté), **improve** (travaille sur une copie : `mode` layout, enrich ou full ; `lock`, `max_iterations`, `apply` faux par défaut ; renvoie l'avant/après, les ajouts, `invariants`, la sauvegarde et l'appel `restore` ; un `verdict` qui dit pourquoi (`improved`, `no_change`, `regression`, `insufficient_content`, `render_unavailable`, `timeout`, `measurement_failed`, et `not_fitting` seulement quand le contenu ne tient vraiment pas), `retryable`, `content_modified`, `layout_modified`, `available_actions` ; une impression qui échoue ne retire ni ne remplace rien ; `min_font_pt` / `max_font_pt` bornent la taille du texte ; les éléments encore à confirmer restent hors de portée sauf `include_pending` ou `draft_mode`, et ne sont jamais confirmés à la place de la personne), **restore** (un CV depuis une sauvegarde, `confirm`), **verify** (le vrai PDF : pages, texte, liens, ordre ATS ; `checklist` : chaque contrôle `passed`, `failed`, `not_applicable`, `not_performed` ou `unavailable`, dont recouvrement, débordement, en-tête, page presque vide, rubriques vides, contraste ; `validated` n'est vrai que si tout est vérifié), **render** (images PNG des pages, sur demande, dans un dossier autorisé), **optimize** (change seulement la mise en page, jamais un mot : 1 ou 2 pages ou `goal=auto`, remplissage visé `target_fill` en %, `priority=lisibilite`, `advice` pour ce que la bibliothèque pourrait encore ajouter) | oui |
| `seav_appearance` | get, set (modèle, bannière, photo, couleurs, police, taille, marges, espacement, tailles, décor, colonnes, en-tête, densité de la page `densite`, sauts de page `pagination`), reset, **fix_contrast** (corrige au plus petit pas les couleurs qui ne se lisent pas : `apply` faux par défaut liste les changements, vrai les écrit avec un `undo`), copy, templates, apply_template, save_template, delete_template | oui |
| `seav_themes` | list (`scope`, `compact`), get, default, set_default (le thème préféré : un nouveau CV le reçoit), create (`from_cv` ou `apparence`), update, rename, duplicate (avec `apparence` posée par-dessus), delete, favorite, **apply** (un CV, plusieurs, une langue ou tous ; remplace le style, garde sauts de page et choix de la photo), export / import (fichier `.seavtheme` d'un dossier autorisé) | oui |
| `seav_validate` | cv (`final`, `measure`), final, workspace | non |
| `seav_export` | pdf (contrôlé et relu ; `final` refuse ce qui n’est pas prêt), docx (Word : une colonne, à retoucher), list, data_package, backups, restore | oui |

Toute action de SeaV accepte `compact: true` (réponse courte : identifiants et étiquettes, listes en `columns` + `rows`). Les genres d'éléments
comptent les sous-éléments d'une expérience, formation, projet ou certification (`formation.acquis`, `projet.technologies`…).

Seuls `seav_status`, `seav_search` et `seav_validate` sont en lecture seule : un outil qui peut écrire est `write`, pour que
l'indication « lecture seule » du protocole reste vraie. En lecture seule (`seav.read_only`), ces trois outils restent.

**Instructions métier, guides et demandes prêtes** (seulement quand les outils SeaV sont exposés) : le serveur donne au démarrage
des instructions (ne rien inventer, niveaux de confiance, ne pas faire valider deux fois ce que la personne a fourni, suivre
ses préférences, ne jamais envoyer de candidature, économiser les appels), trois ressources `seav://guide/generate-cv`,
`seav://guide/confidence` et `seav://guide/saving-calls`, et trois prompts `seav_generate_cv` (offre, thème), `seav_import_my_cv`
et `seav_review_pending`. Ce texte aide un assistant ; SeaV applique les mêmes règles lui-même, un client qui l'ignore reste tenu
par l'application. Le texte est dans `connectors/seav_guide.py`.

**Règles que SeaV applique, quel que soit le client** : rien d'existant n'est remplacé ni supprimé sans `confirm=true`
(sinon la réponse est `needs_confirmation`, rien n'est modifié) ; ce que la personne fournit elle-même (son CV, ses documents) est utilisable tout de suite (mode `automatic`), ce qu'un assistant
déduit ou ne sait pas rester « à confirmer » (niveaux de confiance `utilisateur`, `cv_fourni`, `document`, `dit_a_l_ia`, `reformulation`,
`deduit`, `incertain`) et un CV qui imprime un élément à confirmer ne peut pas être exporté en version finale ; une reformulation (`reword`) ne touche jamais la
bibliothèque ; chaque écriture fait une sauvegarde (`backups\…-api`) et une ligne de journal ; `base_revision` (la
`revision` de `seav_status`) refuse une écriture sur des données qui ont changé depuis la lecture. L'assistant ne peut
régler ni photo ni bannière image (page Apparence de SeaV).

**CV de référence et CV uniques** : un CV est de type `reference` (à garder, par défaut) ou `unique` (fait pour une seule
candidature, badge « Unique » dans SeaV), et sa provenance est `assistant` (créé par l'API) ou `manual`. Tout CV créé
par `seav_document create` est marqué `assistant` ; les CV d'avant, et ceux de la personne, ne le sont jamais. `list`
filtre par `type` et `provenance`. `delete_unique` ne supprime que des CV uniques (tous, ou ceux de `cvs`) : sans
`confirm=true` la réponse liste les CV concernés (`preview.cvs`) à montrer à la personne ; un CV de référence cité est
refusé, une suppression qui ne laisserait aucun CV l'est aussi, et ni le profil ni les bibliothèques ne sont touchés.

**Dossiers** : les chemins (`path`, `dest_dir`) doivent être dans un dossier autorisé (`config add-dir`, `--allow-dir`) ;
ils sont contrôlés ici, puis la liste est envoyée à SeaV (`allow_dirs`) qui les contrôle à son tour. Sans dossier de
destination, les PDF restent dans `output\` de l'espace de travail de SeaV.

**Réglages** (`seav.*`) : `enabled`, `read_only` (faux par défaut), `timeout_s` (120 : imprimer un PDF démarre un moteur
de rendu), `command` (développement).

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
| SeaV | 12 outils : contrat et erreurs avec un faux SeaV (205 tests), puis scénario complet contre le **vrai** SeaV par session MCP et par CLI (import de données professionnelles, CV pour une offre, reformulation, PDF dans un dossier autorisé, refus sans accord, refus hors dossier, thèmes, amélioration autonome d'un CV avec vérification du PDF, image d'une page et restauration) | assistant réel ; installateur et exécutable construits ; SeaV en accès caché | **élevée** côté logique, **à confirmer** côté installation |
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
