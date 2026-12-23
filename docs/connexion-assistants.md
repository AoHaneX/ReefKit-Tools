# Connecter ReefKit Tools à un assistant IA

Ce guide explique comment brancher ReefKit Tools à Claude Code, Claude Desktop, Codex, Google Antigravity et Grok Build, à la main ou en
confiant le travail à un assistant (prompt prêt à copier plus bas). À partir de la version 1.2.0, ReefKit Launcher peut
aussi faire ces connexions lui-même, après votre confirmation (page **ReefKit Tools**).

## 1. Le chemin à utiliser

Installé par **ReefKit Launcher**, ReefKit Tools est joint par un chemin **permanent**, qui ne change pas quand l'outil est
mis à jour :

```text
%LOCALAPPDATA%\ReefKit\bin\reefkit-tools\reefkit-tools.exe
```

Sous un profil standard, cela donne `C:\Users\<vous>\AppData\Local\ReefKit\bin\reefkit-tools\reefkit-tools.exe`. N'utilisez
pas le chemin `…\Apps\reefkit-tools\versions\X.Y.Z\…` : il change à chaque version. Si vous avez installé le zip à la main,
utilisez le chemin de votre `reefkit-tools.exe` (et reprenez la configuration si vous le déplacez).

Vérifiez d'abord qu'il répond :

```powershell
& "$env:LOCALAPPDATA\ReefKit\bin\reefkit-tools\reefkit-tools.exe" --version
& "$env:LOCALAPPDATA\ReefKit\bin\reefkit-tools\reefkit-tools.exe" doctor
```

## 2. Autoriser des dossiers (Shrimp'It)

Les outils d'images n'agissent que dans les dossiers que vous autorisez. Un assistant ne peut pas élargir cette liste.

```powershell
$rk = "$env:LOCALAPPDATA\ReefKit\bin\reefkit-tools\reefkit-tools.exe"
& $rk config add-dir "$env:USERPROFILE\Pictures"
& $rk doctor        # Shrimp'It doit passer de not_configured à available
```

## 3. Déclarer le serveur dans chaque assistant

Dans tous les cas : **ajoutez la seule entrée `reefkit`**, ne remplacez jamais le fichier de configuration, et ne mettez
aucun jeton dans l'entrée (ReefKit Tools n'en a pas besoin). Faites une copie du fichier avant de le modifier.

### Claude Code

```powershell
claude mcp add --transport stdio --scope user reefkit -- "$env:LOCALAPPDATA\ReefKit\bin\reefkit-tools\reefkit-tools.exe" mcp
claude mcp list      # lancer depuis un dossier de confiance : reefkit doit afficher « Connected »
```

### Codex (application et CLI)

```powershell
codex mcp add reefkit -- "$env:LOCALAPPDATA\ReefKit\bin\reefkit-tools\reefkit-tools.exe" mcp
codex mcp get reefkit
```

La commande ajoute `[mcp_servers.reefkit]` à `~/.codex/config.toml` et laisse les autres serveurs. Pour de gros lots d'images,
ajoutez `tool_timeout_sec = 300` dans cette section. Les appels d'outils demandent votre approbation ; en mode non
interactif (`codex exec`), ils échouent avec « requires approval » tant que vous ne les approuvez pas. Pour une exécution
précise, vous pouvez passer `-c 'mcp_servers.reefkit.default_tools_approval_mode="approve"'` : cela approuve **tous** les
outils (écriture de fichiers comprise), ne l'inscrivez pas dans le fichier sans raison.

### Claude Desktop

