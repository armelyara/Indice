# Changelog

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
