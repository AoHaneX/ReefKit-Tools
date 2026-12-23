# Architecture

## Vue d'ensemble

```mermaid
flowchart LR
    H["Humain ou script"] -->|CLI| CLI["cli.py"]
    A["Assistant IA"] -->|"MCP (stdio)"| MCP["mcp_server.py"]
    CLI --> B["Hub.call_tool"]
    MCP --> B
    B --> P["Configuration et permissions"]
    B --> S["Connecteur Shrimp'It"]
    B --> C["Connecteur Claminder"]
    B --> O["Connecteur OctoTap"]
    B --> K["Connecteur CoralPick"]
    S -->|"MCP stdio, sous-processus"| SM["shrimpit-mcp.exe"]
    C -->|"stdio local ou HTTP + jeton"| CM["Connecteur MCP de Claminder"]
    O -->|"fichiers .octotap.json"| W[("Espace de travail")]
    K -->|"CoralPick.exe --api, fichiers JSON"| CP["CoralPick"]
```

La CLI et le serveur MCP ne contiennent **aucune logique métier** : ils traduisent leur entrée en un appel
`Hub.call_tool(nom, arguments)` et mettent en forme la réponse. Les permissions, la validation et les erreurs sont donc
identiques des deux côtés (test : `test_cli_and_mcp_return_the_same_result`).

## Choix de conception

| Choix | Pourquoi |
| --- | --- |
| ReefKit Tools **pilote** les serveurs MCP existants (sous-processus) au lieu d'importer leur code | pas de copie de logique métier, pas de dépendance à PySide6, une distribution `.exe` autonome ; les protections propres à chaque application restent actives (défense en profondeur) |
| Exception OctoTap : copie figée de `models.py` et `keys.py` | OctoTap n'a ni interface sans fenêtre ni noyau séparé de Qt. Ces deux modules sont purs ; un test de contrat vérifie qu'ils restent identiques aux sources et que l'importeur officiel accepte les fichiers produits |
| Une connexion longue par application, tenue par une tâche d'arrière-plan | les portées `anyio` doivent être fermées par la tâche qui les ouvre, alors que les appels arrivent de tâches différentes |
| Liste de connecteurs **statique** dans le code | rien n'est jamais chargé depuis un dossier détecté |
| `argparse` plutôt que Typer | aucune dépendance de plus, sortie standard maîtrisée |
| Outils décrits à la main (schémas Pydantic) plutôt que relayés dynamiquement | descriptions courtes, outils masqués selon les permissions, aucune dépendance au démarrage de l'application pour lister les outils |

## Modules

```text
src/reefkit_tools/
    cli.py               commandes, codes de sortie, rendu texte/JSON
    mcp_server.py        serveur MCP stdio (SDK officiel, API bas niveau)
    core/
        registry.py      Hub : états, outils exposés, appel d'un outil
        configuration.py fichier JSON validé (Pydantic), écriture atomique
        permissions.py   chemins : absolus, réels, dans un dossier autorisé
        discovery.py     détection comme le launcher (state.json, registre)
        mcp_client.py    connexion à un serveur MCP (processus ou URL)
        errors.py        ToolsError et codes de sortie
        logging.py       journaux sur stderr, secrets masqués
    connectors/
        base.py          Connector, ToolSpec, Status
        shrimpit.py  claminder.py  coralpick.py  octotap/
```

## États d'un connecteur

```mermaid
stateDiagram-v2
    [*] --> disabled: désactivé dans la configuration
    [*] --> not_installed: programme introuvable
    [*] --> not_configured: dossier, URL ou jeton manquant
    [*] --> incompatible: version hors de la plage prise en charge
    [*] --> available
    available --> connection_error: échec d'un appel ou du démarrage
    connection_error --> available: un appel réussit
```

Les outils d'un connecteur ne sont proposés que dans les états `available` et `connection_error` (une panne passagère ne
retire pas les outils). Les outils d'écriture disparaissent aussi quand le connecteur est en lecture seule.

## Déroulé d'un appel

```mermaid
sequenceDiagram
    participant C as Client (CLI ou MCP)
    participant B as Hub
    participant K as Connecteur
    participant A as Application (sous-processus)
    C->>B: call_tool(nom, arguments)
    B->>B: outil exposé ? connecteur activé, lecture seule ?
    B->>B: validation des arguments (Pydantic)
    B->>K: handler(paramètres, contexte)
    K->>K: chemins dans les dossiers autorisés ?
    K->>A: appel MCP (délai maximal)
    A-->>K: résultat structuré
    K-->>B: résultat compact
    B-->>C: résultat ou ToolsError
```

## Cycle de vie des processus

Chaque connexion est ouverte à la première utilisation, réutilisée ensuite, puis fermée à l'arrêt de ReefKit Tools (fin de la
session MCP ou fin de la commande). En cas de délai dépassé ou de connexion perdue, le sous-processus est arrêté et l'appel
suivant rouvre une connexion. La sortie d'erreur des sous-processus va dans
`%LOCALAPPDATA%\ReefKit\Tools\logs\<connecteur>.log` (taille bornée) ; leur sortie standard ne peut jamais atteindre celle
de ReefKit Tools.
