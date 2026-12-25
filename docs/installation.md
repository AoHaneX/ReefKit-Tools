# Installation

## Prérequis

Windows 11 x64. Python n'est pas nécessaire : `reefkit-tools.exe` embarque tout. Les applications ReefKit sont
facultatives ; installez celles que vous voulez piloter.

## Obtenir le programme

**Avec ReefKit Launcher** (recommandé) : installer l'entrée « ReefKit Tools » ; la fiche donne les commandes à copier pour
votre assistant, avec un chemin permanent qui survit aux mises à jour ([docs/launcher-integration.md](launcher-integration.md)).

**À la main** : télécharger `ReefKitTools-vX.Y.Z-win64.zip` et `SHA256SUMS.txt`, vérifier l'empreinte,
extraire `reefkit-tools.exe` dans un dossier stable.

```powershell
(Get-FileHash .\ReefKitTools-v1.2.1-win64.zip -Algorithm SHA256).Hash.ToLower()
Get-Content .\SHA256SUMS.txt
```

L'exécutable n'est pas signé : Windows peut afficher « Windows a protégé votre ordinateur » (*Informations
complémentaires* puis *Exécuter quand même*). La mise à jour consiste à remplacer le fichier ; la configuration est
conservée (elle vit dans `%LOCALAPPDATA%\ReefKit\Tools`, hors du dossier du programme).

## Premier réglage

```powershell
reefkit-tools --version
reefkit-tools doctor
```

`doctor` indique, pour chaque application, l'un des états `available`, `not_installed`, `disabled`, `not_configured`,
`incompatible` ou `connection_error`, avec la raison. `doctor --deep` démarre les applications pour tester la connexion.

| Application | Ce qu'il faut | Réglage |
| --- | --- | --- |
| Shrimp'It | le serveur `shrimpit-mcp.exe` (voir [connecteurs](connectors.md#shrimpit)) et un dossier autorisé | `reefkit-tools config add-dir "C:\Users\moi\Images"` |
| Claminder | un connecteur MCP (local ou distant) et un jeton dans une variable d'environnement | voir [Claminder](connectors.md#claminder) |
| OctoTap | rien : ReefKit Tools écrit des fichiers dans son propre dossier ; la lecture de votre profil OctoTap est facultative | `octotap.workspace` pour déplacer le dossier ; `reefkit-tools config set octotap.profile_read true` pour lire vos macros (lecture seule) |

## Où sont les données

| Quoi | Où |
| --- | --- |
| Configuration | `%LOCALAPPDATA%\ReefKit\Tools\config.json` |
| Journaux des applications pilotées | `%LOCALAPPDATA%\ReefKit\Tools\logs\` |
| Macros OctoTap générées | `%LOCALAPPDATA%\ReefKit\Tools\octotap\macros\` |

`REEFKIT_TOOLS_HOME` remplace le dossier `ReefKit Tools` (utile pour un essai isolé). Désinstaller = supprimer
`reefkit-tools.exe` ; supprimez ce dossier pour effacer aussi la configuration.

## Connecter un assistant

Voir le [guide de connexion](connexion-assistants.md) (pas à pas et prompt de configuration automatique) et [docs/mcp.md](mcp.md#connecter-un-client).
