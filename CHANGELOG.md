# Journal des modifications

## 0.1.0 — 2026-12-21

Première version.

- CLI (`doctor`, `connectors`, `config`, `shrimpit`, `claminder`, `octotap`, `call`) et serveur MCP stdio (`mcp`).
- Connecteur Shrimp'It : compression, conversion, redimensionnement, agrandissement via `shrimpit-mcp`.
- Connecteur Claminder : lecture (tâches, planning, anniversaires, checklists, corbeille, propositions) et écriture par
  propositions, en stdio local ou en HTTP avec jeton.
- Connecteur OctoTap : conception, validation, duplication et export de macros sous forme de fichiers JSON.
- Configuration par utilisateur, permissions par connecteur (activation, lecture seule, dossiers), diagnostic.
- La recherche sur `PATH` ignore le dossier courant ; `octotap … validate` sort avec le code 1 si la macro est invalide ;
  la duplication refuse un fichier de plusieurs macros ; les traces d'exception des journaux sont filtrées.
- Connecteur OctoTap : lecture facultative et en lecture seule du profil (`octotap.profile_read`).
- Connecteur Shrimp'It : trouve `mcp\shrimpit-mcp.exe` dans une installation du launcher (Shrimp'It 1.4.0 et plus).
- Python 3.12 minimum ; CI Windows (3.12 et 3.13).
- Exécutable Windows unique (PyInstaller), ZIP portable, sommes SHA-256.
