# Projet 8 — Anonymisation automatique d'images et de vidéos

Rapport final. Code : [github.com/SouhailBourhim/Anonymizer](https://github.com/SouhailBourhim/Anonymizer).

## 1. Objectif

Rendre des images et des vidéos diffusables sans exposer les personnes : détecter les visages,
les plaques d'immatriculation (format marocain compris) et le texte sensible, les masquer selon une
politique configurable, supprimer les métadonnées, et produire une trace d'audit. Exigence
principale : un rappel supérieur à 98 %, car une détection manquée est une fuite, alors qu'un
masque en trop ne coûte que de l'utilité.

## 2. Architecture

```
            ┌────────── CLI (anonymize, anonymize-eval, anonymize-attack)
            │
images ─▶ pipeline ─▶ détecteurs ─▶ politique ─▶ masquage ─▶ vérification croisée ─▶ sortie + rapport
vidéos      │          (visages,     (seuils,      (box,        (autres détecteurs        (sans EXIF,
ZIP         │           plaques,      zone grise)   pixelate,    relancés sur la          JSON, PDF)
            │           texte)                      blur)        sortie, remasquage)
            └────────── service : FastAPI ─▶ Redis ─▶ worker Celery ─▶ PostgreSQL + stockage
                                   │                                    │
                         page de revue (EF6)                  Prometheus ─▶ Grafana
```

- **Pipeline** ([anonymizer/pipeline.py](../anonymizer/pipeline.py)) : commun à la CLI et au service.
- **Service** : API FastAPI (JWT, 4 rôles, audit), worker Celery, PostgreSQL, Redis ; Docker Compose
  durci (non root, lecture seule, `cap_drop: ALL`).
- **Vidéo** : suivi des boîtes par IoU, interpolation des trous, marge de 0,5 s avant et après
  chaque piste, vérification de chaque image, piste son supprimée.

## 3. Choix de conception

| Choix | Raison |
| --- | --- |
| **Rappel d'abord** : entre le seuil bas et le seuil haut, la zone est masquée **et** le job part en revue | Le doute ne laisse jamais rien en clair. |
| **Vérification croisée** : YuNet, Haar, YOLO plaques et OCR relancés sur la sortie | Un détecteur indépendant rattrape ce que le premier a manqué ; un résidu après remasquage bloque le job. |
| **Boîte noire par défaut** | Seule méthode irréversible par construction (voir §6). |
| **Originaux non conservés** ; EF8 en option | Minimisation. Avec EF8 : chiffrés (AES-256-GCM, liés au job) le temps de la revue seulement. |
| **Modèles figés par SHA-256** | Un poids remplacé (chaîne d'approvisionnement) est refusé au chargement. |
| **Règles en plus du NER** pour le texte | L'OCR rend les noms en capitales ; le NER ne les voit pas, la règle « Nom : » si. |

## 4. Détection

| Catégorie | Détecteur | Second avis |
| --- | --- | --- |
| Visages | YuNet (OpenCV Zoo) | Haar |
| Plaques | YOLOv11n plaques (ONNX ; tuiles au-delà de 1 280 px) | OCR + format marocain (standard, WW, diplomatique) |
| Texte | RapidOCR (PP-OCRv3) + règles : email (tolérant aux erreurs d'OCR), téléphone (MA et étranger), CIN, MRZ, IBAN (mod 97), adresse, champ d'identité | NER spaCy (noms de personnes) |

Détails, licences et limites : [fiches modèles](model-cards.md).

## 5. Mesure du rappel

`anonymize-eval` : une zone annotée compte comme protégée si au moins 90 % de sa surface est
masquée. Jeu synthétique reproductible de 30 images (graine 0) : plaques, emails, téléphones, CIN,
IBAN, noms en capitales, adresses, et lignes neutres pour mesurer le sur-masquage.

| Catégorie | Zones | Protégées | Rappel |
| --- | --- | --- | --- |
| Plaques | 31 | 31 | 100 % |
| Texte | 55 | 55 | 100 % |
| **Total** | **86** | **86** | **100 %** |

- **Sur-masquage** : 68 % de la surface masquée est hors des zones annotées. Ce sont les marges
  (15 % pour le texte, 25 % pour les plaques), pas des fausses détections : toutes les détections recouvrent une zone
  annotée. Sans marge, le rappel tombe à 71 % (les boîtes OCR sont plus serrées que les zones) :
  la marge est le prix du rappel.
- **Porte qualité en CI** : le job `quality` refait cette mesure à chaque push, avec les vrais
  modèles, et échoue sous 98 %.
- **Suivi** : DVC (`dvc repro`) rejoue génération et mesure ; MLflow garde politique, empreintes
  des modèles et du jeu, et métriques de chaque mesure.
- **Limite** : ce 100 % porte sur des images faciles, générées par le projet. Il valide la chaîne,
  pas la performance.

### Jeux synthétiques externes

Quatre jeux publics annotés, faits par d'autres, donnent une mesure plus sévère, sur des images non
utilisées pour les réglages, sauf la MRZ ([méthode, sources et licences](jeux-externes.md)) :

| Jeu | Zones | Avant réglage | Après |
| --- | --- | --- | --- |
| Visages (3 tailles) | 476 | 86,3 % | **99,8 %** |
| Plaques marocaines inclinées et bruitées | 200 | 68,5 % | **86,5 %** |
| Plaques étrangères, vraies photos | 304 | non mesuré | **98,4 %** |
| Téléphones (factures) | 74 | 10,8 % | **100 %** |
| MRZ de pièces d'identité | 232 | 2,2 % | **98,7 %** |
| Noms / adresses en anglais (factures) | 74 / 274 | 52,7 % / 49,6 % | 55,4 % / 52,6 % |

L'objectif de 98 % est atteint sur les visages, les téléphones et la MRZ. Il ne l'est **pas** sur les plaques
difficiles ni sur les documents en anglais. Prix à payer : la marge des visages passe à 40 %, et le
sur-masquage y monte de 36 % à 65 % environ. Seules les plaques ont été
mesurées sur de vraies photos, non marocaines.

**Réentraînement.** Le modèle de plaques, réentraîné sur 9 600 plaques générées, atteint 100 % sur ce
type d'images mais tombe de 98,4 % à 61,2 % sur les photos : il a oublié les plaques ordinaires.
Utilisé **en plus** du modèle par défaut, il ne fait rien perdre (100 % et 98,4 %), sans gain sur
photos. Il reste donc optionnel et local ([détail](jeux-externes.md#réentraînement-du-modèle-de-plaques)).

## 6. Robustesse

`anonymize-attack` masque chaque visage d'un jeu d'images avec chaque méthode, applique des
attaques (renforcement de netteté contre le flou, lissage bicubique contre la pixellisation), puis
mesure :
- la **redétection** : YuNet retrouve-t-il un visage au même endroit ?
- la **réidentification** : SFace rapproche-t-il le visage masqué de l'original (cosinus ≥ 0,363) ?
  L'attaquant reçoit les repères faciaux de l'original : c'est le cas le plus favorable pour lui.

Deux témoins vérifient que le test sait voir une fuite : visage laissé en clair, et flou léger
(noyau 9×9).

| Méthode | Redétection (pire cas) | Réidentification (pire cas) | Cosinus moyen (pire cas) |
| --- | --- | --- | --- |
| box | 0 % | 0 % | −0,08 |
| pixelate | 0 % | **7,4 %** | 0,20 |
| blur (fort + bruit) | 0 % | **1,2 %** | 0,08 |
| *témoin : en clair* | 100 % | 100 % | 1,00 |
| *témoin : flou léger* | 100 % | 100 % | 0,93 |

Lecture :
- seule la boîte noire ne donne aucun rapprochement, d'où son choix par défaut ; un flou léger,
  souvent utilisé, ne protège rien ;
- pixellisation et flou fort dépassent le seuil pour quelques visages. À lire avec prudence : deux
  visages **différents** de ce jeu le dépassent déjà dans 5,8 % des cas, donc une partie de ces
  rapprochements est due au hasard. On ne peut pas pour autant les déclarer sûrs.

Mesuré sur 162 visages de synthèse (Face Synthetics), marge de 40 %. Une première mesure sur
2 photos donnait 0 % pour les trois méthodes : l'échantillon était trop petit pour voir ces cas.
Aucun visage réel en nombre n'a été testé. La commande s'applique telle quelle à
un vrai jeu (`anonymize-attack data/faces/`) et échoue si la boîte noire laisse une
réidentification.

## 7. Performances

| Entrée | Temps (CPU, OCR + NER + vérification) |
| --- | --- |
| Image 800×600 | 1,6 s en moyenne (max 2,6 s) |
| Vidéo | ≈ 0,5 s par image : une vidéo de 10 min prend plus d'une heure |

L'OCR domine. Pistes : GPU, `--no-ocr` pour les vidéos sans texte, vérifier une image sur N
entre deux détections stables.

## 8. Sécurité et conformité

- **DevSecOps** (CI) : ruff, Bandit, pytest, pip-audit, gitleaks ; image construite puis SBOM
  (Syft), Trivy (failles corrigibles CRITICAL/HIGH bloquantes), pile démarrée et scannée par OWASP
  ZAP ; sur `master`, image publiée sur GHCR, signée par Cosign sans clé, SBOM attesté. Actions
  tierces épinglées par SHA de commit.
- **Service** : Argon2, jetons de 30 min, frein à la force brute (429), séparation des tâches pour
  la revue, en-têtes de sécurité et CSP stricte, purge à 7 jours.
- **Supervision** : `/metrics` (protégé par jeton) calculé depuis la base ; Prometheus + Grafana
  ; alertes sur job bloqué, revue en retard, force brute, et dérive des scores (hausse de la part
  des détections incertaines).
- Modèle de menaces STRIDE : [threat-model.md](threat-model.md). Note de conformité (loi 09-08,
  RGPD) : [conformite.md](conformite.md).

## 9. Exigences

| Exigence | État |
| --- | --- |
| EF1 import image, dossier, ZIP, vidéo | Fait, avec contrôles (type réel, taille, ZIP protégé) |
| EF2 visages, plaques, texte sensible | Fait ; noms par NER + règles ; **arabe non lu** |
| EF3 politique par type (box, pixelate, blur) | Fait |
| EF4 vidéo avec suivi | Fait (MP4) |
| EF5 métadonnées | Fait, vérifié |
| EF6 revue des cas incertains | Fait : page `/review`, ajout de zones |
| EF7 rapport JSON et PDF | Fait |
| EF8 originaux chiffrés | Fait (optionnel, durée de la revue) |
| EF9 authentification, rôles, audit | Fait |
| Rappel > 98 % | Atteint sur le jeu interne (100 %), les visages (99,8 %) et la MRZ (98,7 %) de synthèse ; **non atteint** sur plaques difficiles (86,5 % par défaut) et textes en anglais ; sur photos réelles, seulement mesuré pour des plaques étrangères (98,4 %) |
| MLOps (MLflow, DVC, porte qualité) | Fait ; supervision Prometheus/Grafana |
| DevSecOps (Bandit, gitleaks, pip-audit, Syft, Trivy, Cosign, ZAP, STRIDE) | Fait |

## 10. Limites et suite

1. **Données réelles** : constituer un jeu annoté (visages variés, plaques marocaines, documents
   en arabe) et mesurer rappel et robustesse dessus. C'est la condition d'une mise en production.
2. **Arabe** : ajouter un modèle OCR qui lit l'arabe.
3. **Plaques** : réentraîner sur de vraies photos marocaines, mélangées à des photos variées pour éviter l'oubli constaté, et sortir du modèle AGPL.
4. **Vidéo** : accélérer (GPU, vérification échantillonnée) et permettre l'ajout de zones en revue.
5. **Clé EF8** : la tenir dans un KMS plutôt que dans l'environnement.
