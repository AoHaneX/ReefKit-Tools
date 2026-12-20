# Journal des modifications

## 0.1.0 — non publiée

Première version.

- CLI (`doctor`, `connectors`, `config`, `shrimpit`, `claminder`, `octotap`, `call`) et serveur MCP stdio (`mcp`).
- Connecteur Shrimp'It : compression, conversion, redimensionnement, agrandissement via `shrimpit-mcp`.
- Connecteur Claminder : lecture (tâches, planning, anniversaires, checklists, corbeille, propositions) et écriture par
  propositions, en stdio local ou en HTTP avec jeton.
- Connecteur OctoTap : conception, validation, duplication et export de macros sous forme de fichiers JSON.
- Configuration par utilisateur, permissions par connecteur (activation, lecture seule, dossiers), diagnostic.
- La recherche sur `PATH` ignore le dossier courant ; `octotap … validate` sort avec le code 1 si la macro est invalide ;
  la duplication refuse un fichier de plusieurs macros ; les traces d'exception des journaux sont filtrées.
- Exécutable Windows unique (PyInstaller), ZIP portable, sommes SHA-256.
