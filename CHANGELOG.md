# Journal des modifications

## 1.3.0 — 2026-12-31

- Connecteur SardiPing (1.0.0 ou plus ; la consommation par programme, la liste des cartes et leur redémarrage
  demandent une version plus récente que la 1.0.0) : état de la connexion, débit utilisé, volume sur toute période, consommation par programme, latence,
  pannes, historique et statistiques, diagnostic, tests de débit et de téléchargement, cartes réseau et **redémarrage
  des cartes** (`sardiping_*`, 17 outils) ; commande `reefkit-tools sardiping`. SardiPing est démarré en arrière-plan par
  une demande s'il est fermé (`sardiping.start_app`), jamais par `sardiping_status`.

- Connecteur JellyTimer (1.0.0 ou plus) : 12 outils groupés `jellytimer_*` pour piloter l'application qui tourne —
  minuteurs, alarmes, chronomètre, Pomodoro, siestes, programmes, bibliothèque de sons, historique, statistiques,
  réglages, export. Les fenêtres réduites s'ouvrent comme à la main. Une application fermée est démarrée en arrière-plan
  si `jellytimer.start_app` le permet (vrai par défaut, jamais en lecture seule) et survit à la déconnexion de
  l'assistant. Suppressions : aperçu puis `confirm=true`. Commande `reefkit-tools jellytimer`.

- Connecteur SeaV (0.2 ou plus ; publié en accès caché, donc seulement listé sur un PC qui l'a) : 12 outils groupés `seav_*`
  pour piloter le créateur de CV de bout en bout — état, profil, bibliothèques multilingues, éléments, import de données
  professionnelles, CV et reformulations par CV, apparence, thèmes, contrôles, PDF et sauvegardes. Rien d'existant n'est
  remplacé sans `confirm=true`, ce qui est ajouté reste « à confirmer ». Seuls `seav_status`, `seav_search` et
  `seav_validate` sont en lecture seule. Commande `seav`.
  `seav_document` diagnostique et améliore un CV seul (`diagnose`, `suggest`, `improve`, `restore`, `verify`, `render`,
  `compare`) : identifiants de problèmes stables, travail sur une copie d'après des impressions réelles, `apply` faux par
  défaut, sauvegarde et appel de restauration rendus, verrous (`lock`), aucun contenu retiré sans `confirm`, PDF vérifié
  (`validated` jamais vrai si le moteur échoue) ; réponses compactes (`detail: ids`, `compact`). Il distingue les CV de
  référence des CV uniques (`type`), marque ceux qu'un assistant crée (`provenance`) et supprime des CV uniques en lot
  (`delete_unique`, aperçu puis `confirm=true`, jamais un CV de référence). Il mesure le remplissage (`fill`), liste ce qu'un
  CV laisse de la bibliothèque (`unused`) et optimise la mise en page sans toucher au contenu (`optimize` : `goal=auto`,
  `target_fill`, `priority=lisibilite|espaces`, `advice`). `seav_appearance` règle la densité et les sauts de page ;
  `seav_themes` pilote la bibliothèque de thèmes (créer, dupliquer, favoris, thème préféré, export et import `.seavtheme`).
  Correspondances entre langues : `seav_search translations`, `seav_items add_translation` (traduction écrite par
  l'assistant, à confirmer, sans jamais traduire seul), `link` / `unlink`.
  Génération autonome : `seav_generate` (`generate` : un CV complet pour une offre en un appel, `plan` : les mêmes choix sans écrire ; jamais d'invention, `status` ready | ready_unmeasured | needs_attention, `missing_skills`), niveaux de confiance et modes de validation (`validation_mode`, `trust`) à l'import et à l'ajout, confirmation par groupe, `undo`, `resolve` (contradictions gardées), `reassess` (relecture contre les documents d'origine), `seav_status preferences` / `seav_profile set_preferences` (réglages « Génération avec une IA »), `seav_search index` (bibliothèque compacte et différentielle) et `review`. Le serveur MCP donne des instructions métier, trois guides (`seav://guide/*`) et trois prompts quand SeaV est exposé.
  Diagnostics fiables sans PDF : `seav_status` donne les `capabilities` (le moteur d'impression est-il disponible ?), un diagnostic non mesuré donne `pages` et `fill` à `null` (jamais 0 % ni « page pleine »), `improve` annonce un `verdict` précis (`render_unavailable`, `timeout`, `insufficient_content`… et `not_fitting` seulement quand le contenu ne tient vraiment pas), `retryable`, `available_actions` et ne retire ni ne remplace rien quand l'impression échoue. Pertinence : `suggest` et `improve` classent d'après l'offre avec un score expliqué ; `include_pending` / `draft_mode` ouvrent les éléments à confirmer sans jamais les confirmer ; `min_font_pt` / `max_font_pt` ; `seav_appearance fix_contrast` ; `verify` donne une `checklist`.

## 1.2.1 — 2026-12-25

- Claminder : `claminder_propose_changes` accepte `preapproved` (faux par défaut, accord explicite déjà donné dans la demande ;
  `idempotency_key` exigée par Claminder) pour créer et appliquer un lot en un appel ; descriptions des outils et consignes du
  serveur corrigées (plus de second accord réclamé quand il est déjà donné) ; CLI `claminder propose --preapproved`.
  Compatible avec les clients existants : le paramètre n'est envoyé que s'il est demandé.

## 1.2.0 — 2026-12-24

- Les dossiers autorisés valent pour toutes les applications (Shrimp'It, CoralPick, Manta Layers) : un seul
  `config add-dir`. Les dossiers ajoutés pour Manta Layers seulement rejoignent la liste commune.
- `config add-dir` / `remove-dir` : l'option `--connector` est acceptée mais sans effet.

## 1.1.0 — 2026-12-24

- Connecteur Manta Layers (`mantalayers_*`, 19 outils) : inspection, plan et application de lots d'opérations dans une
  nouvelle version, aperçus (image MCP), exports, variantes ; lecture seule par défaut ; commande `mantalayers`.
- Les résultats peuvent contenir des images (`WithImages`) ; les autres connecteurs ne changent pas.
- `config add-dir` / `remove-dir` acceptent `--connector mantalayers`.

## 1.0.0 — 2026-12-23

- Connecteur CoralPick (1.1.0 ou plus) : couleur active, favoris, historique, palettes, harmonies, extraction des
  couleurs d'une image, Delta E, contraste WCAG, exports JSON, CSS, QSS, Tailwind, texte et PNG ; commandes
  `reefkit-tools coralpick`. Les dossiers autorisés par `config add-dir` s'appliquent aussi à CoralPick.
- Claminder, pas encore publié, n'est plus listé sur un PC où il n'est pas installé.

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
