# CLAUDE.md

## À quoi sert ce fichier
`CLAUDE.md` est le fichier d'orientation que Claude Code (et tout développeur) lit en
premier en ouvrant le dépôt. Il n'exécute rien : il **explique le projet, l'architecture,
les règles à ne pas enfreindre, les conventions et comment lancer/tester**, pour qu'une
session reparte vite et sans casser les invariants. On le garde court et à jour. Les
détails longs vont dans `docs/` (voir `docs/pipeline.md`).

## Le projet
**Indice** analyse des sources **texte et audio** pour mener une investigation : il extrait
les entités d'intérêt, les corrèle, bâtit un graphe et une chronologie, lève des signaux,
et aide à monter un **dossier d'enquête ou de recherche**. Trois domaines (packs de
connaissances) : cybersécurité (CTI), justice / journalisme, santé / pharmacovigilance.

Un seul moteur. Le domaine est une **donnée** (un pack `profiles/*.json`), jamais du code.
Deux produits partagent le noyau : **Indice** (enquête) et **Le Sceau** (médical).

## Architecture (couches)
| Couche | Rôle | Interdits |
|---|---|---|
| Noyau (`indice_core.py`, `correlation.py`) | extraction, corrélation, scoring, chronologie, regroupement d'événements | aucune I/O, réseau, UI, auth, secrets, persistance |
| App (`server.py`, `dossiers.py`, `db.py`, `doc_ingest.py`, `audio_transcriber.py`, `web_collect.py`, `dossier_*.py`) | ingestion, auth, persistance, endpoints, export | dupliquer le moteur |
| Interface (`static/index.html`) | affichage, actions | logique métier |

## Protocole de sécurité (contraignant)
1. **Hors-ligne par défaut.** Tout le traitement est local. La **seule** sortie réseau est
   `web_collect.py`, **éteinte par défaut** (exige `INDICE_WEB=1` + une clé Exa/Tavily
   fournie par l'opérateur). Pour une instance scellée : `HF_HUB_OFFLINE=1`.
2. **Noyau pur.** Aucune I/O dans le noyau. Tout effet (fichiers, réseau) est côté app.
3. **Provenance obligatoire.** Aucune sortie sans sa source. La chronologie est une piste
   d'audit horodatée.
4. **Déterminisme.** Même entrée + même pack → même sortie. Verrouillé par les tests.
5. **Pas de LLM génératif.** L'extraction est lexique + regex ; une NER (spaCy, et plus
   tard GLiNER/biomédical) est **injectable** mais optionnelle. Pas de narration IA.
6. **Texte ingéré = non fiable.** Jamais d'`eval`, jamais de commande construite depuis le
   texte. Taille d'entrée bornée.
7. **Auth hors réseau ouvert.** Sur une adresse non-locale, le serveur **refuse de démarrer**
   sans un `INDICE_PASSPHRASE` fort (pas le défaut). Aucun secret dans le noyau ni un pack.
8. **Droit à l'effacement.** Suppression d'une source, d'un dossier ou d'une session via
   l'API et l'UI (efface les fichiers).

## Conventions
- **Les commentaires de code sont en anglais.** (Le texte affiché à l'utilisateur reste en français.)
- Le domaine est de la donnée (`profiles/*.json`), pas du code.
- Les réglages passent par le pack (ex. `relationship_weights`) ou l'environnement, pas en dur.
- Un score interne (ex. force d'un lien) ne s'affiche jamais comme nombre : il filtre et trie.

## Lancer / tester
```bash
pip install -e .                 # + extras: ".[audio,ocr,ner]"
indice serve                     # interface locale (127.0.0.1:8000)
INDICE_PASSPHRASE=... indice serve --host 0.0.0.0   # requis pour exposer sur le reseau
python3 -m unittest discover -s tests               # suite de tests (sans dependance tierce)
```
Variables : `INDICE_WEB` (collecte web opt-in), `INDICE_NER` (0 pour desactiver la NER),
`INDICE_DATA` (dossier de donnees), `INDICE_PASSPHRASE`, `HF_HUB_OFFLINE`.

## Ajouts récents
- **Scoreur de lien** (`indice_core.score_relationships`) : note chaque arête du graphe
  (co-occurrence, association normalisee, diversite des sources, origine, prior de paire),
  filtre les liens faibles et met le sujet suivi en tete. Score interne, jamais affiche.
- **NER injectable** (`indice_core.SpacyNER`, param `extractor=`) : mode degrade franc +
  statut (`ner_status`) et `warnings[]` quand aucun modele n'est installe.
- **Corrélation d'événements** (`correlation.py`) : regroupe les sources qui decrivent le
  meme evenement (temps + espace optionnel + semantique) par composantes connexes.
  Branche au dossier via `dossier_analyze.correlate_events` et `GET /api/dossier/{id}/events`.
- **Moïra — résolveur de dates de faits** (`moira.py`) : lit la date de chaque fait dans le texte
  (chronologie des faits != date du document). Déterministe, hors-ligne ; lexique FR/CI +
  table d'événements connus, en donnée (injectables). `J` = date de production de la source.
  Branché via `dossier_analyze.facts_chronology` et `POST /api/dossier/{id}/chronology`. Le
  mode « Chronologie » du graphe aligne les faits ; clic sur un fait -> panneau sous le nœud
  avec le passage source. Les vrais liens seulement dans le graphe (scoreur branché à `build_graph`).
  Inclut **A5** (relatif à un autre fait : « N avant/après <ancre> », « la veille/le lendemain
  de <ancre> » ; ancre = date absolue ou événement connu ; ancre vague non datable = non résolue).
  **Lexique = donnée, pas code** : pack `profiles/temporal/fr-ci.json` chargé par l'app
  (`packs.load_temporal_pack`) et passé à `resolve(lexicon=…, events=…)`. Moïra reste pur
  (I/O côté app) ; ses dicts intégrés ne servent plus que de **fallback** si le pack manque.
  (Séparation code/ressource = l'architecture des taggers à règles type HeidelTime.)
- **Formulaire des dates** à la constitution du dossier : période des faits (dossier) + date de
  production `J` par source, « inconnue » toujours possible (ne bloque jamais). Réception = auto
  (`created_at`). `dossier_analyze.date_form`, `dossiers.set_dates`, `GET/POST …/date(-form|s)`.


## Feuille de route (versions suivantes)
- **Capture live / analyse préliminaire séance tenante.** Ouvrir un dossier, poser le sujet,
  enregistrer un discours (conseil des ministres, conférence de presse) depuis un **flux audio
  propre** (micro de pupitre / sortie console, pas un téléphone dans la foule) ; ASR offline
  (Whisper) en continu -> flaggage déterministe (lexique + entités) filtré par le sujet ->
  à l'arrêt : passages flagués + mots-clés pour monter le dossier vite. **D'abord le
  quasi-instant** (dès l'arrêt, audio complet, plus précis), le vrai **live** ensuite.
  Réserves : la qualité dépend du flux (propre vs bruité) ; les questions-réponses (voix
  superposées) restent dures.
