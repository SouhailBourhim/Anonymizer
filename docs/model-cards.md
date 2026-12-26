# Fiches modèles

Chaque modèle est récupéré à une URL figée et vérifié par SHA-256 à chaque chargement
([anonymizer/models.py](../anonymizer/models.py)). Le modèle de plaques a une variante
réentraînée, optionnelle et locale (plus bas).

Mesures communes : jeu synthétique reproductible (`python -m anonymizer.synth data/synth --n 30 --seed 0`),
rappel = part des zones dont au moins 90 % de la surface est masquée.

## YuNet — détection de visages (principal)

| | |
| --- | --- |
| Fichier | `face_detection_yunet_2023mar.onnx` (OpenCV Zoo), SHA-256 `8f2383e4…` = oid LFS publié |
| Licence | MIT |
| Rôle | Détecteur principal des visages, et vérificateur sur la sortie |
| Entraînement | WIDER FACE (selon OpenCV Zoo) |
| Seuils | bas 0,3 / haut 0,6 ([configs/policy.yaml](../configs/policy.yaml)) |
| Mesuré ici | Rappel 99,8 % (475/476) sur visages de synthèse avec une marge de 40 % ; 86,3 % avec 15 % ([détail](jeux-externes.md)). Aucun jeu réel. |
| Limites connues | Petits visages (< 10 px), forte occultation. Boîte serrée : front, barbe et arrière des profils dépassent, d'où la marge de 40 %. Compensé en partie par Haar en vérification et par la zone grise (masquée **et** revue). |

## Haar cascade frontale — vérificateur visages

| | |
| --- | --- |
| Fichier | `haarcascade_frontalface_default.xml`, livré avec OpenCV 4.14 |
| Licence | Licence Intel/BSD d'OpenCV |
| Rôle | Second avis indépendant sur la sortie seulement ; jamais seul détecteur |
| Limites | Beaucoup de faux positifs sur textures ; inoffensifs en vérification (une zone déjà noire est ignorée). |

## YOLOv11n plaques — détection de plaques

| | |
| --- | --- |
| Fichier | `license-plate-finetune-v1n.onnx`, révision Hub `251a30d7…`, SHA-256 `693133a1…` = oid LFS |
| Source | morsetechlab/yolov11-license-plate-detection (Hugging Face) |
| Licence | **AGPL-3.0** : un service exposé à des tiers doit publier son code source. À remplacer (ou réentraîner sur une base non AGPL) avant tout usage commercial fermé. |
| Rôle | Détecteur et vérificateur des plaques ; images > 1 280 px découpées en tuiles |
| Entraînement | Plaques diverses, pas spécifiquement marocaines |
| Mesuré ici | Rappel plaques 100 % (31/31) sur le jeu interne ; **86,5 % (173/200)** sur plaques marocaines générées, inclinées et bruitées ; **98,4 % (299/304)** sur photos de plaques étrangères ([détail](jeux-externes.md)). Avec l'OCR comme second avis et un second passage sur image débruitée. |
| Limites | Pas d'ajustement au format marocain. Plaques inclinées ou bruitées : 13,5 % manquées. De nuit : non mesuré. |

### Variante réentraînée (optionnelle, locale)

| | |
| --- | --- |
| Fichier | `data/plates_ma/plaques-ma.onnx`, SHA-256 `068038ab…` ; **non distribué** |
| Entraînement | 30 époques sur 9 600 plaques marocaines **générées** (jeu sans licence), [training/train_plates.py](../training/train_plates.py) |
| Licence | AGPL-3.0 (modèle de départ), jeu sans licence : usage local seulement |
| Rôle | En plus du modèle par défaut, via `extra_plate_model` ([policy.plaques-ma.yaml](../configs/policy.plaques-ma.yaml)) |
| Mesuré ici | 100 % (200/200) sur plaques générées ; **61,2 % seul sur photos** : ne jamais l'utiliser seul |
| Limites | A appris le style du générateur ; aucun gain constaté sur photos |

## RapidOCR (PP-OCRv3) — lecture du texte

| | |
| --- | --- |
| Paquet | `rapidocr_onnxruntime` 1.2.3 : `ch_PP-OCRv3_det`, `ch_PP-OCRv3_rec`, `ch_ppocr_mobile_v2.0_cls` |
| Licence | Apache-2.0 (paquet et modèles PaddleOCR) |
| Rôle | Lit chaque ligne ; les règles décident si elle est sensible (email, téléphone, CIN, MRZ, IBAN validé, plaque marocaine, adresse, champ d'identité) |
| Mesuré ici | Rappel texte 100 % (55/55) sur le jeu synthétique, dont noms en capitales et adresses. Factures en anglais : e-mails 99 %, téléphones 100 %, noms 55 %, adresses 53 %. MRZ : 98,7 % ([détail](jeux-externes.md)) |
| Limites | **L'arabe n'est pas lu** : un nom en arabe sur une CIN ou une enseigne n'est pas détecté. Lectures erronées courantes (« @ » lu « 0 », mots collés) compensées par des règles tolérantes. |

## spaCy `fr_core_news_sm` 3.8.0 — noms de personnes (NER)

| | |
| --- | --- |
| Source | explosion/spacy-models, roue figée par SHA-256 `7d6ad14c…` |
| Licence | LGPL-LR (modèle), MIT (spaCy) |
| Rôle | Entités `PER` dans les lignes OCR ; retenues seulement si au moins deux mots alphabétiques à majuscule |
| Entraînement | WikiNER, UD French Sequoia |
| Limites | Rate les noms en capitales (« BENNANI MOHAMED ») : couverts par la règle des champs d'identité (« Nom : »). Sans contexte, voit des personnes partout (« Salle B2 ») : d'où le filtre. Noms marocains peu présents dans WikiNER. |

## SFace — reconnaissance faciale (évaluation seulement)

| | |
| --- | --- |
| Fichier | `face_recognition_sface_2021dec.onnx` (OpenCV Zoo), SHA-256 `0ba9fbfa…` = oid LFS |
| Licence | Apache-2.0 |
| Rôle | **Uniquement** dans `anonymize-attack` : mesurer si un visage masqué peut être réidentifié. Absent de l'image de production. |
| Seuil | cosinus 0,363 (publié avec le modèle) |
| Mesuré ici | Voir [rapport](rapport.md#6-robustesse) : sur 162 visages de synthèse, box 0 %, flou fort 1,2 %, pixellisation 7,4 % ; témoin flou léger 100 %. Deux visages différents de ce jeu dépassent le seuil dans 5,8 % des cas. |
