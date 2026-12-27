# ReefKit Tools

Unified CLI and MCP server for ReefKit applications. Local-first, open-source and AI-friendly.

ReefKit Tools est un petit programme local qui permet à un assistant IA (ou à vous, en ligne de commande) d'utiliser
les applications de la suite ReefKit. On le connecte **une seule fois** à l'assistant ; chaque application compatible
installée sur le PC s'ajoute ensuite à ses outils, dans la limite des permissions que vous avez accordées.

> **État : version 1.2.1.** Ce qui est annoncé ici a été testé ; ce qui ne l'est pas est
> signalé dans [docs/connectors.md](docs/connectors.md#maturité) et [docs/mcp.md](docs/mcp.md#connecter-un-client).

```mermaid
flowchart LR
    You["Vous (terminal)"] -->|CLI| T["reefkit-tools.exe"]
    AI["Assistant IA"] -->|"MCP (stdio)"| T
    T --> S["Shrimp'It"]
    T --> O["OctoTap"]
    T --> P["CoralPick"]
    T --> M["Manta Layers"]
    T --> D["SardiPing"]
```

## Ce que ça fait

| Application | Ce que l'assistant peut faire | Comment |
| --- | --- | --- |
| **Shrimp'It** | compresser, convertir, agrandir des images | pilote le serveur `shrimpit-mcp` de Shrimp'It, dans les dossiers que vous autorisez |
| **OctoTap** | concevoir et valider des macros, lire celles de votre profil (si vous l'autorisez) | écrit des fichiers `.octotap.json` que vous importez vous-même dans OctoTap ; rien n'est exécuté |
| **CoralPick** (1.1.0 ou plus) | extraire les couleurs d'une image, gérer les palettes, harmonies, contraste, exports (CSS, QSS, Tailwind, JSON, texte, PNG) | demande à CoralPick lui-même ; la fenêtre ouverte se met à jour, rien n'est remplacé sans votre accord |
| **Manta Layers** (1.3.0 ou plus) | inspecter, modifier par lot, prévisualiser et exporter des projets `.manta` | pilote `mantalayers-mcp` de Manta Layers ; lecture seule par défaut, jamais d'écrasement : chaque lot produit un nouveau fichier |
| **SardiPing** (1.0.0 ou plus) | état de la connexion, débit, volume, consommation par programme, pannes, diagnostic, tests de débit, cartes réseau ; redémarrer les cartes si vous l'autorisez | demande à SardiPing lui-même (une seule surveillance) ; le redémarrage reste refusé tant que vous ne le cochez pas dans SardiPing, et Windows demande votre accord à l'écran |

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
reefkit-tools config add-dir "C:\Users\moi\Images"   # autoriser un dossier, pour toutes les applications
reefkit-tools shrimpit compress photo.png --quality 80
reefkit-tools coralpick extract illustration.png --save-as "Illustration marine"
reefkit-tools coralpick export css --name "Illustration marine" -o theme.css
reefkit-tools mcp                              # serveur MCP (lancé par l'assistant, pas à la main)
```

Une fois l'assistant connecté, vous pouvez simplement lui demander :

> Analyse cette illustration, extrais ses dix couleurs principales et enregistre-les dans CoralPick sous le nom
> « Illustration marine ».

> Utilise la palette « Illustration marine » pour créer le thème graphique de mon application et exporte-la en CSS.

Les images lues et les fichiers exportés doivent se trouver dans un dossier autorisé (`config add-dir`), et CoralPick
doit avoir été ouvert au moins une fois.

Connecter un assistant : [guide pas à pas et prompt de configuration](docs/connexion-assistants.md), [détails MCP](docs/mcp.md#connecter-un-client). Toutes les commandes : [docs/cli.md](docs/cli.md).

## Principes

- **Local d'abord** : aucun serveur web, aucune connexion réseau pour Shrimp'It, OctoTap et CoralPick.
- **Moindre privilège** : dossiers autorisés un par un, profil OctoTap illisible tant que vous ne l'autorisez pas, aucun outil ne permet d'exécuter une commande ou du code, aucun outil ne modifie les
  permissions.
- **Aucun secret stocké** : la configuration ne contient ni jeton ni mot de passe.
- **Une seule logique** : la CLI et le serveur MCP passent par le même code, donc donnent le même résultat.

## Documentation

[Architecture](docs/architecture.md) · [Installation](docs/installation.md) · [CLI](docs/cli.md) · [MCP](docs/mcp.md) ·
[Sécurité](docs/security.md) · [Connecteurs](docs/connectors.md) · [Développement](docs/development.md) ·
[Intégration au launcher](docs/launcher-integration.md) · [Journal des modifications](CHANGELOG.md)

## Licence

Code sous [licence MIT](LICENSE). Les fichiers `connectors/octotap/vendor/` sont des copies figées de modules d'OctoTap
(MIT, même auteur), voir [docs/connectors.md](docs/connectors.md#octotap).
