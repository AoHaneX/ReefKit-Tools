# Sécurité

ReefKit Tools donne à un assistant IA un accès **volontairement étroit** à vos applications. Ce document dit ce qui est
garanti (et testé), ce qui ne l'est pas, et qui décide de quoi.

## Qui décide

| Décision | Qui | Comment |
| --- | --- | --- |
| Quels connecteurs sont actifs, lecture seule ou non, quels dossiers, quelle URL | **vous** | CLI `config` / `connectors`, ou le fichier `config.json` |
| Ce qu'un assistant peut faire dans ces limites | l'assistant | uniquement via les outils listés dans [mcp.md](mcp.md) |

**Aucun outil MCP ne modifie la configuration ni les permissions**, n'exécute une commande ou du code, ni ne lit un
fichier arbitraire. Un assistant ne peut donc pas élargir ses propres droits.

## Garanties (chacune a un test)

- **Dossiers** : chaque chemin est absolu, résolu (liens symboliques et jonctions suivis), et doit se trouver dans un
  dossier autorisé, sinon `permission_denied` avant tout appel à l'application. Shrimp'It refait la même vérification de
  son côté (`--allow-dir`).
- **CoralPick** : les chemins d'images et d'exports sont contrôlés avant qu'il les voie ; un export doit porter l'extension
  de son format et ne remplace un fichier qu'avec `confirm`. Le tube local de la fenêtre (même compte Windows seulement)
  n'accepte que la lecture et l'écriture des couleurs, jamais un chemin de fichier.
- **SardiPing** : aucun chemin, aucune adresse, aucune commande n'est acceptée ; les réponses ne contiennent ni adresse IP,
  ni adresse MAC, ni chemin de programme. Le seul outil qui touche à Windows, `sardiping_restart`, coupe la connexion : il
  n'accepte qu'une portée (`wired`, `wifi`, `all`) ou le nom exact d'une vraie carte que Windows liste, SardiPing le refuse
  tant que son utilisateur n'a pas coché « Autoriser un assistant à redémarrer les cartes réseau » (décoché par défaut ; un
  assistant ne peut pas le cocher), refuse pendant un test de débit ou un autre redémarrage, et **Windows demande l'accord de
  l'utilisateur à l'écran** à chaque fois : l'assistant ne peut pas le donner. Ces refus sont ceux de SardiPing, pas seulement
  de ReefKit Tools : `sardiping.read_only` retire en plus tous les outils actifs.
- **Originaux intacts** : Shrimp'It n'écrit que de nouveaux fichiers (test sur le vrai serveur : empreinte de l'original
  inchangée).
- **Lecture seule** : en lecture seule, les outils d'écriture ne sont ni listés ni acceptés.
- **Panne isolée** : une application absente, incompatible ou en panne n'empêche pas les autres de fonctionner.
- **Configuration cassée = tout fermé** : un `config.json` illisible désactive tous les connecteurs et n'est jamais
  écrasé en silence.
- **Aucun secret** : le jeton Claminder n'est ni enregistré (aucune clé de configuration ne peut le contenir), ni journalisé
  (filtre sur `clm_…`, `Bearer …`), ni renvoyé dans une sortie CLI ou MCP, ni dans un message d'erreur.
- **stdout propre** : la sortie standard de ReefKit Tools ne porte que le protocole ; même un sous-processus qui écrit n'importe
  quoi sur la sienne ne peut pas la corrompre.
- **Pas de code découvert** : la liste des connecteurs est dans le programme ; une application détectée est seulement
  *lancée* comme programme séparé, jamais importée.
