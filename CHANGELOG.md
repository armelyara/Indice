# Changelog

## 0.3.4
### Extraction
- **Téléphones ivoiriens** reconnus avec espaces, points ou tirets (« +225 07 00 00 00 00 », « 07.00.00.00.00 »), indicatif +225 / 00225 facultatif.
- **Dates qui gardent le jour** : « 12 mars 2025 », « 1er août 2024 », « 12/03/2025 ».

### Dossiers
- Source sans date : la date est **lue dans le passage** et signalée « (date lue dans le passage) » dans les exports Markdown et PDF.

### Export PDF
- **Export PDF réparé** : il s'arrêtait sur « Not enough horizontal space » avec fpdf2 2.7 à 2.9. Dépendance bornée à `fpdf2>=2.7,<3`.

### Paquet
- Liens **Homepage** et **Repository** sur la page PyPI ; liens LICENSE / NOTICE du README en absolu.

### Interne
- Suite de tests portée à 64 cas (téléphones, dates, export PDF de bout en bout).

## 0.3.2
### Chronologie des faits (Moïra)
- Nouveau **résolveur chronologique** déterministe et hors-ligne (`moira.py`) : lit la date de
  chaque fait dans le texte — date absolue, relatif au document (hier, il y a deux semaines…),
  jours/week-end, périodes/congés, événements connus (coup d'État 99, Hôtel Ivoire…), relatif à
  un autre fait (« deux semaines après le conseil »), expressions figurées écartées.
- Lexique **français + ivoirien** en **pack éditable** `profiles/temporal/fr-ci.json` (donnée,
  pas code ; aucune connaissance en dur dans le moteur — échec franc si le pack manque).
- Chronologie des faits d'un dossier : `dossier_analyze.facts_chronology`,
  `POST /api/dossier/{id}/chronology`.

### Graphe d'enquête
- Le mode « Date » devient **« Chronologie »** : aligne les **faits** (via Moïra) ; clic sur un
  fait → le **passage source** s'affiche **sous le nœud**.
- Détail affiché **sous le nœud** (fini le tiroir latéral) ; reflow en mode Chronologie.
- **Liens réels seulement** : les cooccurrences passent par le scoreur, le bruit est écarté.
- Nœud-sujet **centré** sur la colonne. Mode « Entité » (doublon de « Relation ») retiré.

### Dossiers
- **Formulaire des dates des faits** à la constitution : période des faits (dossier) + date de
  production `J` par source, « inconnue » toujours possible ; date de réception automatique.

### Interface
- Retrait de la texture de fond (fines lignes horizontales).

### Interne
- Chargement du pack côté app (`packs.load_temporal_pack`), endpoints `date-form` / `dates`.
- Suite de tests portée à 48 cas (résolveur, chronologie, graphe, pack).
