# Note de conformité

Cadre : loi marocaine n° 09-08 relative à la protection des personnes physiques à l'égard du
traitement des données à caractère personnel, sous le contrôle de la CNDP ; RGPD si des personnes
situées dans l'Union sont concernées. Cette note décrit ce que fait l'outil ; elle ne remplace pas
l'analyse du responsable de traitement ni l'avis d'un juriste.

## Ce que l'outil traite

| Donnée | Où | Combien de temps |
| --- | --- | --- |
| Image ou vidéo originale (visages, plaques, documents) | Stockage du job | Supprimée dès la fin du traitement. Avec EF8 activé : chiffrée (AES-256-GCM) et gardée **seulement** si une revue est nécessaire, détruite à la décision. |
| Sortie anonymisée | Stockage du job | 7 jours (`ANON_RETENTION_DAYS`), puis purge automatique horaire |
| Rapport (empreintes SHA-256, boîtes, scores, types d'entités) | Base | Conservé : preuve du traitement. Ne contient **ni** le texte lu, **ni** le nom de fichier. |
| Journal d'audit (qui, quelle action, quel job, résultat) | Base | Conservé ; identifiants seulement |
| Comptes (email, hachage Argon2, rôle) | Base | Durée du compte |

L'outil **détecte** des visages pour les détruire ; il ne les reconnaît pas et ne constitue pas de
gabarit biométrique. La reconnaissance faciale (SFace) n'existe que dans l'outil d'évaluation, sur
des données de test, hors de l'image de production.

## Principes

- **Finalité** : rendre des images et vidéos diffusables (open data, partage, formation de modèles)
  sans exposer les personnes. Aucune autre exploitation des originaux.
- **Minimisation** : originaux non conservés par défaut ; métadonnées (GPS, appareil) retirées de
  toutes les sorties et de l'original chiffré ; piste audio supprimée des vidéos.
- **Durée** : 7 jours pour les sorties, durée de la revue pour les originaux chiffrés.
- **Sécurité** : rôles (opérateur, DPO, data scientist, admin), séparation des tâches (on ne relit
  pas son propre job), jetons courts, frein à la force brute, chiffrement au repos des originaux
  gardés, conteneur durci, chaîne CI de sécurité. Détail : [modèle de menaces](threat-model.md).
- **Exactitude du masquage** : priorité au rappel (zone incertaine masquée **et** relue), contre-
  vérification par des détecteurs indépendants, job bloqué s'il reste un élément lisible.

## Anonymisation ou pseudonymisation ?

Masquer visages, plaques et texte réduit fortement le risque, sans le supprimer : silhouette,
vêtements, lieu, date ou contexte peuvent encore permettre de reconnaître quelqu'un. Les sorties
doivent donc être présentées comme **désidentifiées**, pas comme anonymes au sens strict, et leur
diffusion évaluée au cas par cas (par exemple par une analyse d'impact).

Mesures de ce risque dans ce projet :
- la boîte noire, méthode par défaut, est irréversible ;
- pixellisation et flou fort laissent un doute (7,4 % et 1,2 % de rapprochements sur 162 visages
  de synthèse, en partie dus au hasard) : à éviter pour une diffusion ; un flou léger est, lui,
  réidentifié à 100 %
  ([rapport](rapport.md#6-robustesse)) ;
- le rappel n'est mesuré que sur données synthétiques (et des photos de plaques étrangères), et reste sous 98 % pour les plaques inclinées
  ou bruitées et les textes en anglais ([détail](jeux-externes.md)) ; un jeu réel reste à constituer.

## Points à régler par le responsable de traitement

1. Formalités auprès de la CNDP pour le traitement des images sources (déclaration ou
   autorisation selon la nature des données et la finalité).
2. Information des personnes filmées ou photographiées, en amont de la collecte.
3. Hébergement : localisation des serveurs et transferts hors du Maroc.
4. Activer EF8 seulement si la revue sur original est nécessaire, et garder la clé dans un
   coffre (KMS), pas dans un fichier.
5. Constituer et annoter un jeu réel (visages, plaques marocaines, documents en arabe) pour mesurer
   le rappel réel avant mise en production.
