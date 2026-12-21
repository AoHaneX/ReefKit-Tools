# ReefKit Bridge

ReefKit Bridge est un petit programme local qui permet à un assistant IA (ou à vous, en ligne de commande) d'utiliser
les applications de la suite ReefKit. On le connecte **une seule fois** à l'assistant ; chaque application compatible
installée sur le PC s'ajoute ensuite à ses outils, dans la limite des permissions que vous avez accordées.

> **État : version 0.1.0, non publiée.** Tout ce qui est annoncé ici est testé ; ce qui ne l'est pas est signalé
> dans [docs/connectors.md](docs/connectors.md#maturité).

## Ce que ça fait

| Application | Ce que l'assistant peut faire | Comment |
| --- | --- | --- |
| **Shrimp'It** | compresser, convertir, agrandir des images | pilote le serveur `shrimpit-mcp` de Shrimp'It, dans les dossiers que vous autorisez |
| **Claminder** | chercher des tâches, voir le planning, proposer des modifications | pilote le connecteur MCP officiel de Claminder (local ou distant) ; rien n'est appliqué sans votre accord |
| **OctoTap** | concevoir et valider des macros | écrit des fichiers `.octotap.json` que vous importez vous-même dans OctoTap ; rien n'est exécuté |

Une application absente ou en panne n'empêche pas les autres de fonctionner : ses outils ne sont simplement pas proposés.

## Démarrage rapide

```powershell
reefkit-bridge doctor                          # que voit le Bridge sur ce PC ?
reefkit-bridge config add-dir "C:\Users\moi\Images"   # autoriser un dossier pour Shrimp'It
reefkit-bridge shrimpit compress photo.png --quality 80
reefkit-bridge mcp                             # serveur MCP (lancé par l'assistant, pas à la main)
```

Connecter un assistant : [docs/mcp.md](docs/mcp.md#connecter-un-client). Toutes les commandes : [docs/cli.md](docs/cli.md).

## Principes

- **Local d'abord** : aucun serveur web, aucune connexion réseau pour Shrimp'It et OctoTap.
- **Moindre privilège** : dossiers autorisés un par un, Claminder en lecture seule par défaut, aucun outil ne permet
  d'exécuter une commande ou du code, aucun outil ne modifie les permissions.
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
