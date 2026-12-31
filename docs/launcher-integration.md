# Intégration à ReefKit Launcher

ReefKit Launcher installe et met à jour ReefKit Tools. ReefKit Tools n'a pas de mise à jour automatique propre ; sa
configuration vit hors du dossier du programme (`%LOCALAPPDATA%\ReefKit\Tools`), donc elle survit aux mises à jour et à la
désinstallation.

## Ce que fait le launcher

Un nouveau type d'entrée de catalogue, `kind: "tool"`, a été ajouté au launcher (décision documentée dans `docs/ARCHITECTURE.md` du launcher). Pour un outil :

- pas de bouton **Lancer** ni **Fermer**, pas de raccourci du menu Démarrer, pas de suivi d'instance ;
- Installer, Mettre à jour et Désinstaller fonctionnent comme pour une application (ZIP portable, SHA-256 vérifié) ;
- à partir du launcher 1.2.0, ReefKit Tools a sa **page dédiée** (entrée sous Accueil) : connexion automatique des
  assistants, prompt et configuration manuelle, état des connecteurs (`connectors list --json`), activation, lecture
  seule et dossiers autorisés (via la CLI), diagnostic avec un vrai échange MCP ;
- après confirmation de l'utilisateur, le launcher peut écrire l'entrée `reefkit` dans la configuration d'un assistant
  (sauvegarde préalable, voir `docs/ARCHITECTURE.md` du launcher) ; il n'écrit jamais le fichier de configuration de
  ReefKit Tools (il passe par la CLI) ;
- le launcher entretient un **point de lancement permanent**, `%LOCALAPPDATA%\ReefKit\bin\reefkit-tools\reefkit-tools.exe`
  (une jonction vers le dossier de la version installée) : les commandes copiées pour les assistants ne changent jamais ;
  une mise à jour, manuelle ou automatique, ne demande aucune reconfiguration. Un assistant qui garde le serveur ouvert
  continue sur l'ancienne version jusqu'à sa prochaine ouverture ;
- si la jonction manque, la fiche se rabat sur le chemin réel de la version (qui change à chaque mise à jour).

ReefKit Tools lit `state.json` du launcher (`installs.<id>.executable`) pour retrouver les autres applications. Il ne
l'écrit jamais.

```mermaid
flowchart LR
    L[ReefKit Launcher] -- installe --> T[reefkit-tools.exe]
    L -- state.json --> T
    T -- lit le chemin --> S[Shrimp'It\nmcp\shrimpit-mcp.exe]
    T -- lit le chemin --> C[Claminder]
    T -- lit le chemin --> O[OctoTap]
    T -- lit le chemin --> P[CoralPick]
    A[Assistant IA] -- stdio MCP --> T
```

## Release attendue

Convention des releases ReefKit : tag `vX.Y.Z`, `ReefKitTools-vX.Y.Z-win64.zip` avec `reefkit-tools.exe` **à la racine**,
`SHA256SUMS.txt`. `scripts/build_windows.ps1` produit exactement cela (pas d'installeur : inutile pour un outil en ligne de
commande). L'entrée `reefkit-tools` du catalogue du launcher pointe sur `AoHaneX/ReefKit-Tools`.

## Shrimp'It

Le serveur MCP de Shrimp'It est livré **dans le dossier de l'application** (`mcp\shrimpit-mcp.exe`) à partir de la
version 1.4.0 (publiée le 2026-12-21). ReefKit Tools le cherche dans `<dossier de ShrimpIt.exe>\mcp` puis à côté de `ShrimpIt.exe`. Avant 1.4.0, le
diagnostic indique « installed but shrimpit-mcp.exe was not found ».

## CoralPick

L'interface assistant existe depuis CoralPick 1.1.0 ; ReefKit Tools reconnaît sa présence au fichier
`_internal\coralpick\assets\agent.json` sans lancer l'application. Le catalogue du launcher liste `coralpick` parmi les
applications compatibles de `reefkit-tools`.

## SardiPing

L'interface assistant est dans l'application (`SardiPing.exe --api`) ; ReefKit Tools reconnaît sa présence au fichier
`_internal\sardiping\assets\agent.json` (à côté de `SardiPing.exe`, identifiant du launcher `sardiping`, AppId Inno
`{6CF2534F-AE91-4B01-86B8-D05B77311BB1}`) sans lancer l'application. La version 1.0.0 offre quatorze opérations ; la
consommation par programme, la liste et le redémarrage des cartes demandent une version plus récente : sur une 1.0.0, ces
trois outils répondent « Update SardiPing » (`unavailable`), les autres fonctionnent. Aucun changement du launcher.

## JellyTimer

L'interface assistant existe depuis JellyTimer 1.0.0 ; ReefKit Tools reconnaît sa présence au fichier
`_internal\jellytimer\assets\agent.json` (`{"api": 1, "version": "…"}`) sans lancer l'application. Identifiant du launcher :
`jellytimer` (clé `installs.jellytimer.executable` de `state.json`), AppId Inno Setup `{6CBE0493-0B43-4F21-8BD2-0EA1B35FBF4D}`.
Le launcher n'a rien à changer : il installe l'archive ou l'installateur tel quel ; `reefkit-tools connectors refresh` détecte la version installée.

## SeaV

L'interface assistant existe depuis SeaV 0.2.0 (publié en accès caché : une application cachée du launcher, débloquée par un code) ; ReefKit Tools reconnaît sa présence au fichier
`_internal\seav\assets\agent.json` (`{"api": 1, "version": "…"}`) sans lancer l'application. Identifiant du launcher :
`seav` (clé `installs.seav.executable` de `state.json`), AppId Inno Setup `{4FE72B6D-DCC5-4334-8BC4-1BF720CD1821}`.
Le launcher n'a rien à changer. Tant que SeaV n'est pas public, le connecteur n'est listé que sur un PC qui l'a ; à la
publication, retirer `unlisted_until_found` du connecteur et ajouter une ligne d'aide au groupe `seav` de la CLI.

## Manta Layers

Le serveur MCP de Manta Layers est livré **dans le dossier de l'application** (`mcp\mantalayers-mcp.exe`) à partir de la
version 1.3.0 : un exécutable console autonome (sans Python), à côté de `MantaLayers.exe`. ReefKit Tools le cherche dans
`<dossier de MantaLayers.exe>\mcp` puis à côté de `MantaLayers.exe` (identifiant du launcher `manta-layers`). Le launcher
n'a rien à changer : il installe le ZIP ou l'installateur tel quel. Une session MCP ouverte avant la mise à jour de
Manta Layers garde l'ancien serveur : relancer l'assistant (ou `reefkit-tools connectors refresh`) pour prendre le nouveau.

## Ce qui n'est pas fait

| Sujet | État |
| --- | --- |
| `PATH` (taper `reefkit-tools` dans un terminal) | non géré ; les assistants MCP prennent un chemin complet |
| Configuration directe des assistants | launcher 1.2.0 : automatique après confirmation ; le serveur n'enregistre pas quel client s'est connecté, donc la connexion n'est vérifiable que pour Claude Code et Grok Build |
| Claminder | pas de release publiée : le launcher ne peut pas l'installer ; ReefKit Tools utilise une installation connue |
| OctoTap | pas de CLI, pas de verrou entre instance ouverte et fichiers JSON : seule la lecture du profil est offerte, en option |
| OctoTap (défauts relevés à la lecture) | un fichier de version plus récente est mis en quarantaine puis écrasé ; `key_combo` non contrôlé contre les raccourcis réservés ; démarrage manuel avec une cible « fenêtre active » |
