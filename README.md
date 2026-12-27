<p align="center">
  <img src="https://raw.githubusercontent.com/armelyara/Indice/main/indice/static/indice_logo.png" alt="Indice" width="180">
</p>

<h1 align="center">Indice</h1>

<p align="center">
  <a href="https://pypi.org/project/indice/"><img src="https://img.shields.io/pypi/v/indice.svg" alt="PyPI"></a>
</p>


Indice analyse des **sources texte et audio** pour mener une investigation : il extrait les entités d'intérêt, les corrèle, bâtit un graphe et une chronologie, flague les signaux et aide à monter un **dossier d'enquête ou de recherche**

Trois domaines (packs de connaissances) : **cybersécurité (CTI)**, **justice / Journalisme**, **santé / biomédical / pharmacovigilance**.

## Fonctions clés
- **TRANSCRIPTION** — transcription d'un entretien au micro, en direct (FR/EN auto, faster-whisper, VAD énergétique), flags et flèches en temps réel, modal d'alerte. Sans micro, l'écran rejoue un scénario de démonstration, signalé comme tel.
- **ANALYSE** — dépôt de fichiers (PDF / DOCX / images OCR / audio) → extraction → corrélation → rapport.
- **DOSSIER** — monte un dossier autour d'un sujet : **recherche web** (opt-in) → résultats **cochables** → téléchargement dans le dossier → **juxtaposition avant/maintenant** datée et sourcée → **export Markdown / PDF**.
- **Rapport** — ce qui ressort, qui est lié à qui, chronologie, flags, passages-clés **sourcés**.
- **GRAPHE D'ENQUÊTE** — vue en graphe autour du sujet : **liens réels seulement** (un scoreur écarte le bruit), modes **Relation · Chronologie · Localisation**, nœud-sujet centré, détail qui se déplie **sous le nœud**.
- **Moira** — algorithme de chronologie qui lit la date de **chaque fait** dans le texte (date absolue, relative au document, événement connu, relative à un autre fait…), distincte de la date du document. Lexique **français + ivoirien** en **pack éditable** (`profiles/temporal/`).
- **DATES DES FAITS** — à la constitution du dossier : **période des faits** (dossier) + **date de production `J`** par source.

## Extraction ouverte
- **Sélecteurs génériques** (sans lexique) : e-mail, téléphone, IP, URL, @pseudo, montants/FCFA, dates, coordonnées GPS, CVE, IBAN.
- **NER spaCy** : PERSON / ORG / LIEU / DATE / MONEY, même pour des entités jamais listées. Repli propre si le modèle est absent.
- **Watchlist utilisateur** : le sujet / les sélecteurs saisis pilotent flags, priorité et alertes.
- **Sujet en toutes lettres** : un nom en deux mots (« Koffi Yao ») reste entier et doit correspondre **en totalité** — accents, casse et espaces multiples indifférents, une adresse qui contient seulement « yao » ne déclenche pas. Les passages sourcés gardent **e-mails, URLs et dates pointées** (`14.04.2025`) intacts.
- Les packs de domaine (`profiles/*.json`) apportent une connaissance métier **optionnelle**, jamais la condition d'entrée.

## Flag par type, puis par sujet
Toute **entité détectée** (personne, organisation, lieu, montant, GPS, IBAN, CVE, arme/violence…) est flaguée automatiquement. Le **sujet déclaré** (watchlist) ajoute une couche de **priorité** et déclenche le **modal d'alerte URGENT**.

