# IGN Espace Collaboratif — Documentation Développeur

Plugin QGIS permettant d'interagir avec l'API collaborative IGN depuis QGIS.

---

## Table des matières

1. [Présentation](#présentation)
2. [Architecture](#architecture)
3. [API REST IGN](#api-rest-ign)
4. [Modèles de données](#modèles-de-données)
5. [Configuration et profils](#configuration-et-profils)
6. [Base de données locale](#base-de-données-locale)
7. [Tests](#tests)
8. [Dépendances](#dépendances)

---

## Présentation

Le plugin offre deux fonctionnalités principales :

- **Signalements** : importer, consulter, créer et répondre à des rapports géolocalisés adressés aux services IGN.
- **Contribution directe (Guichets)** : charger, éditer et synchroniser des couches vecteur avec les bases de données hébergées sur la plateforme.

---

## Architecture

![Architecture Espace Collaboratif](archi_espace_co_simplifiee.jpg)

```
QGIS Interface
      │
      ▼
PluginModule          ← Point d'entrée, barre d'outils, signaux QGIS
      │
      ├── Contexte              ← État de session (profil, client, BDD, layers)
      │
      ├── FormConnection        ← Authentification
      ├── FormChargerGuichet    ← Import des signalements
      ├── FormCreateReport      ← Création de signalements
      ├── SeeReport             ← Consultation
      ├── ReplyReport           ← Réponse à un signalement
      └── ImporterGuichet       ← Contribution directe (guichets)
              │
      ┌───────┴────────────────────────┐
      │                                │
   core/HttpRequest             core/SQLiteManager
   core/WfsGet / WfsPost /WfsPatch
```


**Load du plugin** : `Contexte` est instancié une fois et transmis à tous les orchestrateurs (ce qui signifie qu'on nous demande de nous connecter dès le chargement du plugin via ZIP> comportement normal et non plus seulement lors de l'appui sur le bouton). Il expose : `profil`, `client`, `dbPath`, `iface`, `project`.

La toolbar et ses actions sont créées dans `initGui()`. `unload()` déconnecte les signaux du projet et des couches,
retire les éléments graphiques et libère le `Contexte` singleton appartenant à l’instance du plugin. Cette symétrie
permet la désactivation puis la réactivation sans accumuler de connexions ni supprimer les fichiers de log.
Si le projet définit un proxy, celui-ci est appliqué aux variables d'environnement nécessaires aux requêtes QGIS.
Les valeurs antérieures sont restaurées à la désactivation, sauf si un autre composant les a modifiées depuis.

### Tâches de téléchargement

La récupération de la liste des couches, de leurs détails et des données WFS est exécutée avec
`QgsTask.fromFunction`. La fonction de tâche reçoit toujours l'objet `task` afin de signaler la progression et de
vérifier l'annulation. Le réseau utilise `QgsBlockingNetworkRequest`, thread-safe et compatible avec les proxys et
l'authentification QGIS.

Le worker WFS reçoit des valeurs préparées sur le thread principal (chemin SQLite, emprise et contexte de
transformation CRS). Il ne lit pas `QgsProject`, ne manipule pas de couche ni de widget, et ouvre sa propre connexion
SQLite. La création et la configuration des couches QGIS sont réalisées dans le callback de fin sur le thread
principal. Les tâches du plugin sont annulées lors de `unload()`.

---

## API REST IGN

La documentation de l'API collaborative est disponible ici :  
<https://espacecollaboratif.ign.fr/gcms/api/doc/>

**Authentification** : OAuth2/Keycloak (PKCE), gérée par ign_keycloak/KeycloakService.py et KeycloakAuthListener.py
**Proxy** : lu depuis la configuration du projet et appliqué aux variables d'environnement nécessaires aux requêtes.
Les valeurs initiales sont restaurées à la désactivation si elles n'ont pas été modifiées par un autre composant.
Les journaux ne doivent pas contenir d'URL complète, de paramètres de requête, de corps de réponse ou de jeton.


| Endpoint | Méthode | Rôle | Format |
|---|---|---|---|
| `/gcms/wfs` | GET | Features guichet (WFS GetFeature) | JSON |
| `/gcms/wfstransactions` | POST | Transactions WFS (INSERT/UPDATE/DELETE) | XML/WKT |
| `/gcms/wfs` | GET | Features guichet (WFS GetFeature) | JSON |

---

## Modèles de données

### `Remarque` (signalement)
Champs clés : `id`, `position` (Point), `statut`, `commentaire`, `auteur` (Author), `listeGeoReponse` (GeoResponse[]), `listeSketch` (Sketch[]), `listeDocument`, `listeTheme` (Theme[]).

### `Profil`
Champs clés : `auteur` (Author), `geogroup` (Group), `themes`, `statut`, `prive`, `zoneGeographique`.

### `Sketch`
Types (`sketchType`) : `Vide`, `Point`, `Ligne`, `Polygone`, `Texte`, `Fleche`.  
Contient une liste de `Point` et des `SketchAttributes` (clé/valeur).

### Constantes clés 
| Constante | Valeur |
|---|---|
| `MAX_TAILLE_UPLOAD_FILE` | 16 Mo |
| `STATUT` | `undefined`, `submit`, `pending`, `valid`, `reject`, … |

---

## Configuration et profils

### Fichiers de config XML (par projet)
Gérés par `PluginHelper` :

| Clé XML | Rôle |
|---|---|
| `xml_Pagination` | Taille de page pour les requêtes |
| `xml_DateExtraction` | Filtre date import signalements |
| `xml_Group` | Accès groupe privé (booléen) |
| `xml_CalqueFiltrage` | Couche source de la bbox de filtrage |

### Préférences utilisateur (persistées)
- `save_login()` / `load_login()` — identifiants
- `save_groupeactif()` / `load_groupeactif()` — groupe actif
- `save_preferredThemes()` / `load_preferredThemes()` — thèmes favoris

---

## Base de données locale

Fichier : `{projectDir}/espacecollaboratif.db` (SQLite/Spatialite)

Géré par `SQLiteManager` :
- Cache des signalements et de leurs métadonnées
- Tracking des transactions guichet (INSERT/UPDATE/DELETE)
- Méthodes clés : `selectRowsInTableOfTables()`, `selectExistingCleabs()`, `deleteRowsInTableBDUni()`

---

## Tests

La CI exécute actuellement :

- une vérification Ruff ciblée des erreurs de syntaxe et erreurs critiques Python ;
- `actionlint` pour vérifier les workflows GitHub Actions ;
- la création et la validation de l'archive installable à chaque tag `v*`.

L'archive de chaque tag est publiée comme artefact GitHub Actions `acceptance-<tag>`,
téléchargeable pendant 30 jours pour les tests d'acceptation. Les tests unitaires
et les tests PyQGIS ne sont pas encore configurés ; leur périmètre et leur
environnement cible restent à définir. Le plugin annonce QGIS 3.44 à 4.99 :
l'image QGIS 3.40 utilisée par d'autres projets ne valide pas cette compatibilité.

La publication vers le dépôt officiel QGIS est réservée aux releases GitHub
publiées qui ne sont pas des préversions. Une release stable est publiée
uniquement après la réussite des contrôles et de la validation de l'archive.

---

## Dépendances

| Bibliothèque | Usage |
|---|---|
| `qgis` / `qgis.PyQt` | API QGIS, widgets Qt, CRS, layers, features |
| `xml.etree.ElementTree` | Parsing XML |
| `json` | Sérialisation JSON |
| `sqlite3` | Cache local |
| `configparser` | Lecture de `metadata.txt` |

CRS de référence interne : **EPSG:2154** (Lambert-93). Les transformations vers le CRS du projet sont gérées par `PluginHelper`.