- **Réseau** : Claminder distant exige `https` (http n'est accepté que pour `localhost`) et un jeton envoyé en
  `Authorization: Bearer`. Shrimp'It et OctoTap n'utilisent pas le réseau.

## Manta Layers : dossiers, lecture seule, nouvelles versions

- **Lecture seule par défaut** : `mantalayers.read_only` est vrai à l'installation ; les 6 outils d'écriture ne sont alors
  ni listés ni acceptés, et le serveur est lancé avec `--read-only` (deuxième barrière, dans Manta Layers).
- **Deux contrôles de chemins** : ReefKit Tools résout chaque chemin (liens et jonctions suivis) et le refuse hors des
  dossiers autorisés ; le serveur Manta Layers refait la vérification de son côté et refuse aussi les racines de lecteur, les
  noms réservés Windows et les extensions inattendues.
- **Jamais d'écrasement** : aucun outil ne remplace un fichier existant ; un lot est écrit dans une nouvelle version
  (`-v2`, `-v3`…) après relecture du fichier produit. Le projet source est vérifié par empreinte entre le plan et
  l'application ; s'il a changé, l'application est refusée.
- **`confirm=true` n'est pas un accord humain** : c'est un garde-fou contre l'écriture par réflexe. La vraie protection
  est la lecture seule et les dossiers autorisés, que seul l'utilisateur règle (jamais un outil MCP).
- **Ni réseau, ni commande, ni code** : aucun outil n'ouvre de connexion, n'exécute une commande ou un script, ne
  télécharge une police ou un modèle.
- **Archives piégées** : taille, nombre d'entrées, doublons, noms dangereux (`..`, chemin absolu), archive chiffrée et taille
  décompressée des ressources sont contrôlés avant la lecture.
- **Limites** : 200 opérations, 500 calques ajoutés, 60 images par lot, canevas de 120 millions de pixels, 10 variantes.
- **Projet ouvert dans l'éditeur** : le serveur ne touche ni aux projets ouverts ni aux données de récupération de
  l'application ; il ne lit que ce qu'on lui désigne.

## Claminder : le jeton et la confirmation

- Le jeton (préfixe `clm_`) est lu dans la variable d'environnement dont le **nom** est `claminder.token_env`
  (`CLAMINDER_MCP_TOKEN` par défaut). Une variable d'environnement est visible des processus lancés par le même compte
  Windows : c'est le niveau de protection de la plupart des clients MCP. Créez un jeton dédié à ReefKit Tools et révoquez-le
  dans Claminder (*Paramètres › Agents IA*) si besoin.
- **Écriture désactivée par défaut** (`read_only: true`).
- Le flux est celui de Claminder : `propose_changes` prépare un lot, `apply_proposal` l'applique ; si l'utilisateur a
  prévalidé les opérations dans sa demande, `propose_changes(preapproved=true)` fait les deux en un appel (ponctuel,
  `idempotency_key` obligatoire, sans élargir les droits). ReefKit Tools n'appelle jamais `apply_proposal` ni ne positionne
  `preapproved` de lui-même. **Mais le serveur Claminder ne peut pas vérifier que l'utilisateur a donné son accord**, que ce soit avant le lot
  (`preapproved`) ou après (`apply_proposal`) : c'est l'assistant qui doit le demander ou le reconnaître (consigne dans les
  descriptions des outils). Gardez la lecture seule si vous ne
  faites pas confiance à votre assistant sur ce point, ou utilisez la CLI (`claminder apply` demande confirmation).
- ReefKit Tools n'accède jamais aux bases de données et ne contourne aucun service de Claminder.

## OctoTap : ce que ReefKit Tools empêche et ce qu'il ne peut pas

ReefKit Tools n'exécute **jamais** de macro, n'active aucun raccourci (un déclencheur est remis à « manuel »), n'envoie aucun
événement clavier ou souris, n'écrit pas dans les données d'OctoTap et ne touche pas au profil actif. Toute écriture
(même dans son dossier) exige `confirm=true` après un aperçu. Il refuse en plus la touche Windows et les raccourcis
système (Alt+F4, Ctrl+Alt+Suppr…) dans les actions, ce qu'OctoTap ne vérifie que pour les raccourcis de déclenchement.

Il **ne peut pas** garantir que le contenu d'une macro est inoffensif une fois que *vous* l'importez et la lancez dans
OctoTap : lisez l'aperçu et les avertissements (cible « fenêtre active », absence de condition d'arrêt, saisie de texte).

## Profil OctoTap : lecture seule et facultative

`octotap.profile_read` (désactivé par défaut) ajoute deux outils de **lecture** de `macros.json`. Le fichier n'est jamais
écrit, ni mis en quarantaine, ni verrouillé ; un format plus récent ou illisible est refusé. Les macros contiennent
parfois du texte saisi : l'activer revient à autoriser l'assistant à le lire. Pour « modifier », l'assistant enregistre une
copie dans le dossier de ReefKit Tools, que vous importez vous-même.

## JellyTimer : une horloge, des permissions, des suppressions

