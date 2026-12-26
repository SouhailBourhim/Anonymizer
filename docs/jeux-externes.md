# Mesure sur des jeux synthétiques externes

Le jeu `anonymizer.synth` est produit par le projet lui-même : 100 % de rappel dessus valide la
chaîne, pas la performance. Quatre jeux publics, **synthétiques et déjà annotés**, faits par
d'autres, donnent une mesure plus sévère, et la première mesure des visages.

## Jeux

| Jeu | Contenu utilisé | Licence |
| --- | --- | --- |
| [Face Synthetics](https://github.com/microsoft/FaceSynthetics) (Microsoft) | visages 3D, segmentation au pixel ; échantillon de 1000 images | R-UDA, recherche non commerciale |
| [plate-detector](https://github.com/IlyasMoutawwakil/plate-detector) (révision `8b11e23`, dossier `GENERATED_DATASET`) | plaques marocaines générées, inclinées et bruitées, 320×240 | **aucune licence indiquée** : évaluation locale seulement |
| [FATURA2](https://zenodo.org/records/10371464) | factures en anglais | CC BY 4.0 |
| [DocXPand-25k](https://github.com/QuickSign/docxpand/releases/tag/v1.0.0) ([article](https://arxiv.org/abs/2407.20662)) | textes des MRZ seulement | CC BY-NC-SA 4.0 |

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

## Ce qui reste sous 98 %

- **Plaques inclinées et bruitées : 86,5 %.** Le modèle n'a pas appris le format marocain. Baisser
  le seuil à 0,05 ne donnait que 91 % sur le premier tirage. La vraie réponse est un réentraînement
  (`training/train_plates.py`).
- **Noms et adresses en anglais : environ 50 %.** Les règles et le NER visent le français et le
  Maroc. Un document anglophone ne doit pas être diffusé sans relecture complète.
- **Images de synthèse** : elles ne remplacent pas un jeu réel (éclairage, flou de bougé, arabe).

## Refaire la mesure

Télécharger les jeux aux adresses ci-dessus. Les images et annotations vont dans `imgs/` et `anns/`
pour les plaques, côte à côte (`.jpg` et `.json`) pour les factures. Sous Windows (polices Arial et
Consolas) :

```bash
python training/external_data.py faces BRUT/faces data/ext     # puis plates, invoices, mrz
anonymize-eval data/ext/plaques-ma --classes face,plate,text,email,telephone,nom,adresse,mrz -o out/plaques.json
anonymize-attack data/ext/faces-grands/images -o metrics/robustesse-synth.json
```
