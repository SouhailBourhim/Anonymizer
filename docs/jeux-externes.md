# Mesure sur des jeux synthétiques externes

Le jeu `anonymizer.synth` est produit par le projet lui-même : 100 % de rappel dessus valide la
chaîne, pas la performance. Quatre jeux publics, **synthétiques et déjà annotés**, faits par
d'autres, donnent une mesure plus sévère, et la première mesure des visages. Un cinquième, de vraies
photos, sert à vérifier les plaques.

## Jeux

| Jeu | Contenu utilisé | Licence |
| --- | --- | --- |
| [Face Synthetics](https://github.com/microsoft/FaceSynthetics) (Microsoft) | visages 3D, segmentation au pixel ; échantillon de 1000 images | R-UDA, recherche non commerciale |
| [plate-detector](https://github.com/IlyasMoutawwakil/plate-detector) (révision `8b11e23`, dossier `GENERATED_DATASET`) | plaques marocaines générées, inclinées et bruitées, 320×240 | **aucune licence indiquée** : évaluation locale seulement |
| [FATURA2](https://zenodo.org/records/10371464) | factures en anglais | CC BY 4.0 |
| [DocXPand-25k](https://github.com/QuickSign/docxpand/releases/tag/v1.0.0) ([article](https://arxiv.org/abs/2407.20662)) | textes des MRZ seulement | CC BY-NC-SA 4.0 |
| [license-plate-object-detection](https://huggingface.co/datasets/keremberke/license-plate-object-detection) (Roboflow) | **vraies photos**, 300 images et 304 plaques de la partie « test » ; plaques étrangères, pas marocaines | CC BY 4.0 |

Aucune image n'est copiée dans le dépôt.

## Méthode

- Réglages choisis sur un premier tirage, chiffres donnés sur un **second tirage** : visages 0–839
  puis 840–999 ; 200 plaques puis 200 autres ; 120 factures puis 80 (une seule en commun).
  **Exception, la MRZ** : règle écrite et mesurée sur le même jeu.
- Une zone est protégée si au moins 90 % de sa surface est masquée. « Avant » et « après » passent
  par le même évaluateur : celui de `master` ignorait la marge des zones rattrapées en vérification.
- MRZ : les chaînes de DocXPand sont rendues ici en Consolas, pas en OCR-B, sur fond uni (les photos
  annotées pèsent 17 Go et n'ont pas été utilisées).

## Résultats

| Jeu | Zones | Rappel avant | Rappel après | Sur-masquage avant → après |
| --- | --- | --- | --- | --- |
| Visages, 512 px | 172 | 89,0 % | **99,4 %** | 37 % → 65 % |
| Visages, 192 px | 172 | 87,8 % | **100 %** | 36 % → 65 % |
| Visages, 96 px | 132 | 81,1 % | **100 %** | 33 % → 62 % |
| Plaques marocaines | 200 | 68,5 % | **86,5 %** | 44 % → 52 % |
| Plaques sur photos | 304 | non mesuré | **98,4 %** | 65 % (après) |
| Factures : téléphones | 74 | 10,8 % | **100 %** | (factures) 67 % → 79 % |
| Factures : e-mails | 107 | 99,1 % | 99,1 % | |
| Factures : noms | 74 | 52,7 % | 55,4 % | |
| Factures : adresses | 274 | 49,6 % | 52,6 % | |
| MRZ (voir exception) | 232 | 2,2 % | **98,7 %** | 35 % → 59 % |

Les trois tailles de visages sont les mêmes 160 images réduites, pas des visages différents.
Chiffres bruts : [metrics/externes.json](../metrics/externes.json).

## Ce qui a changé

- **Visages** : presque tous étaient détectés, mais la boîte s'arrêtait aux sourcils (fronts hauts,
  barbes, profils). Marge portée de 15 % à 40 %.
- **Plaques** : second passage du modèle sur l'image débruitée (filtre médian), marge de 25 %.
- **Téléphones** : règle pour les numéros étrangers (« + » ou « Tél »).
- **MRZ** : règle nouvelle. Avant, une CNIE ou un passeport laissait lire nom, naissance et numéro.

## Réentraînement du modèle de plaques

YOLOv11n réentraîné 30 époques sur 9 600 plaques générées, à partir du modèle par défaut (RTX 5070
Laptop). Les 200 plaques de réglage servent de validation, les 200 de test n'ont pas été vues.
Rappel du détecteur seul, puis fausses détections :

| Modèle | Plaques générées (200) | Photos (304) | Fausses détections sur 300 photos |
| --- | --- | --- | --- |
| Par défaut | 86,5 % | 98,4 % | 2 |
| Réentraîné seul | 100 % | **61,2 %** | 9 |
| Les deux ensemble | **100 %** | 98,4 % | 11 |

- **Le modèle réentraîné a oublié les plaques ordinaires** : il manque des plaques grandes et nettes.
  Il ne doit jamais remplacer le modèle par défaut.
- **Ensemble, rien n'est perdu**, et la chaîne complète donne bien 200/200 et 299/304.
- **Le 100 % ne prouve pas un gain réel.** Test et entraînement sortent du même générateur (même
  police, même bruit, mêmes fonds), et le gain sur photos est nul. Le modèle a appris ce style
  d'image. Seules des photos marocaines annotées diraient s'il aide.

Il est donc **désactivé par défaut**. Pour l'ajouter :
`anonymize IMAGE --policy configs/policy.plaques-ma.yaml` (ou `ANON_POLICY` pour le service). Son
fichier reste local (`data/plates_ma/plaques-ma.onnx`, SHA-256 `068038ab…`) : le jeu n'a pas de
licence, le modèle n'est donc ni publié ni mis dans l'image Docker.

## Ce qui reste sous 98 %

- **Plaques inclinées et bruitées : 86,5 % avec la configuration par défaut** (voir ci-dessus).
- **Noms et adresses en anglais : environ 50 %.** Les règles et le NER visent le français et le
  Maroc. Un document anglophone ne doit pas être diffusé sans relecture complète.
- **Images de synthèse** : elles ne remplacent pas un jeu réel (éclairage, flou de bougé, arabe).
- **Photos de plaques** : le modèle par défaut a pu en voir une partie à l'entraînement (jeu public
  courant), le 98,4 % est donc peut-être optimiste. Les 5 manquées sont lointaines ou de biais.

## Refaire la mesure

Télécharger les jeux aux adresses ci-dessus. Les images et annotations vont dans `imgs/` et `anns/`
pour les plaques, côte à côte (`.jpg` et `.json`) pour les factures. Sous Windows (polices Arial et
Consolas) :

```bash
python training/external_data.py faces BRUT/faces data/ext     # puis plates, invoices, mrz
anonymize-eval data/ext/plaques-ma --classes face,plate,text,email,telephone,nom,adresse,mrz -o out/plaques.json
# Réentraînement (GPU, pip install ultralytics)
python training/external_data.py plates-train BRUT/plates-all data/plates_ma
python training/train_plates.py data/plates_ma/data.yaml --base license-plate-finetune-v1n.pt --epochs 30
anonymize-attack data/ext/faces-grands/images -o metrics/robustesse-synth.json
```
