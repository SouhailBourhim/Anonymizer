# Projet 8 – Anonymisation automatique d'images et de vidéos

Service qui détecte les éléments identifiants (visages, plaques, texte sensible), les masque selon
une politique configurable, supprime les métadonnées et produit un rapport d'audit.

**État : sprints 1–4** — CLI, API avec rôles, lots ZIP, OCR, vidéo avec suivi, revue manuelle,
rapport PDF. Plaques, MLOps : voir le plan.

## Installation

```bash
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -e ".[dev,ocr]"
python -m anonymizer.models        # télécharge YuNet dans models/ (hors Git), vérifie son SHA-256
```

Sous Windows, placer le projet dans un chemin court (par ex. `C:\dev\projet8`) : au-delà de
260 caractères, certaines DLL (Pillow) ne se chargent plus.

## CLI

```bash
anonymize photo.jpg -o out/                      # une image
anonymize dossier/ -o out/ --policy configs/policy.yaml   # un lot
anonymize dossier/ -o out/ --no-ocr              # visages seulement
anonymize clip.mp4 -o out/ --pdf                 # une vidéo, rapport PDF en plus du JSON
```

Pour chaque fichier : `out/<nom>.anon.<ext>` (sans EXIF/XMP ; vidéo sans piste son) et
`out/<nom>.report.json` (`--pdf` : aussi `out/<nom>.report.pdf`).

Code de sortie : `0` OK · `1` fichier rejeté · `2` modèle indisponible ou empreinte inattendue ·
`3` une région reste détectée après remasquage (ne pas diffuser).

## Service (API + worker)

```bash
cp .env.example .env            # remplir ANON_JWT_SECRET et POSTGRES_PASSWORD
docker compose up --build
docker compose exec api python -m anonymizer.service.admin admin@exemple.ma admin
```

Sans Docker, pour une démo locale (SQLite, traitement dans le processus de l'API) :

```bash
export ANON_JWT_SECRET=$(python -c "import secrets;print(secrets.token_urlsafe(48))") ANON_EAGER=1
python -m anonymizer.service.admin admin@exemple.ma admin
uvicorn anonymizer.service.app:app --port 8000      # documentation : http://localhost:8000/docs
```

| Route | Rôles | Effet |
| --- | --- | --- |
| `POST /auth/token` | tous | connexion, JWT de 30 min |
| `POST /users` | admin | créer un compte (`admin`, `dpo`, `operator`, `data_scientist`) |
| `POST /jobs` | operator, admin | envoyer une image (JPEG, PNG), une vidéo MP4 ou un ZIP |
| `GET /jobs/{id}` | propriétaire, dpo, admin | statut : `queued`, `running`, `review`, `done`, `blocked`, `rejected`, `failed` |
| `GET /jobs/{id}/report` | idem | rapport d'audit JSON (`/report.pdf` : PDF) |
| `GET /jobs/{id}/result` | idem | fichier anonymisé, ou ZIP (fichiers + rapports) |
| `GET /review/jobs` | dpo, admin | jobs à relire (sauf les siens) |
| `POST /review/jobs/{id}` | dpo, admin | `approve` (avec zones à masquer en plus) ou `reject` |
| `GET /review` | navigateur | page de revue manuelle |

Le résultat n'est servi que pour un job `done` :
- `review` : une détection est en zone grise (masquée quand même) ; un DPO ou un admin doit valider
  sur la page `/review`, en ajoutant au besoin des zones oubliées. Personne ne relit son propre job.
- `blocked` : une région reste détectée après remasquage.
- `rejected` : refusé à la revue.

Les originaux sont supprimés après traitement : la revue peut ajouter des masques, jamais en
retirer. Le journal d'audit ne contient que des identifiants.

## Couverture des exigences

| Exigence | État |
| --- | --- |
| EF1 import image / dossier / ZIP | fait : type réel, taille, dimensions ; ZIP protégé (traversée, bombe, nombre) |
| EF2 visages | YuNet (OpenCV Zoo) ; RetinaFace prévu au sprint 5 |
| EF4 vidéo | MP4 ; suivi IoU, interpolation des trous, marge de 0,5 s avant/après chaque piste, vérification de chaque image ; son supprimé |
| EF2 plaques | sprint 5 (YOLO fine-tuné, format marocain) |
| EF2 texte sensible | RapidOCR + règles (email, téléphone MA, CIN, IBAN mod 97) ; noms (NER) à venir |
| EF3 politique par type | `box` (défaut), `pixelate`, `blur` (fort + bruit) |
| EF5 métadonnées | réencodage sans métadonnées + vérification |
| EF6 faible confiance | zone grise masquée **et** job mis en revue ; page `/review` (DPO, admin) |
| EF7 rapport | JSON et PDF : empreintes SHA-256, modèles, seuils, détections, décision de revue |
| EF9 auth, rôles, audit | JWT, Argon2, 4 rôles, accès limité au propriétaire, journal d'audit |
| Vérification croisée | YuNet, Haar et OCR relancés sur la sortie, résidu remasqué |

## Limites connues

- Vidéo : environ 0,5 s par image sur CPU avec l'OCR (détection et vérification de chaque image).
  Une vidéo de 10 minutes prend donc plus d'une heure ; prévoir un GPU ou `--no-ocr`.
- La revue ne peut pas ajouter de zone sur une vidéo : le relecteur la rejette.

## Tests

```bash
pytest -q
```

Aucune image identifiable dans le dépôt : les tests utilisent des images synthétiques et des
détecteurs factices. Les jeux de données réels passent par DVC avec un remote privé.
