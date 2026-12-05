# Subtitle AI Studio

Application web full-stack d'extraction et de traduction contextuelle de sous-titres par IA (**OpenAI GPT-6** : Luna, Terra, Sol, Astra), doublée d'un **éditeur bilingue synchronisé**, d'un **comparateur analytique de coûts**, d'un **lecteur vidéo cinéma** et d'un **export vidéo Soft-sub sans perte (MKV & MP4)**.

---

## Fonctionnalités

- **Dashboard & CRUD complet** : suivi temps réel PostgreSQL, création/édition/suppression de projets, filtres par statut, recherche, historique des tâches et accès direct **Regarder** en mode Cinéma.
- **Importation SRT & Vidéo avec extraction locale (0 €)** :
  - Import SRT strict (UTF-8 / BOM / Latin-1), détection de langue, détection des chevauchements et timings.
  - Import vidéo streaming (`MP4`, `MKV`, `MOV`, `WebM`, jusqu'à 2 Go) avec inspection `ffprobe`, extraction locale instantanée des pistes de sous-titres texte intégrées (`SRT`, `ASS`, `VTT`, `mov_text`) via **FFmpeg**, changement de piste, et **import manuel `.srt`** possible à tout moment si la vidéo n'en contient pas.
  - Remuxage audio automatique `AC3` / `EAC3` / `DTS` → `AAC stéréo` pour garantir le son dans tous les navigateurs sans ré-encodage vidéo.
- **Moteur IA OpenAI GPT-6 & découverte live des modèles** :
  - Gamme **OpenAI GPT-6** dédiée (`gpt-6-luna`, `gpt-6.2-luna`, `gpt-6.1-terra`, `gpt-6-sol`, `gpt-6.1-sol`, `gpt-6.2-sol`, `gpt-6-astra`, `gpt-6.2-astra`) avec compatibilité native (`reasoning_effort: "low"`).
  - Chiffrement serveur de la clé API (**Fernet**), test de connexion réseau, **synchronisation live** des modèles GPT-6 disponibles sur le compte et saisie d'un **ID de modèle libre**.
- **Traduction contextuelle en 2 passes (Celery / Redis)** :
  - **Passe 1 (Bible de traduction & Glossaire)** : analyse du script complet (personnages, tutoiement/vouvoiement, argot, ton) éditable avant ou après traduction.
  - **Passe 2 par lots contextuels** : fenêtre de contexte 8 répliques avant + 5 après, récupération partielle automatique et découpage des lots en cas de réponse incomplète, gestion `Retry-After` / détection immédiate de quota épuisé sur `HTTP 429`, préservation des `<i>...</i>` et `♪♪`, reprise sans perte et contrôle qualité automatique (`À vérifier`).
- **Analytique & Estimation de coût GPT-6** :
  - Badge de coût en direct dans l'éditeur et comparateur sur toute la gamme GPT-6 (tokens entrée/sortie, Passe 1 + Passe 2, coût standard & avec cache prompt en `$` / `€`, durée estimée, sélection du modèle en 1 clic).
- **Séries & Dossiers multi-épisodes (`/series`)** :
  - Regroupez plusieurs vidéos / épisodes (saison complète, saga, dossier thématique) dans un hub centralisé sans redondance.
  - **Import multi-fichiers** par glisser-déposer (plusieurs `.mp4/.mkv` + `.srt` associés en une seule fois, numérotation `S01 E01` détectée et triée automatiquement).
  - **Traduction à la carte ou en file complète** : traduisez épisode par épisode au fil de l'eau **ou** lancez toute la saison en file d'attente Celery en un clic.
  - **Bible & Glossaire partagés par série** : générez ou éditez la Bible une seule fois pour toute la série — tous les épisodes héritent automatiquement du glossaire, du ton et du tutoiement/vouvoiement (0 $ de Passe 1 sur les épisodes suivants).
- **Bibliothèque Vidéos locale zéro-copie (`/library`)** :
  - Reliée directement à votre dossier local (`MEDIA_LIBRARY_HOST_PATH`, ex. `C:/Users/.../Videos`) via montage Docker `/media_library`.
  - Parcourez vos dossiers, créez de nouveaux dossiers sur disque, et importez une saison entière ou des vidéos choisies **sans jamais dupliquer les fichiers vidéo** (association automatique des `.srt` voisins, suppression de projet sans danger pour vos vidéos locales).
- **Lecteur vidéo Cinéma, Masquer SDH & Épisode suivant ▶** :
  - **Plein écran natif** avec sous-titres synchronisés (**FR**, **VO+FR**, **VO**, **Off**), HUD auto-masqué, **Mode Cinéma** pleine largeur, vitesse (`0.5×`–`2×`), **Picture-in-Picture (PiP)**, reprise automatique de lecture et aperçu des répliques au survol de la barre de progression.
  - **Bouton « Masquer SDH » (touche `S`)** : masque à la volée les mentions malentendants `(rires)`, `[musique]`, `NOM :` et `♪♪` pendant la lecture, et disponible aussi en option lors de l'export (`.srt/.vtt` et Soft-sub `.mkv/.mp4`).
  - **Bouton « Épisode suivant ▶ » (`Shift+N`) & Auto-Next** : enchaînez l'épisode suivant depuis le lecteur, le plein écran ou le compte à rebours automatique en fin d'épisode.
  - Personnalisation des sous-titres (4 tailles, 3 styles dont contour cinéma, hauteur, synchro à la volée `±ms`) + raccourcis clavier (`Espace/K`, `F`, `T`, `J/L`, `←/→`, `C`, `S`, `M`, `G/H`, `[/]`, `Shift+N`).
  - Tableau bilingue éditable, **sauvegarde automatique**, rechercher & remplacer atomique, décalage de timings (`±ms`) et **timeline interactive**.
- **Exportation Sous-titres & Vidéo Soft-sub instantané** :
  - **SRT & WebVTT** : 6 contrôles pré-export (structure, séquence `1..N`, timestamps, chevauchements, lignes vides, UTF-8), option **Masquer les mentions malentendants (SDH)**, aperçu et téléchargement (FR, bilingue ou VO).
  - **Vidéo Soft-sub sans perte (`.mkv` / `.mp4`)** : remuxage FFmpeg instantané (`-c:v copy -c:a copy`, zéro perte de qualité), piste française taguée `fre` par défaut + option d'ajout de la piste VO en 2e piste activable, nettoyage SDH optionnel, et téléchargement en streaming pour les fichiers volumineux (2 Go+).

---

## Stack technique

- **Frontend** : Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS, shadcn/ui (Radix UI), Lucide Icons
- **Backend** : Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, httpx
- **Base de données & Queue** : PostgreSQL 16, Redis 7, Celery 5
- **Traitement média** : FFmpeg 7 / FFprobe
- **Sécurité** : Chiffrement Fernet (`cryptography`), assainissement des fichiers, isolation anti-injection des prompts

---

## Démarrage rapide avec Docker Compose

### 1. Configurer `.env`

```bash
cp .env.example .env
```

Générez une clé de chiffrement Fernet et renseignez `ENCRYPTION_KEY` (ainsi que `MEDIA_LIBRARY_HOST_PATH` vers votre dossier Vidéos local si souhaité) dans `.env` :

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### 2. Lancer toute l'infrastructure

```bash
docker compose up --build -d
```

Accès aux services :
- **Application web** : http://localhost:3000
- **API FastAPI** : http://localhost:8000
- **Documentation OpenAPI (Swagger)** : http://localhost:8000/docs

### 3. Configurer votre clé OpenAI

Rendez-vous dans **http://localhost:3000/providers** pour enregistrer votre clé **OpenAI**, puis cliquez sur **Synchroniser API** pour charger les modèles **GPT-6** de votre compte.

---

## Lancer les tests automatisés

```bash
# Suite backend (36 tests : API, SRT, traduction 2 passes GPT-6, coûts, FFmpeg soft-sub, Séries, Bibliothèque zéro-copie, SDH)
docker compose exec backend pytest -v

# Vérification TypeScript frontend
cd frontend && npm run typecheck
```
