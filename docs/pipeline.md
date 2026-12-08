# Pipeline d'Indice — chaque partie, en clair, avec les fichiers et algos en jeu

Indice fait toujours la même chaîne de gestes :
**lire → repérer les éléments importants → les relier → les ranger dans le temps → prévenir.**
Tout reste sur la machine ; chaque chose affichée pointe vers sa source.

« Repérer les éléments » = sortir seul les noms, organisations, lieux, dates, montants,
numéros. Exemple : « Le 15 mars, la mairie a viré 450 millions à Lumina BTP » → *15 mars*,
*mairie*, *450 millions*, *Lumina BTP*.

## Le cœur commun (toutes les parties s'appuient dessus)

| Étape (en clair) | Fichier | Algo / fonction |
|---|---|---|
| Repérer les éléments dans un texte | `indice/indice_core.py` | `CorrelationEngine._extract` : lexique + regex (`GENERIC_SELECTORS`) ; NER optionnelle |
| NER (noms/lieux non listés), injectable | `indice/indice_core.py` | `SpacyNER.extract` (ou une NER injectée via `extractor=`) |
| Relier les éléments (graphe) | `indice/indice_core.py` | règles `links` + co-occurrence → arêtes |
| Garder/classer les liens solides | `indice/indice_core.py` | `score_relationships` (co-occurrence, association normalisée, diversité, origine, prior de paire) — score interne |
| Ranger les faits dans le temps | `indice/indice_core.py` | `Timeline` (piste d'audit horodatée) |
| Peser les hypothèses | `indice/indice_core.py` | `_score` (critères pondérés + seuil de verrouillage) |

## INTERCEPT — l'écoute en direct

Tu écoutes un audio/micro ; le texte s'écrit en direct, les éléments s'allument, et un
**drapeau** se lève si ton sujet surveillé est prononcé.
Exemple : à « Lumina BTP », le nom s'allume et une alerte s'affiche.

| En clair | Fichiers | Algo / fonction |
|---|---|---|
| Transcrire la voix en direct | `indice/audio_transcriber.py` | faster-whisper + VAD énergétique |
| Pousser le texte ligne par ligne | `indice/server.py` (WebSocket), `indice/static/index.html` | flux d'analyse |
| Repérer / relier / dater au vol | `indice/indice_core.py` | `analyze_utterance` |
| Lever l'alerte sur le sujet | `indice/indice_core.py` | `alert_rules` (label `WATCH`) |

## ANALYSE — déposer des fichiers

Tu déposes PDF / Word / image / audio ; Indice lit (texte dans l'image, voix de l'audio)
et en sort les éléments.
Exemple : le rapport d'audit PDF → *450 000 000 FCFA*, *2026*, *Lumina BTP*.

| En clair | Fichiers | Algo / fonction |
|---|---|---|
| Recevoir le fichier | `indice/server.py` | `/api/upload`, `/api/analyze` |
| Lire PDF / Word / image (OCR) | `indice/doc_ingest.py` | PyMuPDF (PDF), python-docx, RapidOCR (images) |
| Transcrire un audio déposé | `indice/audio_transcriber.py` | faster-whisper |
| Repérer les éléments | `indice/indice_core.py` | `analyze_utterance` |

## DOSSIER — monter l'enquête

Tu crées un dossier, tu y mets tes pièces ; Indice bâtit la carte des liens, tu peux
chercher d'autres sources sur le web (optionnel), ranger par date, comparer avant/maintenant.
Exemple « affaire S. Yao » : par date → 14 mois entre l'arrestation et le jugement.

| En clair | Fichiers | Algo / fonction |
|---|---|---|
| Créer / stocker le dossier (hors-ligne) | `indice/dossiers.py` | store fichier local |
| Endpoints du dossier | `indice/server.py` | `/api/dossier/*` (auth requise) |
| Chercher d'autres sources (opt-in) | `indice/web_collect.py` | Exa / Tavily, `INDICE_WEB=1` + clé |
| Carte des liens + chronologie | `indice/dossier_analyze.py` | `analyze`, `build_graph` |
| Comparer avant / maintenant | `indice/dossier_analyze.py` | juxtaposition datée des passages |
| Regrouper les documents d'un même fait | `indice/correlation.py` via `dossier_analyze.correlate_events` | temps + espace (optionnel) + sémantique → composantes connexes |

## REPORT — la synthèse

Indice rédige le résumé : ce qui ressort, qui est lié à qui, la chronologie, les drapeaux,
les passages-clés — chacun avec sa source. Il ne tranche pas ; l'analyste juge.

| En clair | Fichiers | Algo / fonction |
|---|---|---|
| Construire la synthèse | `indice/indice_core.py` | `_score`, `relationships`, `Timeline` |
| Exporter en Markdown / PDF | `indice/dossier_export.py` | fpdf2 + mise en forme |
| Endpoint d'export | `indice/server.py` | `/api/dossier/{id}/export` |

## ARCHIVE et CONFIG

| En clair | Fichiers | Algo / fonction |
|---|---|---|
| Retrouver écoutes / dossiers | `indice/db.py`, `indice/server.py` | sessions (SQLite) |
| Réglages (langue, écoute…) | `indice/db.py`, `indice/server.py`, `static/index.html` | settings |

## Sécurité, transversale

| En clair | Fichiers | Point |
|---|---|---|
| Rien ne sort (sauf web opt-in) | `indice/web_collect.py` | seule sortie réseau, éteinte par défaut |
| Refus de démarrer ouvert sans mot de passe fort | `indice/cli.py` | garde `--host` non-local |
| Phrase secrète hachée, jetons expirants | `indice/auth.py` | PBKDF2 |
| Effacer une source / un dossier / une session | `indice/server.py`, `indice/dossiers.py`, `indice/db.py` | routes de suppression |
