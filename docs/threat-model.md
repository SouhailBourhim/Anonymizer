# Modèle de menaces (STRIDE)

Périmètre : API FastAPI, worker Celery, PostgreSQL, Redis, stockage des fichiers de jobs, page de
revue, chaîne CI/CD. Actifs à protéger, par ordre de sensibilité :

1. **Originaux** (visages, plaques, documents) : données personnelles, parfois sensibles.
2. **Sorties anonymisées** : sûres seulement si rien n'a été manqué.
3. **Comptes et jetons** des opérateurs, DPO et admins.
4. **Journal d'audit et rapports** : preuve de conformité.
5. **Modèles et image de conteneur** : la confiance dans le traitement en dépend.

## Frontières de confiance

```
navigateur / client API ──HTTPS──▶ API ──▶ PostgreSQL
                                    │  └──▶ Redis ──▶ worker ──▶ stockage /data
                                    └──▶ stockage /data
CI GitHub ──▶ registre GHCR (image signée) ──▶ déploiement
Hugging Face / GitHub (poids des modèles) ──▶ build de l'image
```

## Menaces et mesures

| STRIDE | Menace | Mesure en place | Où | Reste à faire |
| --- | --- | --- | --- | --- |
| **S**poofing | Vol ou devinette de mot de passe | Argon2, 12 caractères minimum, temps constant (email inconnu = même coût), frein à 5 échecs par compte et 20 par IP en 15 min (429) | `security.py`, `app.py` | Compteurs dans Redis si plusieurs instances ; MFA pour admin et DPO |
| S | Jeton volé ou forgé | JWT HS256 de 30 min, secret ≥ 32 caractères venu de l'environnement, algorithme imposé au décodage | `security.py`, `settings.py` | Révocation (liste de jetons) |
| **T**ampering | Modèle remplacé (poids piégés, chaîne d'approvisionnement) | URL figée (révision Hub), SHA-256 vérifié à chaque chargement, téléchargement au build seulement | `models.py`, `Dockerfile` | — |
| T | Fichier piégé (polyglotte, bombe de décompression, traversée de chemin dans un ZIP) | Type réel par octets magiques, plafonds de taille et de dimensions, ZIP : noms ignorés, ratio et volume réellement lus plafonnés | `inputs.py`, `batch.py`, `video.py` | Décodage dans un processus isolé (seccomp) |
| T | Image de conteneur modifiée après la CI | Image signée par Cosign (sans clé, OIDC GitHub) et SBOM attesté | `ci.yml` | Vérifier la signature au déploiement (`cosign verify`) |
| **R**epudiation | « Je n'ai pas validé ce job » | Journal d'audit (qui, quoi, quand, résultat) ; décision de revue écrite dans le rapport ; pas d'auto-validation | `db.py`, `jobs.py` | Journal en ajout seul (WORM) ou exporté vers un SIEM |
| **I**nformation disclosure | Fuite d'un visage ou d'une plaque manqués | Rappel d'abord : zone grise masquée **et** revue humaine ; vérification croisée par des détecteurs indépendants ; job bloqué si résidu ; porte rappel ≥ 98 % en CI | `pipeline.py`, `evaluate.py` | Mesure sur un jeu réel marocain annoté |
| I | Volumétrie exposée par la supervision | `/metrics` absent sans jeton, jeton comparé en temps constant, réponse 404 sinon ; comptes seulement | `app.py`, `metrics.py` | — |
| I | Accès au job d'un autre utilisateur | Contrôle par objet (404, pas 403) ; DPO et admin seulement en lecture transverse | `app.py` | — |
| I | Métadonnées (GPS, appareil) | Réencodage sans métadonnées, vérifié ; vidéo : piste son supprimée, atomes GPS contrôlés | `metadata.py`, `video.py` | — |
| I | Données qui traînent | Originaux supprimés dès le traitement, ou chiffrés (AES-256-GCM, liés au job) le seul temps de la revue (EF8) ; purge des sorties à l'échéance (7 jours) ; journaux sans nom de fichier | `jobs.py`, `vault.py`, `purge.py` | Clé EF8 dans un KMS |
| I | Page de revue détournée (XSS, cadre) | CSP stricte sans `unsafe-inline`, `frame-ancestors 'none'`, données insérées en texte seulement, jeton en mémoire | `static/`, `app.py` | — |
| **D**enial of service | Gros fichiers, vidéos longues, ZIP énormes | Plafonds d'envoi, de pixels, d'images vidéo et de fichiers par ZIP ; traitement asynchrone (Celery) | `app.py`, `video.py`, `batch.py` | Quotas par utilisateur ; limite de débit globale au proxy |
| **E**levation of privilege | Opérateur qui se donne des droits | Rôles vérifiés côté serveur sur chaque route ; création de comptes réservée à l'admin | `app.py` | — |
| E | Évasion du conteneur | Utilisateur non root, système de fichiers en lecture seule, `cap_drop: ALL`, `no-new-privileges` ; Trivy bloque les failles corrigibles | `Dockerfile`, `docker-compose.yml`, `ci.yml` | — |

## Contrôles automatiques (CI)

| Outil | Ce qu'il bloque |
| --- | --- |
| ruff, Bandit | Défauts de code et motifs dangereux en Python |
| pip-audit | Dépendances avec failles connues ; exception unique et documentée : CVE-2026-137940 (Pillow `ImageMath`, inutilisé, sans correctif) |
| gitleaks | Secrets dans l'historique Git |
| `anonymize-eval` | Rappel < 98 % sur le jeu synthétique |
| Syft | Produit le SBOM (SPDX) de l'image |
| Trivy | Failles CRITICAL/HIGH corrigibles dans l'image |
| OWASP ZAP | En-têtes de sécurité manquants, divulgation d'erreurs (API démarrée) |
| Cosign | Signe l'image publiée et atteste son SBOM (master) |
