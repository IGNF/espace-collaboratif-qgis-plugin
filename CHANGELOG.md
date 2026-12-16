# Changelog

Toutes les modifications notables de ce projet seront documentées dans ce fichier.

Le format est basé sur [Keep a Changelog](https://keepachangelog.com/fr/1.0.0/),
et ce projet adhère au [Semantic Versioning](https://semver.org/lang/fr/).


## [Unreleased]

### Corrigé
- Chargement de SpatiaLite par chemin absolu dans le bundle QGIS sous macOS lorsque le chargement par nom échoue (#270).
## [5.2.4] - 2026-12-15

### Modifié
- Exécution du téléchargement des couches WFS via `QgsTask`, avec suivi de la progression et possibilité d'annulation.

### Corrigé
- Correction du bug de style.

## [5.2.3] - 2026-11-25

### Corrigé
- Correction de l'ouverture des statistiques et du filtre administrateur lorsque l'API renvoie un nom d'utilisateur numérique.
- Conservation des Z existants lors de l'envoi des créations et modifications BDUni ; la valeur -1000 est ajoutée uniquement aux géométries sans Z.
- Envoi des transactions d'édition (POST) et des déplacements de signalement (PATCH) avec l'en-tête `Content-Type: application/json` ; sans lui, Qt envoyait le corps en `application/x-www-form-urlencoded` et le serveur rejetait la requête avec `Le paramètre [{"comment": "SIG-QGIS", "actions": ...}] n'est pas autorisé`.

## [5.2.2] - 2026-10-16

### Ajouté
- Ajout du champ Groupe dans la table des signalements

### Modifié
- Abandon du fichier de ressources Qt compilé (`resources.py` / `resources.qrc.src`) au profit d'un chargement direct des icônes depuis le dossier `images/` via `PluginPath.resources_path()`, ce qui supprime le besoin de recompiler un fichier QRC
- Retour compatibilité version 3.44.X

## [5.2.1] - 2026-09-08
- Correction enum Qt6

## [5.2.0] - 2026-08-27

### Ajouté
- Ajout des formats vecteurs GeoJSON/JSON, GeoPackage, KML/KMZ lors de la sélection d'emprise (#221)
- Possibilité d'extraire et de télécharger les signalements même si la couche d'emprise n'est pas affichée (#222, #223)

### Modifié
- Abandon de la compatibilité QGIS 3.x — le plugin requiert désormais QGIS 4.x (Qt6) exclusivement
- Suppression de la couche de compatibilité Qt5/Qt6 (`qt_compat`) et migration complète vers Qt6
- Remplacement de la bibliothèque `requests` par l'API réseau de QGIS (`QgsNetworkAccessManager`) pour l'ensemble des requêtes HTTP

### Corrigé
- Verrouillage de la couche d'emprise pour éviter des suppressions accidentelles (#226)
- Blocage de la création de signalement si l'utilisateur ne les a pas téléchargés au préalable (#227)
- Correction des doublons de signalements lors de la pagination, par ajout d'un tri (#230, #231)
- Renommage de `resources.qrc` en `resources.qrc.src` pour empêcher `qgis-plugin-ci` de régénérer à l'empaquetage un `resources_rc.py`

## [5.1.2] - 2026-07-06

### Corrigé
- Correction de la gestion du proxy 
- Correction de l'ordre de chargement des styles de couche afin d'alléger l'affichage des guichets lourds

## [5.1.1] - 2026-06-24

### Ajouté

### Modifié
- Modification email metadata

## [5.1.0] - 2026-06-24

### Ajouté
- Documentation développeur (#178)

### Modifié
- Optimisation de la synchronisation SQLite (vacuum, numéro de réconciliation)
- Amélioration de la gestion des contraintes bloquantes : validation REGEX avant commit pour éviter l'affichage inutile du bandeau d'erreur (#187)
- Amélioration de la gestion des transactions et des erreurs proxy
- Réduction du délai d'attente lors de la validation serveur
- gestion des erreurs de connexion améliorée
- Mise à jour de la documentation


## [5.0.9] - 2026-05-28

### Modifié
- Modifications système d'authentification

## [5.0.8] - 2026-05-20

### Corrigé
- Correction de l'application des contraintes bloquantes lors de la création d'un nouvel objet
- Ajout de styles ponctuels supplémentaires (triangle, carré, etc.)
- Correction du menu déroulant dans l'interface de téléchargement des couches

## [5.0.7] - 2026-05-18

### Modifié
- Mise en conformité avec les exigences d'analyse statique du dépôt officiel QGIS

## [5.0.6] - 2026-05-18

### Modifié
- Vérification SSL activée systématiquement sur toutes les requêtes réseau
- Ajout de délais d'attente (timeout) sur les appels HTTP pour éviter les blocages indéfinis
- Organisation des paramètres de connexion au service d'authentification 

## [5.0.5] - 2026-05-07

### Modifié
- Mise à jour de fonctions XML dépréciées

## [5.0.4] - 2026-05-07

### Corrigé
- Thème du signalement précédent à nouveau pré-sélectionné à l'ouverture du formulaire de création (#173, régression 5.0.3)
- Nouveau signalement désormais affiché automatiquement sur la carte après envoi, sans nécessiter un re-téléchargement manuel
- "Créer un signalement unique" à nouveau sélectionné par défaut lors de la création avec plusieurs croquis (#172 /#175, régression 5.0.3)
- Téléchargement des signalements fonctionnel même si les couches Signalement/Croquis sont déjà présentes (projet issu d'une version antérieure) : reconnexion automatique des couches à la base SQLite courante (#176)

## [5.0.3] - 2026-04-13

### Modifié
- Compatibilité Qt5/Qt6

## [5.0.2]

### Ajouté
- Filtre spatial sur le guichet
- Option de téléchargement public

### Corrigé
- Bug lié aux attributs NULL

## [5.0.1]

### Ajouté
- Filtre spatial sur le guichet
- Option de téléchargement public

### Corrigé
- Bug lié aux attributs NULL

## [5.0.0]

- Première version majeure