## Architecture
| Fichier | Rôle |
|---|---|
| `indice_core.py` | moteur : extraction (sélecteurs + lexique + NER) → corrélation → hypothèses/lock → alertes → timeline |
| `correlation.py` | regroupe les sources décrivant le **même événement** (temps + lieu optionnel + sémantique), par composantes connexes |
| `moira.py` | **résolveur chronologique** déterministe : lit la date de chaque fait (lexique chargé depuis le pack, aucune connaissance en dur) |
| `packs.py` | charge et fusionne les packs de domaine sélectionnés |
| `server.py` | FastAPI : auth, WebSocket d'analyse, sessions, **dossiers**, **recherche web**, **export** |
| `cli.py` | commande `indice` : `serve` (interface) et `analyze` (ligne de commande) |
| `audio_transcriber.py` | transcription micro / fichier (faster-whisper, VAD énergétique, hors boucle asyncio) |
| `doc_ingest.py` | extraction de texte PDF (PyMuPDF) / DOCX / images (OCR RapidOCR) |
| `dossiers.py` | store local des dossiers d'enquête (fichiers, hors-ligne) |
| `web_collect.py` | collecte web **opt-in** (Exa / Tavily) — presse, archives |
| `dossier_analyze.py` | juxtaposition avant/maintenant, **graphe d'enquête**, **corrélation d'événements**, **chronologie des faits** (via Moïra) et **formulaire des dates** |
| `dossier_export.py` | export d'un dossier en Markdown / PDF |
| `db.py` | persistance SQLite (sessions, réglages) |
| `auth.py` | gate par token (démo-grade — à remplacer en production) |
| `static/index.html` | interface : TRANSCRIPTION · ANALYSE · RAPPORT · DOSSIER · ARCHIVES · RÉGLAGES |
| `profiles/*.json` | packs de connaissances par domaine |

## Structure du projet
```
Indice/
├── indice/              # package installable (pip)
│   ├── server.py        # FastAPI — point d'entrée : indice.server:app
│   ├── cli.py           # commande `indice` (serve / analyze)
│   ├── indice_core.py   # moteur ; + packs, dossiers, web_collect, dossier_analyze/export, db, auth…
│   ├── static/          # interface web + logo (servis par le serveur)
│   ├── profiles/        # packs : domaines (cybersécurité / investigation / santé) + lexique temporel (temporal/)
│   └── config.json      # auth, pipeline, réglages par défaut
├── pyproject.toml       # métadonnées + dépendances (installable)
├── LICENSE · NOTICE
└── README.md
```
Données d'exécution créées dans le dossier courant, non versionnées : `uploads/`, `dossiers/`, `indice.db`.

## Lancer
```bash
# Installation
pip install indice
# extras optionnels : audio (micro), OCR, NER
pip install "indice[audio,ocr,ner]"
# modèle NER français (sinon les noms non listés comme « Awa Traoré » ne sont pas trouvés)
python -m spacy download fr_core_news_md

# Interface web
indice serve --open                 # ouvre http://127.0.0.1:8000

# Fenêtre desktop locale (extra « desktop » : pip install "indice[desktop]")
indice app

# Ligne de commande, sans interface
indice analyze mon_dossier/ --subject "nom, mot-clé" --format md --out dossier.md
```
Recherche web (optionnelle, une clé suffit) :
```bash
INDICE_WEB=1 EXA_API_KEY=... indice serve
# ou TAVILY_API_KEY=...
```
Les **modèles** (Whisper, OCR RapidOCR, spaCy) ne sont **pas inclus** dans le dépôt : ils sont téléchargés / servis côté serveur. Le code reste utilisable tel quel.

## Données et usage responsable
- **Local par défaut** : fichiers, dossiers, transcriptions et rapports restent dans le dossier de travail (`indice.db`, `dossiers/`, `uploads/`), **en clair**. Protégez ce dossier (chiffrement du disque, accès limité).
- **Ce qui sort** : rien, sauf si vous activez la recherche web (`INDICE_WEB=1`) : la requête part alors chez Exa ou Tavily, et les pages choisies sont téléchargées. Au premier usage, les modèles Whisper sont téléchargés depuis Hugging Face.
- **Tout effacer** : supprimez sources, dossiers et sessions depuis l'interface, ou supprimez `indice.db`, `dossiers/` et `uploads/`. Un fichier envoyé pour une transcription est effacé dès la fin de celle-ci.
- **Consentement** : avant d'enregistrer ou de transcrire la voix d'une personne, informez-la et obtenez son accord. Indice sert à des entretiens consentis et à des usages légitimes ; il ne rend aucun verdict.

## Auteur & licence
Développé par **The Day Info**. Open source sous licence **Apache-2.0** (voir [`LICENSE`](https://github.com/armelyara/Indice/blob/main/LICENSE) et [`NOTICE`](https://github.com/armelyara/Indice/blob/main/NOTICE)) — libre de télécharger, utiliser, modifier et redistribuer, avec clause de brevet.
