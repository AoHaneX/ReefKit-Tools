# ReefKit Tools

Unified CLI and MCP server for ReefKit applications. Local-first, open-source and AI-friendly.

ReefKit Tools est un petit programme local qui permet à un assistant IA (ou à vous, en ligne de commande) d'utiliser
les applications de la suite ReefKit. On le connecte **une seule fois** à l'assistant ; chaque application compatible
installée sur le PC s'ajoute ensuite à ses outils, dans la limite des permissions que vous avez accordées.

> **État : version 0.1.0, première version publique.** Ce qui est annoncé ici a été testé ; ce qui ne l'est pas est
> signalé dans [docs/connectors.md](docs/connectors.md#maturité) et [docs/mcp.md](docs/mcp.md#connecter-un-client).

```mermaid
flowchart LR
    You["Vous (terminal)"] -->|CLI| T["reefkit-tools.exe"]
    AI["Assistant IA"] -->|"MCP (stdio)"| T
    T --> S["Shrimp'It"]
    T --> C["Claminder (facultatif)"]
    T --> O["OctoTap"]
```

## Ce que ça fait

| Application | Ce que l'assistant peut faire | Comment |
| --- | --- | --- |
| **Shrimp'It** | compresser, convertir, agrandir des images | pilote le serveur `shrimpit-mcp` de Shrimp'It, dans les dossiers que vous autorisez |
| **Claminder** | chercher des tâches, voir le planning, proposer des modifications | pilote le connecteur MCP officiel de Claminder (local ou distant) ; rien n'est appliqué sans votre accord |
| **OctoTap** | concevoir et valider des macros, lire celles de votre profil (si vous l'autorisez) | écrit des fichiers `.octotap.json` que vous importez vous-même dans OctoTap ; rien n'est exécuté |

Une application absente ou en panne n'empêche pas les autres de fonctionner : ses outils ne sont simplement pas proposés.

## Installation

- **Avec ReefKit Launcher** (recommandé) : *ReefKit Tools* est une entrée facultative de type « outil » ; le launcher
  l'installe, le met à jour et le désinstalle, et sa fiche donne la commande MCP à copier.
- **À la main** : télécharger `ReefKitTools-vX.Y.Z-win64.zip` et `SHA256SUMS.txt` depuis les
  [releases](https://github.com/AoHaneX/ReefKit-Tools/releases), vérifier l'empreinte, extraire `reefkit-tools.exe`
  dans un dossier stable. Python n'est pas nécessaire. Détails : [docs/installation.md](docs/installation.md).

## Démarrage rapide

```powershell
reefkit-tools doctor                           # que voit ReefKit Tools sur ce PC ?
reefkit-tools config add-dir "C:\Users\moi\Images"   # autoriser un dossier pour Shrimp'It
reefkit-tools shrimpit compress photo.png --quality 80
reefkit-tools mcp                              # serveur MCP (lancé par l'assistant, pas à la main)
```

Connecter un assistant : [guide pas à pas et prompt de configuration](docs/connexion-assistants.md), [détails MCP](docs/mcp.md#connecter-un-client). Toutes les commandes : [docs/cli.md](docs/cli.md).

## Principes

- **Local d'abord** : aucun serveur web, aucune connexion réseau pour Shrimp'It et OctoTap.
- **Moindre privilège** : dossiers autorisés un par un, Claminder en lecture seule par défaut, profil OctoTap illisible
  tant que vous ne l'autorisez pas, aucun outil ne permet d'exécuter une commande ou du code, aucun outil ne modifie les
  permissions.
- **Aucun secret stocké** : le jeton Claminder reste dans une variable d'environnement ; la configuration n'en contient
  que le nom.
- **Une seule logique** : la CLI et le serveur MCP passent par le même code, donc donnent le même résultat.

## Documentation

[Architecture](docs/architecture.md) · [Installation](docs/installation.md) · [CLI](docs/cli.md) · [MCP](docs/mcp.md) ·
[Sécurité](docs/security.md) · [Connecteurs](docs/connectors.md) · [Développement](docs/development.md) ·
[Intégration au launcher](docs/launcher-integration.md) · [Journal des modifications](CHANGELOG.md)

## Licence

Code sous [licence MIT](LICENSE). Les fichiers `connectors/octotap/vendor/` sont des copies figées de modules d'OctoTap
(MIT, même auteur), voir [docs/connectors.md](docs/connectors.md#octotap).
