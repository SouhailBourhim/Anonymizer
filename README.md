# Projet 8 – Anonymisation automatique d'images et de vidéos

Service qui détecte les éléments identifiants (visages, plaques, texte sensible), les masque selon
une politique configurable, supprime les métadonnées et produit un rapport d'audit.

**État : MVP image (sprints 1–2).** Vidéo, API, revue manuelle, MLOps : voir le plan.

## Installation

```bash
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -e ".[dev]"
python -m anonymizer.models        # télécharge YuNet dans models/ (hors Git)
```

## Utilisation

```bash
anonymize photo.jpg -o out/                      # une image
anonymize dossier/ -o out/ --policy configs/policy.yaml   # un lot
```

Pour chaque image : `out/<nom>.anon.<ext>` (sans EXIF/XMP) et `out/<nom>.report.json`.

Code de sortie : `0` OK · `1` fichier rejeté · `2` modèle indisponible ou empreinte inattendue · `3` une région reste détectée
après remasquage (ne pas diffuser).

## Ce que fait le MVP

| Exigence | État |
| --- | --- |
| EF1 import image / dossier | fait (JPEG, PNG ; type réel, taille et dimensions contrôlés) |
| EF2 visages | YuNet (OpenCV Zoo) ; RetinaFace prévu au sprint 5 |
| EF2 plaques | sprint 5 (YOLO fine-tuné, format marocain) |
| EF2 texte sensible | règles faites (email, téléphone MA, CIN, IBAN validé mod 97) ; OCR branché au sprint 3 |
| EF3 politique par type | fait : `box` (défaut), `pixelate`, `blur` (fort + bruit) |
| EF5 métadonnées | fait : réencodage sans métadonnées + vérification |
| EF6 faible confiance | zone grise masquée **et** signalée `review` dans le rapport |
| EF7 rapport | JSON fait (empreintes SHA-256, modèles, seuils) ; PDF au sprint 4 |
| Vérification croisée | fait : YuNet + Haar relancés sur la sortie, résidu remasqué |

## Tests

```bash
pytest -q
```

Aucune image identifiable dans le dépôt : les tests utilisent des images synthétiques et des
détecteurs factices. Les jeux de données réels passent par DVC avec un remote privé.