- **Une seule horloge** : ReefKit Tools n'ouvre jamais la base de JellyTimer et ne mesure aucun temps. Il lance `JellyTimer.exe
  --api` (processus court, liste d'arguments fixe, sans shell) qui parle au JellyTimer qui tourne par un canal local réservé
  à l'utilisateur Windows courant. Rien ne sonne sans moteur qui tourne vraiment : sinon `engine_unavailable`.
- **Démarrage** : un JellyTimer fermé est démarré seulement si `jellytimer.start_app` est vrai **et** que le connecteur n'est pas
  en lecture seule ; jamais pour `jellytimer_status`. Il est démarré hors du processus de l'assistant (fils du shell
  Windows) pour que la fin de la connexion ne l'arrête pas.
- **Permissions** : outils de lecture et d'écriture séparés, écriture masquée en lecture seule ; la politique « sans
  confirmation » des descriptions (démarrer, suspendre, modifier) ne contourne ni cela ni les dossiers autorisés. Les
  assistants ne peuvent ni changer ces permissions, ni l'accès « Assistants IA » de JellyTimer, ni son démarrage automatique ni
  ses raccourcis (liste blanche côté application).
- **Dossiers** : un son à importer et un export sont vérifiés ici (`resolve_inside`, liens résolus) avant d'être transmis ou
  écrits ; l'extension d'un export suit son format ; un fichier existant n'est remplacé qu'avec `confirm=true`.
- **Suppressions** : minuteur, alarmes, programme et son répondent `needs_confirmation` (aperçu) et ne changent rien sans
  `confirm=true`. Comme pour OctoTap et Claminder, c'est l'assistant qui le donne : rien ne prouve qu'il vous a demandé.
- **Aucune exécution** : aucun outil ne lance une commande ni n'exécute de code ; aucune musique n'est téléchargée.

## SeaV : des données personnelles, jamais écrasées sans accord

- **Un seul moteur** : ReefKit Tools ne lit ni n'écrit jamais l'espace de travail de SeaV. Il lance `SeaV.exe --api`
  (processus court, liste d'arguments fixe, sans shell) ; SeaV applique ses propres règles, fenêtre ouverte ou non.
- **Rien d'existant n'est remplacé ni supprimé sans accord** : un champ rempli, une suppression, une restauration, le
  remplacement d'une bibliothèque renvoient `needs_confirmation` et ne changent rien tant que `confirm=true` manque.
- **Suppression en lot limitée aux CV uniques** : `seav_document delete_unique` ne retire que des CV de type `unique`,
  après avoir listé ces CV ; un CV de référence cité est refusé, le dernier CV d'un espace de travail ne part jamais, le
  profil et les bibliothèques ne sont pas touchés, et chaque CV supprimé reste dans la sauvegarde.
- **Rien d'inventé** : les consignes des outils interdisent d'inventer expérience, diplôme, certification, compétence ou
  chiffre ; ce qu'un assistant ajoute ou importe est « à confirmer », marqué de sa source et de sa date, et **bloque
  l'export final** des CV qui l'impriment tant que l'utilisateur ne l'a pas confirmé.
- **Traductions jamais automatiques** : SeaV ne traduit rien lui-même. `seav_items add_translation` n'enregistre que le
  texte écrit par l'assistant, dans une langue cible, en « à confirmer » ; il n'écrase jamais l'autre version (une langue
  qui en a déjà une est refusée) et `link` / `unlink` ne modifient aucun texte (relier à un élément déjà lié demande `confirm`).
- **Chaque écriture est réversible** : sauvegarde complète avant écriture (`backups\…-api`), écriture tout ou rien, ligne de
  journal, `base_revision` pour refuser une écriture sur des données qui ont changé, verrou d'écriture court contre les
  accès simultanés (y compris la fenêtre).
- **Dossiers** : contrôlés ici puis par SeaV (`allow_dirs`) ; liens et `..` suivis avant de comparer. Sans dossier, les
  fichiers ne quittent pas l'espace de travail (`output\`, `import\`).
- **Lecture seule** : `seav.read_only` ne laisse que `seav_status`, `seav_search` et `seav_validate`. Les assistants ne
  peuvent ni changer les permissions, ni régler photo ou bannière image, ni exécuter une commande.
- **Limite** : SeaV n'a pas (encore) d'interrupteur « Assistants IA » dans ses réglages comme JellyTimer : l'accès se
  coupe côté ReefKit Tools (`connectors disable seav`).

## Limites connues

- `confirm=true` est donné par l'assistant : comme pour OctoTap et Claminder, rien ne prouve qu'il vous a demandé.
  Passez CoralPick en lecture seule (`connectors read-only coralpick on`) si vous ne voulez aucune écriture.

- Un assistant autorisé sur un dossier peut y lire et y créer des images ; ce n'est pas un bac à sable contre un
  assistant malveillant dans les dossiers qu'on lui confie.
- Entre le contrôle d'un chemin et son utilisation par Shrimp'It, une course avec un lien créé au même instant reste
  théoriquement possible (limite documentée de Shrimp'It ; même limite pour Manta Layers).
- Un assistant autorisé à écrire peut remplir le dossier de nouveaux projets et images : les limites de taille et de nombre
  s'appliquent à chaque appel, pas à l'ensemble du dossier.
- Une application ReefKit est repérée par l'état du launcher, le registre Windows, puis les dossiers absolus de `PATH` (jamais le
  dossier courant), et lancée avec `--version` pour lire sa version : ce n'est pas un bac à sable contre un programme
  malveillant déjà installé sur votre PC.
- `config.json` n'est pas signé : quiconque peut écrire dans votre profil peut y changer `shrimpit.command` (le
  programme lancé). C'est le même niveau de confiance que le profil lui-même.
- L'exécutable n'est pas signé numériquement (SmartScreen).
- Les journaux des applications pilotées (`logs\`) contiennent ce que ces applications écrivent sur leur sortie d'erreur
  (par exemple des chemins de fichiers) ; ReefKit Tools ne les filtre pas.
- OAuth de Claminder (connexion distante par navigateur) n'est pas pris en charge : seul le jeton statique l'est.