Ouvrez le fichier `claude_desktop_config.json` : *Paramètres › Développeur › Modifier la config* ouvre le bon dossier. Selon
l'installation, il se trouve dans `%APPDATA%\Claude\`, dans `%LOCALAPPDATA%\Packages\Claude_*\LocalCache\Roaming\Claude\`
ou, sur le PC où ce guide a été vérifié, dans `%LOCALAPPDATA%\Claude-Data\claude_*\`. Ajoutez la clé `reefkit` à l'objet
`mcpServers` existant (créez l'objet s'il manque) :

```json
{
  "mcpServers": {
    "reefkit": {
      "command": "C:\\Users\\<vous>\\AppData\\Local\\ReefKit\\bin\\reefkit-tools\\reefkit-tools.exe",
      "args": ["mcp"]
    }
  }
}
```

Les antislashs sont doublés en JSON, et il faut le chemin complet (pas de `%LOCALAPPDATA%`). **Redémarrez Claude Desktop**
(quittez-le par la zone de notification) : le fichier n'est lu qu'au démarrage.

### Google Antigravity

Dans Antigravity : *Manage MCP Servers › View raw config*, ou le fichier `~/.gemini/config/mcp_config.json` (chemin constaté
sur le PC de vérification). Même entrée que pour Claude Desktop, dans `mcpServers`. Si le fichier est vide, écrivez
l'objet complet ci-dessus. Redémarrez Antigravity.

### Grok Build

```powershell
grok mcp add -s user reefkit -- "$env:LOCALAPPDATA\ReefKit\bin\reefkit-tools\reefkit-tools.exe" mcp
grok mcp doctor reefkit
```

Forme utilisée par la connexion automatique du launcher ; non testée avec un Grok Build réel.

### Autres clients

Tout client MCP qui lance un programme local : commande = le chemin ci-dessus, argument = `mcp`. Les clients web (ChatGPT,
Claude, Gemini dans un navigateur) n'acceptent que des serveurs distants et ne conviennent pas.

## 4. Éviter les doublons avec Shrimp'It

ReefKit Tools expose déjà les outils de Shrimp'It (`shrimpit_compress_images`, etc.). Si un assistant a aussi un serveur
`shrimpit-mcp` ajouté directement, il verra deux serveurs d'images. Cherchez :

- l'extension Shrimp'It de Claude Desktop (*Paramètres › Extensions*) : **désactivez-la** (sa liste de dossiers autorisés est
  à recopier avec `reefkit-tools config add-dir`) ;
- une entrée `shrimpit` dans `claude mcp list`, `codex mcp list` ou le fichier d'Antigravity : `claude mcp remove`,
  `codex mcp remove`, ou supprimez l'entrée à la main ;
- un `.mcp.json`, `.codex\config.toml` ou `.agents\mcp_config.json` **dans un dossier de projet** : ils ne valent que
  pour ce dossier, vous pouvez les garder si vous y travaillez avec ce serveur seul.

## 5. Vérifier

1. `reefkit-tools doctor` : chaque application doit être `available` ou `not_installed` avec une raison claire.
2. Dans l'assistant (après redémarrage si nécessaire) : « Appelle `reefkit_status` », puis « liste les connecteurs ».
3. Un essai réel et sans risque : copiez une image dans un dossier autorisé et demandez « compresse cette image en WebP
   qualité 80 avec ReefKit ». L'original n'est jamais modifié ; un nouveau fichier `…-min.webp` apparaît.

## 6. Prompt à copier-coller pour qu'un assistant configure tout seul

À coller dans un assistant qui peut lire et écrire des fichiers et lancer des commandes sur votre PC (Claude Code, Codex…) :

````text
Configure le serveur MCP « ReefKit Tools » pour moi, sans rien casser de ma configuration actuelle.

Chemin du serveur (permanent, il survit aux mises à jour) :
%LOCALAPPDATA%\ReefKit\bin\reefkit-tools\reefkit-tools.exe
Argument de lancement : mcp. Nom du serveur : reefkit.

Règles à respecter strictement :
1. Vérifie que le fichier existe et que `<chemin> --version` répond. Sinon, arrête-toi et dis-moi d'installer
   « ReefKit Tools » depuis ReefKit Launcher.
2. Demande-moi quels assistants configurer parmi : Claude Code, Claude Desktop, Codex, Google Antigravity, Grok Build.
3. Pour chacun, avant toute modification : copie le fichier de configuration sous le même nom + `.avant-reefkit`, lis-le,
   puis ajoute UNIQUEMENT l'entrée `reefkit` (command = chemin complet développé, args = ["mcp"]). Ne réécris jamais le
   fichier entier, conserve tous les autres serveurs et réglages, garde un JSON/TOML valide. Préfère la commande officielle
   du client quand elle existe (`claude mcp add --transport stdio --scope user reefkit -- <chemin> mcp`,
   `codex mcp add reefkit -- <chemin> mcp`, `grok mcp add -s user reefkit -- <chemin> mcp`).
4. N'affiche jamais le contenu des variables d'environnement, jetons ou mots de passe que tu croiserais dans ces fichiers
   et n'en copie aucun dans l'entrée `reefkit`.
5. Cherche un serveur Shrimp'It individuel déjà configuré (`shrimpit`, `shrimpit-mcp`, extension Claude Desktop,
   `.mcp.json` de projet). Ne le supprime pas toi-même : dis-moi où il est et propose de le désactiver, car ReefKit Tools
   expose déjà les mêmes outils.
6. N'autorise aucun dossier (`reefkit-tools config add-dir`) sans que je te donne la liste.
7. À la fin, lance `<chemin> doctor` et la commande de santé du client (`claude mcp list`, `codex mcp get reefkit`), dis-moi
   si je dois redémarrer le client, et résume : fichiers modifiés, sauvegardes créées, ce qui est vérifié, ce qui ne l'est pas.
````

Si l'assistant échoue ou se trompe, restaurez le fichier `.avant-reefkit` correspondant.
