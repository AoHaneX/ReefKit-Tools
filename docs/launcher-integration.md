# Intégration à ReefKit Launcher

**Rien n'a été modifié dans le launcher** pendant cette phase. Ce document décrit ce qu'il permet aujourd'hui et ce qu'il
faudrait changer (constats tirés de la lecture du code du launcher, non exécutés).

Le launcher sera seul responsable de l'installation et des mises à jour de ReefKit Tools ; ReefKit Tools n'a pas de mise à
jour automatique propre. Sa configuration est hors du dossier du programme, donc conservée.

## Ce que ReefKit Tools attend

- Une release GitHub qui suit la convention des releases ReefKit (`Reefkit/docs/conventions-releases.md`) : tag `vX.Y.Z`, archive
  `ReefKitTools-vX.Y.Z-win64.zip` avec `reefkit-tools.exe` **à la racine**, `SHA256SUMS.txt`. `scripts/build_windows.ps1`
  produit exactement cela (hors installeur Inno Setup, qui est inutile pour un outil).
- Que le launcher enregistre l'installation dans `state.json` (`installs.<id>.executable`), ce que ReefKit Tools lit pour
  détecter **les autres** applications (Shrimp'It, Claminder, OctoTap).

## Entrée de catalogue possible aujourd'hui

```json
{
  "id": "reefkit-tools",
  "displayName": "ReefKit Tools",
  "description": "Relie vos applications ReefKit aux assistants IA, en ligne de commande et en MCP.",
  "status": "available",
  "developmentBuilds": false,
  "icon": "reefkit-tools.png",
  "distribution": { "provider": "github-releases", "repository": "AoHaneX/reefkit-tools", "channel": "latest" },
  "availableVersion": "0.1.0",
  "platform": { "os": "windows", "arch": "x64", "minOsVersion": "10.0" },
  "tag": "v{version}",
  "assets": { "portable": "ReefKitTools-v{version}-win64.zip", "checksums": "SHA256SUMS.txt" },
  "executable": { "name": "reefkit-tools.exe", "relativePath": "reefkit-tools.exe" },
  "install": { "types": ["portable"], "preferred": "portable" },
  "userData": [{ "path": "%LOCALAPPDATA%\\ReefKit\\Tools", "content": "Configuration, journaux et macros générées" }],
  "requirements": [],
  "compatibility": { "firstConventionVersion": "0.1.0", "legacy": [] }
}
```

Limites de cette entrée : le dépôt `AoHaneX/reefkit-tools` est un nom **à décider** ; `AoHaneX` est le seul propriétaire
accepté (`ALLOWED_OWNERS`). `Claminder` n'a pas de bloc `distribution` (pas publié) : tant que c'est le cas, le launcher
ne peut pas l'installer, mais ReefKit Tools sait utiliser une installation que le launcher connaît. `OctoTap` est « planned »
dans le catalogue alors que le dépôt contient une version 1.0.0.

## Évolutions du launcher nécessaires

| Besoin | Pourquoi | Piste |
| --- | --- | --- |
| Un type d'entrée « outil » | le launcher affiche un bouton **Lancer**, crée un raccourci du menu Démarrer et suit les instances ouvertes ; un programme en ligne de commande n'en a pas besoin | champ du catalogue (`kind: "tool"`) à ajouter au schéma (`additionalProperties: false`) et à `parse_catalog` ; masquer Lancer, raccourci et suivi pour ce type |
| `PATH` | pour taper `reefkit-tools` dans un terminal | aucune gestion du `PATH` aujourd'hui : écrire `HKCU\Environment\Path`, diffuser `WM_SETTINGCHANGE`, retirer à la désinstallation. Pas indispensable : les clients MCP prennent un chemin complet |
| Aide à la connexion d'un assistant | éviter à l'utilisateur de chercher le chemin | action « Copier la commande MCP » ou affichage de `"<chemin>\reefkit-tools.exe" mcp` dans la fiche |
| Version d'un portable remplacé à la main | non détecté aujourd'hui | hors sujet de ReefKit Tools, mais ReefKit Tools lit la version de ses cibles par `--version`/MCP, pas par `state.json` |
| Installation de `shrimpit-mcp.exe` | la version de Shrimp'It installée par le launcher n'a pas le serveur MCP | l'inclure dans l'archive de Shrimp'It (ou ajouter `ShrimpIt.exe --mcp`) : ReefKit Tools le trouve alors à côté de `ShrimpIt.exe` sans réglage |

## Évolutions des autres dépôts (non faites)

| Dépôt | Évolution | Effet |
| --- | --- | --- |
| Shrimp'It | livrer `shrimpit-mcp.exe` avec l'application ; corriger `docs/mcp.md` (cite `v1.4.0` alors que le code est en `1.3.0`) | détection sans réglage ; versions cohérentes |
| Claminder | publier une release et une entrée de catalogue ; ajouter l'OAuth ou un jeton de longue durée documenté pour le mode distant ; corriger `docs/mcp.md` (`list_trash` absent, `birthday.create` dans les ajouts directs) | installation par le launcher ; connexion distante par navigateur |
| OctoTap | un module de service sans fenêtre (paquet « core » sans Qt) et/ou une CLI `import`/`export`/`validate` ; un JSON Schema du format ; un verrou ou une IPC avec l'instance ouverte | intégration complète au lieu de fichiers ; validation sans copie de code |
| OctoTap (défauts relevés à la lecture, à vérifier) | un fichier de version plus récente est mis en quarantaine puis écrasé à la sauvegarde suivante ; `key_combo` n'est pas contrôlé contre les raccourcis réservés ; l'action de démarrage manuel accepte une cible « fenêtre active » | sécurité et intégrité des données |
