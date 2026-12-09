# -*- coding: utf-8 -*-
"""
Created on 29 sept. 2015
Updated on 30 nov. 2020

version 4.0.1, 15/12/2020

@author: AChang-Wailing, EPeyrouse, NGremeaux
"""
import os.path
import ntpath
import time
from typing import Optional
from qgis.PyQt import QtGui
from qgis.PyQt.QtGui import QImage
from qgis.PyQt.QtWidgets import QMessageBox, QDialog, QVBoxLayout, QTextEdit, QDialogButtonBox
from qgis.core import QgsCoordinateReferenceSystem, QgsFeatureRequest, QgsCoordinateTransform, QgsGeometry,\
    QgsVectorLayer, QgsRasterLayer, QgsProject, QgsWkbTypes, QgsLayerTreeGroup, QgsDataSourceUri,\
    QgsLayerTreeLayer, Qgis, QgsEditorWidgetSetup, QgsBlockingNetworkRequest, QgsApplication, QgsTask
from qgis.PyQt.QtNetwork import QNetworkRequest
from qgis.PyQt.QtCore import QUrl
from .Import_WMTS import importWMTS
from .Import_WFS import ImportWFS
from .PluginPath import resources_path
from .core.PluginLogger import PluginLogger
from .core.SketchAttributes import SketchAttributes
from .core.Point import Point
from .core.Sketch import Sketch
from .core import Constantes as cst
from .core.Community import Community
from .core.CommunitiesMember import CommunitiesMember
from .core.GuichetVectorLayer import GuichetVectorLayer
from .core.EditFormFieldFromAttributes import EditFormFieldFromAttributes
from .core.WfsGet import WfsGet
from .core.SQLiteManager import SQLiteManager
from .core.DynamicProgressBar import DynamicProgressBar
from .core.ign_keycloak.KeycloakService import KeycloakService
from .core.FlagProject import FlagProject
from .Import_WMSR import ImportWMSR
from .Import_WFS import ImportWFS
from .TableViewConstraints import TableViewConstraints
from .PluginHelper import PluginHelper
from .gui.form_info import FormInfo
from .gui.form_choix_groupe import FormChoixGroupe


class Contexte(object):
    """
    Classe de contexte du projet.
    """
    # instance du Contexte
    instance = None

    # client pour le service RIPart
    client = None

    # fenêtre de connexion
    loginWindow = None

    # le nom du fichier (projet qgis)
    projectFileName = ""

    # chemin vers la base de donnée sqlite
    dbPath = ""

    # répertoire du plugin
    plugin_path = os.path.dirname(os.path.realpath(__file__))

    # fichier xml de configuration
    ripartXmlFile = ""

    # objets QGis
    QObject = None
    QgsProject = None
    iface = None

    # map canvas,la carte courante
    mapCan = None

    # Le système géodésique employé par le service Ripart (WGS84; EPSG:2154)
    spatialRef = None

    # connexion à la base de données
    conn = None

    # le logger
    logger = None

    # les statistiques
    guichetLayers = []

    # extension sqlite
    sqlite_ext = ".sqlite"

    def __init__(self, QObject, QgsProject):
        """
        Constructeur.
        Initialisation du contexte et de la session utilisateur.

        :param QObject: classe fondamentale de Qt
        :type QObject: QObject

        :param QgsProject: le projet en cours
        :type QgsProject: QgsProject
        """
        # self.login = None
        self.__listNameIdFromAllUserCommunities = None
        self.projectDir = QgsProject.instance().homePath()
        self.projectFileName = ntpath.basename(QgsProject.instance().fileName())
        self.QObject = QObject
        self.QgsProject = QgsProject
        self.mapCan = QObject.iface.mapCanvas()
        self.iface = QObject.iface
        self.logger = PluginLogger("Contexte").getPluginLogger()
        self.spatialRef = QgsCoordinateReferenceSystem.fromEpsgId(cst.EPSGCRS4326)
        self.dbPath = SQLiteManager.getBaseSqlitePath()
        self.__userCommunity = None
        self.__activeCommunityName = ''
        self.__userName = ''
        self.__listNameOfCommunities = None
        self.__includePublicReports = False
        self.__mapToolsReport = None
        self.__communities = None
        # Connexion avec keycloack
        self.__keycloakService = None
        self.__tokenAccess = ''
        self.__tokenType = ''
        self.__tokenTimerStart = 0
        self.__tokenExpireIn = 0
        self.urlHostEspaceCo = ''
        # Par défaut dictionnaire des proxies à None
        # sinon il doit être rempli avec {"http": "http://proxy.ign.fr:3128", "https": "https://proxy.ign.fr:3128"}
        # {"http": self.proxyHttp, "https": self.proxyHttps}
        self.__proxies = None
        self.__proxyEnvironmentBefore = {}
        self.__proxyEnvironmentApplied = {}
        self.__backgroundTasks = set()

        try:
            # retrouve les formats de fichiers joints acceptés à partir du fichier formats.txt.
            with open(os.path.join(self.plugin_path, 'files', 'formats.txt'), 'r') as formatFile:
                lines = formatFile.readlines()
                self.formats = [x.split("\n")[0] for x in lines]
            self.urlHostEspaceCo = self.__setUrlHostEspaceCo()
            self.__setProxies()
        except Exception as e:
            self.logger.error("init contexte:" + format(e))
            raise

    def registerBackgroundTask(self, task) -> None:
        """Retain a plugin task and remove it from the registry when it finishes."""
        self.__backgroundTasks.add(task)
        task.taskCompleted.connect(lambda task=task: self.__backgroundTasks.discard(task))
        task.taskTerminated.connect(lambda task=task: self.__backgroundTasks.discard(task))
        QgsApplication.taskManager().addTask(task)

    def cancelBackgroundTasks(self) -> None:
        """Cancel tasks started by this plugin before its context is released."""
        for task in tuple(self.__backgroundTasks):
            task.cancel()

    def hasActiveBackgroundTasks(self) -> bool:
        return any(task.isActive() for task in self.__backgroundTasks)

    def getProxies(self) -> {}:
        """
        Retourne le contenu du dictionnaire des proxys
        """
        return self.__proxies

    def __setProxies(self) -> None:
        """
        Applique le proxy du projet aux requêtes QGIS et mémorise l'environnement
        afin de pouvoir le restaurer au déchargement du plugin.
        """
        xmlproxy = PluginHelper.load_proxy(self.projectDir).text
        if xmlproxy is None or not str(xmlproxy).strip():
            return

        proxy = str(xmlproxy).strip()
        if not proxy.startswith(("http://", "https://")):
            self.logger.warning("Ignoring invalid project proxy configuration.")
            return

        self.__proxies = {'http': proxy, 'https': proxy}
        proxy_variables = ("HTTP_PROXY", "HTTPS_PROXY")
        if os.name != "nt":
            proxy_variables += ("http_proxy", "https_proxy")
        self.__proxyEnvironmentBefore = {
            variable: os.environ.get(variable) for variable in proxy_variables
        }
        self.__proxyEnvironmentApplied = {
            variable: proxy for variable in proxy_variables
        }
        os.environ.update(self.__proxyEnvironmentApplied)

    def restoreProxyEnvironment(self) -> None:
        """Restore proxy variables still carrying the value applied by this context."""
        for variable, applied_value in self.__proxyEnvironmentApplied.items():
            if os.environ.get(variable) != applied_value:
                continue
            previous_value = self.__proxyEnvironmentBefore[variable]
            if previous_value is None:
                os.environ.pop(variable, None)
            else:
                os.environ[variable] = previous_value

        self.__proxyEnvironmentBefore.clear()
        self.__proxyEnvironmentApplied.clear()

    def getCommunities(self) -> []:
        """
        :return: les groupes auxquels l'utilisateur est abonné.
        """
        return self.__communities

    def setCommunities(self, communities) -> None:
        """
        Affecte les groupes de l'utilisateur au contexte.

        :param communities: les groupes avec leurs caractéristiques
        :type communities: list
        """
        self.__communities = communities

    def getListNameIdFromAllUserCommunities(self) -> []:
        """
        :return: la liste des noms de groupes de l'utilisateur
        """
        return self.__listNameIdFromAllUserCommunities

    def setListNameIdFromAllUserCommunities(self, listNameIdFromAllUserCommunities) -> None:
        """
        Affecte la liste des noms de groupes de l'utilisateur au contexte.

        :param listNameIdFromAllUserCommunities: la liste des groupes utilisateur paramétrée dans l'espace collaboratif
        :type listNameIdFromAllUserCommunities: list
        """
        self.__listNameIdFromAllUserCommunities = listNameIdFromAllUserCommunities

    def getUserNameCommunity(self) -> str:
        """
        :return: le nom de l'utilisateur du groupe actif auquel il appartient
        """
        return self.__userName

    def setUserNameCommunity(self, userName) -> None:
        """
        Affecte le nom de l'utilisateur du groupe actif au Contexte.

        :param userName: le nom de l'utilisateur
        :type userName: str
        """
        self.__userName = userName

    def getUserCommunity(self) -> Community:
        """
        :return: le groupe de l'utilisateur
        """
        return self.__userCommunity

    def setUserCommunity(self, community) -> None:
        """
        Affecte le groupe de l'utilisateur au Contexte.

        :param community: le groupe de l'utilisateur et ses caractéristiques
        :type community: Community
        """
        self.__userCommunity = community

    def setActiveCommunityName(self, name) -> None:
        """
        Affecte le nom du groupe actif de l'utilisateur au Contexte.

        :param name: le nom du groupe actif
        :type name: str
        """
        self.__activeCommunityName = name

    def getActiveCommunityName(self) -> str:
        """
        :return: le nom du groupe actif de l'utilisateur
        """
        return self.__activeCommunityName

    def setIncludePublicReports(self, include):
        """
        Affecte le choix de l'utilisateur concernant l'inclusion des signalements publiques.
        
        :param self: Description
        :param include: Description
        """
        self.__includePublicReports = include

    def getIncludePublicReports(self):
        """
        :return: le choix de l'utilisateur concernant l'inclusion des signalements publiques.
        """
        return self.__includePublicReports

    def isUserCommunityAdmin(self) -> bool:
        """
        :return: True si l'utilisateur est administrateur de sa communauté active.
        """
        community = self.getUserCommunity()
        if community is None:
            return False
        return community.isAdmin()




    def __setUrlHostEspaceCo(self) -> str:
        """
        Affecte le nom de l'url host de l'espace collaboratif trouvé dans le fichier de configuration au contexte.
        Si vide ou None donne un nom d'url par défaut.
        """
        url = PluginHelper.load_urlhost(self.projectDir).text
        if url == '' or url is None:
            url = 'https://espacecollaboratif.ign.fr'
        return url

    @staticmethod
    def IsLayerInMap(layerName) -> bool:
        """
        Recherche une couche dans le projet.

        :param layerName: le nom de la couche
        :type layerName: str

        :return: True, si la couche existe dans le projet, False sinon
        """
        for layer in QgsProject.instance().mapLayers().values():
            if layer.name() == layerName:
                return True
        return False

    @staticmethod
    def getInstance(QObject=None, QgsProject=None, bFlag=False):
        """
        :param QObject: classe fondamentale de Qt

        :param QgsProject: le projet en cours

        :param bFlag: indique si l'utilisateur a cliqué sur les boutons de connexion ou sur l'aide du plugin
        :type bFlag: bool

        :return: l'instance unique du Contexte.
        """
        # Si l'utilisateur a cliqué sur le bouton de connexion ou sur l'aide du plugin alors le projet doit être
        # marqué comme tel. Les fichiers de paramètres sont alors copiés dans le répertoire du projet utilisateur.
        if bFlag:
            flp = FlagProject()
            bResBoolEntry = flp.isBoolEntryInProject()
            if not bResBoolEntry:
                flp.setWriteBoolEntryInProject()
            bResCopyFiles = flp.AreFilesCopiedInProject()
            if not bResCopyFiles:
                flp.copyFilesToProject()

        if not Contexte.instance or (Contexte.instance.projectDir != QgsProject.instance().homePath() or
                                     ntpath.basename(QgsProject.instance().fileName()) not in [
                                         Contexte.instance.projectFileName + ".qgs",
                                         Contexte.instance.projectFileName + ".qgz"]):
            Contexte.instance = Contexte.__createInstance(QObject, QgsProject)
        return Contexte.instance

    @staticmethod
    def __createInstance(QObject, QgsProject):
        """
        Création de l'instance du contexte du projet.

        :param QObject: classe fondamentale de Qt
        :type QObject: QObject

        :param QgsProject: le projet en cours
        :type QgsProject: QgsProject

        :return: l'instance unique du projet ou None si problème d'instanciation
        """
        try:
            Contexte.instance = Contexte(QObject, QgsProject)
            Contexte.instance.logger.debug("Nouvelle instance de contexte créée")
        except Exception as e:
            return None
        return Contexte.instance

    def getConnexionEspaceCollaboratifWithKeycloak(self, bAutomaticConnection) -> bool:
        """
        Lance la connexion au service de l'espace collaboratif en utilisant les fonctionnalités d’authentification
        et d’autorisation de Keycloak.

        :param bAutomaticConnection: à True dans le cas d'une connexion obligatoire, False sinon
        :type bAutomaticConnection: bool

        :return: True si la connexion à l'espace collaboratif est établie, False sinon
        """
        if bAutomaticConnection is False:
            return True

        if self.__keycloakService is not None:
            self.__keycloakService.logout()
            self.__keycloakService = None

        self.logger.debug("getConnexionEspaceCollaboratifWithKeycloak")
        self.__tokenTimerStart = time.perf_counter()
        self.__keycloakService = KeycloakService(cst.KEYCLOAK_SERVER_URI, cst.KEYCLOAK_REALM_NAME,
                                                 cst.KEYCLOAK_CLIENT_ID,
                                                 proxies=self.__proxies)
        r = self.__keycloakService.get_authorization_code(["email", "profile", "openid", "roles"])
        r = self.__keycloakService.get_access_token(r["code"][0])
        self.__tokenAccess = r["access_token"]
        self.__tokenExpireIn = r["expires_in"]
        self.__tokenType = r["token_type"]
        return self.__connectToService()

    def __connectToService(self) -> bool:
        """
        Après la connexion avec Keycloak
         - recherche les groupes de l'utilisateur
         - propose à l'utilisateur le choix du groupe de travail à travers le dialogue "Paramètres de travail"
        En fonction de la réponse de l'utilisateur
         - clic sur Continuer
            - enregistrement dans le contexte du groupe avec ses caractéristiques
            - sauvegarde du groupe dans le xml de configuration
            - affiche les informations de connexion et de travail à l'utilisateur
         - clic sur le bouton Annuler → fermeture de la boite de dialogue

        :return: True si la connexion est établie et si l'utilisateur n'a pas annulé son choix, False sinon
        """
        xmlgroupeactif = PluginHelper.load_XmlTag(self.projectDir, PluginHelper.xml_GroupeActif, "Serveur").text
        if xmlgroupeactif is not None:
            self.__activeCommunityName = PluginHelper.load_XmlTag(self.projectDir, PluginHelper.xml_GroupeActif,
                                                                  "Serveur").text
            if self.__activeCommunityName is not None:
                self.logger.debug("Contexte.__activeCommunityName " + self.__activeCommunityName)
        try:
            # Recherche des communautés
            communities = CommunitiesMember(self.urlHostEspaceCo, self.__tokenType, self.__tokenAccess, self.__proxies)
            communities.extractCommunities()
            self.setCommunities(communities.getCommunities())
            # La liste des communautés à afficher dans la boite de choix des communautés
            self.setListNameIdFromAllUserCommunities(communities.getListNameIdFromAllUserCommunities())
            self.setUserNameCommunity(communities.getUserName())
            dlgSelectedCommunities = FormChoixGroupe(self)
            dlgSelectedCommunities.exec()
            # bouton Continuer (le choix du nouveau profil est validé)
            if not dlgSelectedCommunities.getCancel():
                # Le nouvel id et nom du groupe sont retournés dans un tuple idNameCommunity
                idNameCommunity = dlgSelectedCommunities.getIdAndNameFromSelectedCommunity()

                # On enregistre le choix de l'inclusion des signalements publiques
                self.setIncludePublicReports(dlgSelectedCommunities.getIncludePublicReports())

                # La communauté de l'utilisateur est stocké dans le contexte
                self.setUserCommunity(communities.getUserCommunity(idNameCommunity[1]))
                self.setActiveCommunityName(idNameCommunity[1])

                # Sauvegarde du groupe actif dans le xml du projet utilisateur
                PluginHelper.setXmlTagValue(self.projectDir, PluginHelper.xml_GroupeActif, idNameCommunity[1],
                                            PluginHelper.xml_Serveur)
                self.setActiveCommunityName(idNameCommunity[1])

                # Sauvegarde du login actif dans le xml du projet utilisateur
                PluginHelper.setXmlTagValue(self.projectDir, PluginHelper.xml_Login, self.getUserNameCommunity(),
                                            PluginHelper.xml_Serveur)

                # On enregistre le groupe comme groupe préféré pour la création de signalement
                # Si ce n'est pas le même qu'avant, on vide les thèmes préférés
                formPreferredGroup = PluginHelper.load_preferredGroup(self.projectDir).text
                if formPreferredGroup != idNameCommunity[1]:
                    # TODO Mélanie, il s'agit bien des themes utilisateur (ceux dans community)
                    #  et non activeThemes ou shared_themes ?
                    if self.getUserCommunity() is not None:
                        PluginHelper.save_preferredThemes(self.projectDir, self.getUserCommunity().getTheme())
                PluginHelper.setXmlTagValue(self.projectDir, PluginHelper.xml_GroupePrefere, idNameCommunity[1],
                                            PluginHelper.xml_Serveur)
            # Bouton Annuler
            elif dlgSelectedCommunities.getCancel():
                dlgSelectedCommunities.close()
                self.__connectionResult = False
                return self.__connectionResult
            # Les informations de connexion sont montrées à l'utilisateur
            self.__displayLoginInformationsOnScreen()
            self.__connectionResult = True
        except Exception as e:
            self.logger.error(format(e))
            self.client = None
            self.profil = None
            self.__connectionResult = False
            PluginHelper.showMessageBox(PluginHelper.notNoneValue(format(e)))
        return self.__connectionResult

    def __displayLoginInformationsOnScreen(self) -> None:
        """
        Affiche à l'écran et à destination de l'utilisateur les informations de connexion à l'espace collaboratif.
        """
        dlgInfo = FormInfo()
        # Modification du logo en fonction du groupe
        # TODO : si utilisateur sans groupe getUserCommunity est a None, il faut faire un test et changer le code
        # TODO faire une fonction __setDisplayLogo()
        # TODO sai1 sur la qualif par exemple
        if self.getUserCommunity() is None:
            message = "Contexte.__displayLoginInformationOnScreen : la récupération du profil utilisateur a échoué, " \
                      "veuillez contacter le support."
            self.logger.error(message)
            raise Exception(message)
        if self.getUserCommunity().getLogo() != "":
            requestLogo = QNetworkRequest(QUrl(self.getUserCommunity().getLogo()))
            blockingNetwork = QgsBlockingNetworkRequest()

            if blockingNetwork.get(requestLogo) == QgsBlockingNetworkRequest.ErrorCode.NoError:
                content = blockingNetwork.reply().content()  
                image = QImage()
                image.loadFromData(content)
                dlgInfo.logo.setPixmap(QtGui.QPixmap(image))

        elif self.getUserCommunity().getName() == cst.DEFAULTPROFILE:
            dlgInfo.logo.setPixmap(QtGui.QPixmap(str(resources_path('logo_IGN.png'))))
        dlgInfo.textInfo.setText(u"<b>Connexion réussie à l'Espace collaboratif</b>")
        dlgInfo.textInfo.append("<br/>Serveur : {}".format(self.urlHostEspaceCo))
        dlgInfo.textInfo.append("Login : {}".format(self.getUserNameCommunity()))
        dlgInfo.textInfo.append("Groupe : {}".format(self.getUserCommunity().getName()))
        zoneExtraction = PluginHelper.load_XmlTag(self.projectDir, PluginHelper.xml_Zone_extraction, PluginHelper.xml_Map).text
        if zoneExtraction == "" or zoneExtraction is None or len(
                self.QgsProject.instance().mapLayersByName(zoneExtraction)) == 0:
            dlgInfo.textInfo.append("Zone de travail : pas de zone définie")
            PluginHelper.setXmlTagValue(self.projectDir, PluginHelper.xml_Zone_extraction, "", PluginHelper.xml_Map)
        else:
            dlgInfo.textInfo.append("Zone de travail : {}".format(zoneExtraction))
        # TODO faut-il contrôler (mais de quelle manière ?) la zone de travail de l'utilisateur
        #  avec la variable emprises (FR, 38185, autre) de community qui autorise les droits de saisie
        #  sachant que nous n'avons pas pour l'instant l'emprise géographique stockée sur le serveur
        #  Faut-il indiquer l'emprise sur le serveur ? pour distinguer emprise serveur et zone de travail QGIS ?
        #  je l'ai ajouté dans le doute
        strEmprises = ''
        if len(self.getUserCommunity().getEmprises()) == 0:
            strEmprises = 'aucune,'
        else:
            for emprise in self.getUserCommunity().getEmprises():
                strEmprises += "{},".format(emprise)
        dlgInfo.textInfo.append("Emprise(s) serveur : {}".format(strEmprises[:-1]))
        dlgInfo.exec()

    def getTokenType(self):
        """
        :return: le type de jeton d'authentification à l'espace collaboratif
        """
        return self.__tokenType

    def getTokenAccess(self):
        """
        :return: le jeton d'authentification à l'espace collaboratif
        """
        return self.__tokenAccess

    def createTablesReportsAndSketchs(self) -> None:
        """
        Création des tables de signalements et de croquis dans la base SQLite du projet utilisateur.
        """
        for table in PluginHelper.reportSketchLayersName:
            SQLiteManager.emptyTable(table)
            SQLiteManager.deleteTable(table)
            if table == cst.nom_Calque_Signalement:
                SQLiteManager.createReportTable()
            elif table in PluginHelper.sketchLayers:
                SQLiteManager.createSketchTable(table, PluginHelper.sketchLayers[table])
        SQLiteManager.vacuumDatabase()

    def importWFS(self, layer) -> ():
        """
        Import des couches WFS sélectionnées dans la boite de dialogue "Charger les couches de mon groupe"
        dans le projet QGIS de l'utilisateur.

        :param layer: la couche à importer dans le projet
        :type layer: Layer

        :return: la nouvelle couche de type GuichetVectorLayer créée et un booléen indiquant si la colonne
                 'détruit' existe (couche BDUni)
        """
        # Création éventuelle de la table SQLite liée à la couche
        sqliteManager = SQLiteManager()

        # Si la table du nom de la couche existe,
        # elle est vidée, détruite et recréée
        SQLiteManager.emptyTable(layer.name())
        SQLiteManager.deleteTable(layer.name())
        bColumnDetruitExist = sqliteManager.createTableFromLayer(layer)

        # Création de la source de données pour la couche dans la carte liée à la table SQLite
        uri = self.getUriDatabaseSqlite()
        uri.setDataSource('', layer.name(), layer.geometryName)
        uri.setSrid(str(cst.EPSGCRS4326))
        geomDim = ""
        geomType = ""
        for attribute in layer.attributes:
            if attribute['name'] != layer.geometryName:
                continue
            geomDim = attribute['is3d']
            geomType = attribute['type']
        parameters = {'uri': uri.uri(), 'name': layer.name(), 'genre': 'spatialite', 'databasename': layer.databasename,
                      'sqliteManager': sqliteManager, 'idName': layer.idName,
                      'geometryName': layer.geometryName, 'geometryDimension': geomDim,
                      'geometryType': geomType}

        vlayer = GuichetVectorLayer(parameters)
        # vlayer = QgsVectorLayer(uri.uri(), layer.name, 'spatialite')
        vlayer.setCrs(QgsCoordinateReferenceSystem.fromEpsgId(cst.EPSGCRS4326))
        return vlayer, bColumnDetruitExist

    def __getWorkAreaWkt(self, targetSrid):
        workAreaName = PluginHelper.load_XmlTag(
            self.projectDir, PluginHelper.xml_Zone_extraction, PluginHelper.xml_Map).text
        layerFilter = self.getLayerByName(workAreaName) if workAreaName else None
        if layerFilter is None or layerFilter.featureCount() == 0:
            return None

        geometries = [feature.geometry() for feature in layerFilter.getFeatures()]
        filterGeometry = QgsGeometry.unaryUnion(geometries)
        targetCrs = QgsCoordinateReferenceSystem.fromEpsgId(targetSrid)
        if layerFilter.crs() != targetCrs:
            try:
                transformer = QgsCoordinateTransform(
                    layerFilter.crs(), targetCrs, self.QgsProject.instance())
                filterGeometry.transform(transformer)
            except Exception as e:
                self.logger.warning(
                    "Unable to transform work-area geometry (exception type=%s); skipping exact filtering.",
                    type(e).__name__)
                return None
        return filterGeometry.asWkt()

    def __getWfsDownloadParameters(self, layer, bbox, columnDetruitExists):
        headers = {'Authorization': '{} {}'.format(self.getTokenType(), self.getTokenAccess())}
        bboxString = None
        if bbox is not None:
            bboxString = bbox.boxToStringWithSrid(cst.EPSGCRS4326, layer.srid)
        return {
            'databasename': layer.databasename,
            'layerName': layer.name(),
            'sridLayer': layer.srid,
            'isBduni': layer.isBduni,
            'is3D': layer.is3d,
            'geometryName': layer.geometryName,
            'sridProject': cst.EPSGCRS4326,
            'bboxString': bboxString,
            'workAreaWkt': self.__getWorkAreaWkt(layer.srid) if bbox is not None else None,
            'detruit': columnDetruitExists,
            'numrec': "0",
            'urlHostEspaceCo': self.urlHostEspaceCo,
            'headers': headers,
            'proxies': self.__proxies,
            'databaseid': layer.databaseid,
            'tableid': layer.tableid,
            'databasePath': self.dbPath,
            'transformContext': self.QgsProject.instance().transformContext(),
        }

    def addGuichetLayersToMap(self, guichet_layers, bbox, nameGroup) -> None:
        """
        Ajoute au projet les couches sélectionnées par l'utilisateur au projet courant.
        Les couches WFS sont ajoutées dans un groupe QGIS préfixé "[ESPACE CO] nomCouche" et formatées (formatLayer)
        en récupérant les informations envoyées par le serveur. Ces couches sont de type GuichetVectorLayer qui dérive
        de QgsVectorLayer.
        Les couches WMS et WMS-R sont ajoutées à la suite des autres.

        NB : une Exception est envoyée si la récupération, l'import et la transformation des couches
        se sont mal passées.

        :param guichet_layers: liste des couches sélectionnées par l'utilisateur dans la boite
                               "Charger les couches de mon groupe"
        :type guichet_layers: list

        :param bbox: la boite englobante de la zone de travail utilisateur
        :type bbox: Box

        :param nameGroup: le nom du groupe utilisateur
        :type nameGroup: str
        """
        progress = DynamicProgressBar(len(guichet_layers) + 1, "{} : initialisation".format(cst.LOADINGTEXTPROGRESS))
        preparedWfsLayers = []
        try:
            endMessage = ''
            if len(guichet_layers) == 0:
                progress.close()
                return

            def show_import_summary(message):
                progress.close()
                self.mapCan.refresh()
                dlg = QDialog(self.iface.mainWindow())
                dlg.setWindowTitle(cst.IGNESPACECO)
                dlg.setMinimumWidth(450)
                layout = QVBoxLayout(dlg)
                text_edit = QTextEdit()
                text_edit.setReadOnly(True)
                text_edit.setPlainText(message)
                text_edit.setMaximumHeight(400)
                layout.addWidget(text_edit)
                btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
                btn_box.accepted.connect(dlg.accept)
                layout.addWidget(btn_box)
                dlg.exec()

            # Quelles sont les cartes chargées dans le projet QGIS courant
            maplayers = self.getAllMapLayers()
            root = self.QgsProject.instance().layerTreeRoot()

            # Le groupe existe-t-il dans le projet
            nodeGroup = None
            nodesGroup = root.findGroups()
            for ng in nodesGroup:
                # Si le groupe existe déjà, on sort
                tmp = ng.name().removeprefix(cst.ESPACECO)
                if tmp == nameGroup:
                    nodeGroup = ng
                    break

            # Si le groupe n'existe pas et que des couches doivent être chargées
            # alors il y a création du groupe dans le projet
            nbLayersWFS = 0
            for layer in guichet_layers:
                if layer.type == cst.WFS:
                    nbLayersWFS += 1
            if nodeGroup is None and nbLayersWFS != 0:
                newNode = QgsLayerTreeGroup(nameGroup)
                # Ajout d'un préfixe pour distinguer les groupes collaboratifs
                newNode.setName("{0}{1}".format(cst.ESPACECO, newNode.name()))
                root.insertChildNode(0, newNode)
                nodeGroup = root.findGroup("{0}{1}".format(cst.ESPACECO, nameGroup))

            # Destruction de toutes les couches existantes si ce n'est pas fait manuellement par l'utilisateur
            # sauf celui-ci a cliqué sur Non à la demande de destruction dans ce cas la fonction retourne False
            if not self.removeLayers(guichet_layers, maplayers):
                progress.close()
                return

            progress.setValue(1)
            i = 0
            for layer in guichet_layers:
                i += 1
                progress.updateMessage("{} : {}".format(cst.LOADINGTEXTPROGRESS, layer.name()))
                progress.setValue(i)
                '''
                Ajout des couches WFS sélectionnées dans "Mon guichet"
                '''
                if layer.type == cst.FEATURE_TYPE:
                    sourceLayer = self.importWFS(layer)
                    if not sourceLayer[0].isValid():
                        SQLiteManager.deleteTable(layer.name())
                        endMessage += "Layer {} failed to load !\n".format(layer.name())
                        continue
                    try:
                        downloadParameters = self.__getWfsDownloadParameters(
                            layer, bbox, sourceLayer[1])
                    except Exception:
                        SQLiteManager.deleteTable(layer.name())
                        raise
                    preparedWfsLayers.append((
                        layer,
                        sourceLayer[0],
                        sourceLayer[1],
                        downloadParameters))

                if layer.type == cst.GEOSERVICE:
                    '''
                    Ajout des couches WMTS selectionnées dans "Mon guichet"
                    '''
                    if layer.geoservice['type'] == cst.WMTS:
                        importWmts = importWMTS(self, layer)
                        titleLayer_uri = importWmts.getWtmsUrlParams(layer.geoservice['layers'])
                        if 'Exception' in titleLayer_uri[0]:
                            endMessage += "{0} : {1}\n\n".format(layer.name(), titleLayer_uri[1])
                            continue
                        rlayer = QgsRasterLayer(titleLayer_uri[1], titleLayer_uri[0], 'wms')
                        if not rlayer.isValid():
                            endMessage = "Layer {} failed to load !".format(rlayer.name())
                            continue

                        self.QgsProject.instance().addMapLayer(rlayer, False)
                        # Insertion à la fin avec -1
                        root.insertLayer(-1, rlayer)
                        tmp = "Couche {0} ajoutée à la carte.\n\n".format(rlayer.name())
                        self.logger.debug(tmp)
                        message = tmp
                        endMessage += message

                    '''
                    Ajout des couches WMS-R selectionnées dans "Mon guichet"
                    '''
                    if layer.geoservice['type'] == cst.WMS:
                        importWmsr = ImportWMSR(layer)
                        titleLayer_uri = importWmsr.getWmsrUrlParams()
                        rlayer = QgsRasterLayer(titleLayer_uri[1], titleLayer_uri[0], 'wms')
                        if not rlayer.isValid():
                            endMessage += "Layer {} failed to load !".format(rlayer.name())
                            continue

                        self.QgsProject.instance().addMapLayer(rlayer, False)
                        # Insertion à la fin avec -1
                        root.insertLayer(-1, rlayer)
                        self.logger.debug("Layer {} added to map".format(rlayer.name()))
                        message = "Couche {0} ajoutée à la carte.\n\n".format(rlayer.name())
                        print(message)
                        endMessage += message

                    '''
                    Ajout des couches WFS selectionnées dans "Mon guichet"
                    '''
                    if layer.geoservice.get('type', '').upper() == 'WFS' or layer.geoservice.get('type', '') == cst.WFS:
                        importWfs = ImportWFS(layer)
                        titleLayer_uri = importWfs.getWfsUri()
                        vlayer = QgsVectorLayer(titleLayer_uri[1], titleLayer_uri[0], 'WFS')
                        if not vlayer.isValid():
                            endMessage += "Layer {} failed to load !".format(vlayer.name())
                            continue

                        self.QgsProject.instance().addMapLayer(vlayer, False)
                        # Insertion à la fin avec -1
                        root.insertLayer(-1, vlayer)
                        self.logger.debug("Layer {} added to map".format(vlayer.name()))
                        message = "Couche {0} ajoutée à la carte.\n\n".format(vlayer.name())
                        endMessage += message
            if preparedWfsLayers:
                progress.setMaximum(100)
                progress.updateMessage("Téléchargement des couches WFS sélectionnées")
                workerLayers = [(layer, parameters) for layer, _source, _detruit, parameters
                                in preparedWfsLayers]

                def download_wfs_layers(task):
                    results = {}
                    failures = {}
                    layer_count = len(workerLayers)
                    for index, (layer, base_parameters) in enumerate(workerLayers):
                        if task.isCanceled():
                            raise RuntimeError("Layer download was cancelled.")
                        parameters = dict(base_parameters)
                        parameters['task'] = task
                        parameters['progressBase'] = index * 100.0 / layer_count
                        parameters['progressSpan'] = 100.0 / layer_count
                        try:
                            result = WfsGet(parameters).gcmsGet(True)
                            results[index] = result
                        except Exception as e:
                            if task.isCanceled():
                                raise
                            failures[index] = type(e).__name__
                        task.setProgress((index + 1) * 100.0 / layer_count)
                    return results, failures

                def wfs_download_finished(exception, result=None):
                    nonlocal endMessage
                    if exception or task.isCanceled() or result is None:
                        for layer, _source_layer, _has_detruit, _parameters in preparedWfsLayers:
                            try:
                                SQLiteManager.deleteTable(layer.name())
                            except Exception as cleanup_error:
                                self.logger.error(
                                    "Unable to clean failed WFS layer table (exception type=%s).",
                                    type(cleanup_error).__name__)
                        progress.close()
                        if exception and not task.isCanceled():
                            self.logger.error(
                                "WFS download task failed (exception type=%s).", type(exception).__name__)
                            self.iface.messageBar().pushMessage(
                                "Erreur",
                                "Le téléchargement des couches WFS a échoué.",
                                level=Qgis.MessageLevel.Critical,
                                duration=8)
                        return

                    download_results, failures = result
                    for index, (layer, source_layer, has_detruit, _parameters) in enumerate(
                            preparedWfsLayers):
                        if index in failures:
                            try:
                                SQLiteManager.deleteTable(layer.name())
                            except Exception as cleanup_error:
                                self.logger.error(
                                    "Unable to clean failed WFS layer table (exception type=%s).",
                                    type(cleanup_error).__name__)
                            self.logger.warning(
                                "Unable to download WFS layer '%s' (exception type=%s).",
                                layer.name(), failures[index])
                            endMessage += "Échec du téléchargement de la couche {}.\n".format(layer.name())
                            continue
                        try:
                            endMessage += self.getAndFormatLayer(
                                layer, source_layer, nodeGroup, bbox, has_detruit,
                                downloadResult=download_results[index])
                            endMessage += "\n"
                        except Exception as e:
                            try:
                                SQLiteManager.deleteTable(layer.name())
                            except Exception as cleanup_error:
                                self.logger.error(
                                    "Unable to clean failed WFS layer table (exception type=%s).",
                                    type(cleanup_error).__name__)
                            self.logger.error(
                                "Unable to add WFS layer (exception type=%s).", type(e).__name__)
                            endMessage += "Échec de l'ajout de la couche {}.\n".format(layer.name())
                    if failures:
                        self.iface.messageBar().pushMessage(
                            "Attention",
                            "Certaines couches WFS n'ont pas pu être téléchargées.",
                            level=Qgis.MessageLevel.Warning,
                            duration=8)
                    show_import_summary(endMessage)

                task = QgsTask.fromFunction(
                    "Téléchargement des couches WFS",
                    download_wfs_layers,
                    on_finished=wfs_download_finished)
                task.progressChanged.connect(progress.setTaskProgress)
                self.registerBackgroundTask(task)
                PluginHelper.setCursor()
                return

            show_import_summary(endMessage)

        except Exception as e:
            if progress is not None:
                progress.close()
            message = str(format(e))
            
            if message.find('getMaxNumrec') != -1:
                message = "Attention la table est peut-être vide de données " \
                          "ou n'existe pas. Veuillez contacter le gestionnaire de votre groupe. {}".format(str(e))
            
            self.logger.error("Geoservice import failed (exception type=%s).", type(e).__name__)
            
            self.iface.messageBar(). \
                pushMessage("Remarque",
                            str(e),
                            message,
                            level=Qgis.MessageLevel.Warning, duration=3)

    def hideColumn(self, layer, columnName) -> None:
        """
        Masquer un champ dans le formulaire d'attributs de QGIS pour une couche donnée en entrée.

        NB : fonction non utilisée (mais pourrait servir)

        :param layer: la couche dont on doit masquer le champ
        :type layer: QgsVectorLayer

        :param columnName: le nom du champ
        :type columnName: str
        """
        config = layer.attributeTableConfig()
        columns = config.columns()
        for column in columns:
            if column.name == columnName:
                column.hidden = True
                break
        config.setColumns(columns)
        layer.setAttributeTableConfig(config)

    def replaceSpecialCharacter(self, replaceTo) -> str:
        """
        Remplace une liste de caractères spéciaux par une chaine vide et la passe en minuscules.

        :param replaceTo: la chaine de caractères supposée contenir des caractères spéciaux.
        :type replaceTo: str

        :return: la chaine de caractères en minuscules sans caractères spéciaux
        """
        tmp = replaceTo.replace(' ', '')
        tmp = tmp.replace('-', '')
        tmp = tmp.replace('_', '')
        tmp = tmp.replace('+', '')
        tmp = tmp.replace('.', '')
        tmp = tmp.replace('(', '')
        tmp = tmp.replace(')', '')
        return tmp.lower()

    def removeLayers(self, guichet_layers, maplayers, bAskForConfirmation=True) -> bool:
        """
        Supprime les couches WFS et WMS présentent dans le projet en fonction de la sélection de l'utilisateur
        dans la boite "Charger les couches de mon groupe".

        :param guichet_layers: liste des couches sélectionnées par l'utilisateur dans la boite
                               "Charger les couches de mon groupe"
        :type guichet_layers: list

        :param maplayers: la liste des couches présentes dans le projet
        :type maplayers: dict

        :param bAskForConfirmation: à True s'il faut demander l'avis utilisateur, False sinon
        :type bAskForConfirmation: bool

        :return: True si la suppression a pu s'effectuer, False si l'utilisateur change d'avis
        """
      
        
        tmp = ''
        removeLayers = set()
        for gLayer in guichet_layers:
            noSpecialCharacterInLayerName = self.replaceSpecialCharacter(gLayer.name())
            # Cas particulier des couches WMTS
            nameLayers = self.replaceSpecialCharacter(gLayer.layers)
            
            # Pour les couches WMTS/WMS, récupérer le titre réel qui sera utilisé comme nom de couche
            actualWmtsTitle = None
            if gLayer.type == cst.GEOSERVICE:
                if gLayer.geoservice['type'] == cst.WMTS:
                    try:
                        importWmts = importWMTS(self, gLayer)
                        titleLayer_uri = importWmts.getWtmsUrlParams(gLayer.geoservice['layers'])
                        if 'Exception' not in titleLayer_uri[0]:
                            actualWmtsTitle = self.replaceSpecialCharacter(titleLayer_uri[0])
                    except Exception as e:
                        self.logger.debug("Error getting WMTS title for {}: {}".format(gLayer.name(), str(e)))
                elif gLayer.geoservice['type'] == cst.WMS:
                    try:
                        importWmsr = ImportWMSR(gLayer)
                        titleLayer_uri = importWmsr.getWmsrUrlParams()
                        actualWmtsTitle = self.replaceSpecialCharacter(titleLayer_uri[0])
                    except Exception as e:
                        self.logger.debug("Error getting WMS title for {}: {}".format(gLayer.name(), str(e)))
                elif gLayer.geoservice.get('type', '').upper() == 'WFS' or gLayer.geoservice.get('type', '') == cst.WFS:
                    try:
                        importWfs = ImportWFS(gLayer)
                        titleLayer_uri = importWfs.getWfsUri()
                        actualWmtsTitle = self.replaceSpecialCharacter(titleLayer_uri[0])
                    except Exception as e:
                        self.logger.debug("Error getting WFS title for {}: {}".format(gLayer.name(), str(e)))
            
            for k, v in maplayers.items():
                noSpecialCharacterInMapLayerName = self.replaceSpecialCharacter(v.name())
                if (noSpecialCharacterInLayerName == noSpecialCharacterInMapLayerName) or \
                        (nameLayers.find(noSpecialCharacterInMapLayerName) != -1) or \
                        (actualWmtsTitle is not None and actualWmtsTitle == noSpecialCharacterInMapLayerName):
                    removeLayers.add(v.name())
                    tmp += "{}, ".format(v.name())
        return self.removeLayersById(removeLayers, tmp, bAskForConfirmation)

    def removeLayersFromProject(self, guichet_layers, layersInTableOfTables, bAskForConfirmation=True):
        """
        À partir de la liste des couches présentent dans "guichet_layers", supprime les couches WFS (présentent
        dans la table des tables de la base SQLite du projet et pour le groupe préfixé "[ESPACE CO] ") et WMS
        présentent dans le projet.

        NB : si la couche n'est pas retrouvée dans la table des tables mais qu'elle existe dans le projet,
        alors, elle est supprimée

        :param guichet_layers: liste des couches sélectionnées par l'utilisateur dans la boite
                               "Charger les couches de mon groupe"
        :type guichet_layers: list

        :param layersInTableOfTables: la liste des couches présentes dans la table des tables
                                      dans la base SQLite du projet
        :type layersInTableOfTables: list

        :param bAskForConfirmation: à True s'il faut demander l'avis utilisateur, False sinon
        :type bAskForConfirmation: bool

        :return: True si la suppression a pu s'effectuer, False si l'utilisateur change d'avis
        """
        tmp = ''
        removeLayers = set()
        for layer in guichet_layers:
            # Dans ce cas précis, "maplayers" représente la liste des couches présentent dans la table des tables
            # même si "mapLayers" est vide, les couches peuvent encore exister dans le projet
            if layer.name() not in layersInTableOfTables or len(layersInTableOfTables) == 0:
                lay = self.getLayerByName(layer.name())
                if lay is not None:
                    # Vérifie si la couche appartient à un groupe ESPACECO ?
                    if lay.type() != Qgis.LayerType.Raster:
                        root = QgsProject.instance().layerTreeRoot()
                        nodesGroup = root.findGroups()
                        searchedGroup = None
                        for ng in nodesGroup:
                            if ng.name().find(cst.ESPACECO) != -1:
                                searchedGroup = ng
                                break
                        if searchedGroup is not None:
                            for child in searchedGroup.children():
                                # Vérifie si l'enfant est une couche et si c'est celle recherchée
                                if isinstance(child, QgsLayerTreeLayer) and child.layerId() == lay.id():
                                    print("{0} : {1}".format(layer.name(), len(list(lay.getFeatures()))))
                                    removeLayers.add((layer.name()))
                                    tmp += "{}, ".format(layer.name())
            else:
                removeLayers.add(layer.name())
                tmp += "{}, ".format(layer.name())
        return self.removeLayersById(removeLayers, tmp, bAskForConfirmation)

    def removeLayersById(self, removeLayers, tmp, bAskForConfirmation) -> bool:
        """
        Suppression de couche(s) dans un projet par leur identifiant QGIS.

        :param removeLayers: les liste des couches à supprimer
        :type removeLayers: set

        :param tmp: la liste des noms de couches à supprimer séparés par une virgule pour le texte du message
                    d'avertissement de suppression à l'utilisateur
        :type tmp: str

        :param bAskForConfirmation: à True s'il faut demander l'avis utilisateur, False sinon
        :type bAskForConfirmation: bool

        :return: True si la suppression a pu s'effectuer, False si l'utilisateur change d'avis
        """
        if len(removeLayers) == 0:
            return True

        if bAskForConfirmation:
            if len(removeLayers) == 1:
                message = "La couche [{}] existe déjà, elle va être supprimée.\nVoulez-vous continuer ?".format(
                    tmp[:-2])
            else:
                message = "Les couches [{}] existent déjà, elles vont être supprimées.\nVoulez-vous continuer ?"\
                    .format(tmp[:-2])
            reply = QMessageBox.question(self.iface.mainWindow(), cst.IGNESPACECO, message, QMessageBox.StandardButton.Yes,
                                         QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.No:
                return False

        layerIds = []
        for removeLayer in removeLayers:
            listLayers = self.QgsProject.instance().mapLayersByName(removeLayer)
            for lLayer in listLayers:
                layerIds.append(lLayer.id())
        if len(layerIds) >= 1:
            self.QgsProject.instance().removeMapLayers(layerIds)
        return True

    def getAndFormatLayer(
            self, layer, newVectorLayer, nodeGroup, bbox, bColumnDetruitExist, downloadResult=None) -> str:
        """
        - Utilise les données WFS téléchargées (ou lance une requête pour les appels synchrones historiques).
        - Stocke dans la table des tables de la base SQLite les données nécessaires à l'envoi de mises à jour
        vers le serveur.
        - Modification du formulaire d'attributs de la couche.
        - Modification de la symbologie de la couche pour se rapprocher au plus près de la représentation graphique
        du site espace collaboratif
        - Ajout de la couche au groupe préfixé "[ESPACE CO] Nom du groupe"

        :param layer: la couche brute issue de la sélection du groupe de l'utilisateur
        :type layer: Layer

        :param newVectorLayer: la nouvelle couche formatée à importer dans le projet
        :type newVectorLayer: GuichetVectorLayer

        :param nodeGroup: l'identifiant du noeud dans lequel est ajouté la couche en cours de traitement
        :type nodeGroup: QgsLayerTreeGroup

        :param bbox: boite englobante de la zone de travail utilisateur
        :type bbox: Box

        :param bColumnDetruitExist: indique si la colonne "detruit" existe dans la couche (BDUni uniquement)
        :type bColumnDetruitExist: bool

        :return: un message de fin de traitement
        """
        geometryName = layer.geometryName
        newVectorLayer.isBduni = layer.isBduni
        idNameForDatabase = layer.idName
        newVectorLayer.idNameForDatabase = idNameForDatabase
        newVectorLayer.geometryNameForDatabase = geometryName
        newVectorLayer.databasename = layer.databasename
        newVectorLayer.srid = layer.srid
        newVectorLayer.geometryDimensionForDatabase = layer.is3d
        newVectorLayer.geometryTypeForDatabase = layer.geometryType
        headers = {'Authorization': '{} {}'.format(self.getTokenType(), self.getTokenAccess())}
        # Remplissage de la table SQLite liée à la couche
        parameters = {'databasename': layer.databasename, 'layerName': layer.name(),
                      'sridLayer': layer.srid, 'role': layer.role, 'isBduni': layer.isBduni,
                      'is3D': layer.is3d, 'geometryName': geometryName, 'sridProject': cst.EPSGCRS4326,
                      'bbox': bbox, 'detruit': bColumnDetruitExist, 'numrec': "0",
                      'urlHostEspaceCo': self.urlHostEspaceCo, 'headers': headers,
                      'proxies': self.__proxies, 'databaseid': layer.databaseid, 'tableid': layer.tableid,
                      'context': self
                      }
        if downloadResult is None:
            wfsGet = WfsGet(parameters)
            maxNumrecMessage = wfsGet.gcmsGet(True)
        else:
            maxNumrecMessage = downloadResult

        # Colonne 'standard' en base (1 = non-BDUni, 0 = BDUni)
        valStandard = 0 if layer.isBduni else 1
        dim = 0
        if layer.is3d:
            dim = 1

        parametersForTableOfTables = {'layer': layer.name(), 'idName': idNameForDatabase, 'standard': valStandard,
                                      'database': layer.databasename, 'databaseid': layer.databaseid,
                                      'srid': layer.srid, 'geometryName': geometryName, 'geometryDimension': dim,
                                      'geometryType': layer.geometryType, 'numrec': maxNumrecMessage[0],
                                      'tableid': layer.tableid}
        SQLiteManager.InsertIntoTableOfTables(parametersForTableOfTables)

        # On stocke le srid de la layer pour pouvoir traiter le post
        newVectorLayer.srid = parameters['sridLayer']

        # Modification du formulaire d'attributs
        efffa = EditFormFieldFromAttributes(newVectorLayer, layer.attributes)
        # print("layer.attributes:\n{}".format(layer.attributes))
        efffa.readDataAndApplyConstraints()

        # Ajout du gestionnaire de contraintes pour la vue tabulaire
        tableConstraints = TableViewConstraints(newVectorLayer, layer.attributes)
        tableConstraints.connectSignals()
        # Stocker le gestionnaire pour éviter qu'il soit supprimé par le garbage collector
        newVectorLayer.tableConstraintsHandler = tableConstraints

        # Modification de la symbologie de la couche
        listOfValuesFromItemStyle = layer.getListOfValuesFromItemStyle()
        newVectorLayer.setModifySymbols(listOfValuesFromItemStyle)

        # Affichage des données en fonction de l'échelle
        newVectorLayer.setDisplayScale(layer.minzoom, layer.maxzoom)

        # Une couche en visualisation est non modifiable
        if layer.role == 'visu' or layer.role == 'ref':
            newVectorLayer.setReadOnly(True)

        # Ajout de la couche dans la carte
        self.QgsProject.instance().addMapLayer(newVectorLayer, False)
        nodeGroup.addLayer(newVectorLayer)
        self.guichetLayers.append(newVectorLayer)

        # On masque les champs de travail et champs internes
        fields = newVectorLayer.fields()
        for i in range(0, fields.count()):
            f = fields.field(i)
            if f.name() == cst.ID_SQLITE or f.name() == cst.FINGERPRINT:
                self.hideColumn(newVectorLayer, f.name())
                hidden_setup = QgsEditorWidgetSetup('Hidden', {})
                newVectorLayer.setEditorWidgetSetup(i, hidden_setup)

        self.logger.debug("Layer {} added to map".format(newVectorLayer.name()))
        message = "Couche {0} ajoutée à la carte.\n{1}\n".format(newVectorLayer.name(), maxNumrecMessage[1])
        print(message)
        return message

    def getAllMapLayers(self) -> {}:
        """
        Recherche l'ensemble des couches du projet utilisateur.

        :return: l'ensemble des couches chargées sous la forme {key: layer name, value: QgsMapLayer}
        """
        layers = self.QgsProject.instance().mapLayers()
        maplayers = {}
        for key in layers:
            layer = layers[key]
            maplayers[layer.name()] = layer
        return maplayers

    def getMapPolygonLayers(self) -> {}:
        """
        Recherche dans le projet les couches qui sont de type 'polygon' ou 'multipolygon'.

        :return: les couches trouvées sous la forme {key: layer id, value: layer name}
        """
        polylayers = {}
        layers = self.QgsProject.instance().mapLayers()
        for key in layers:
            layer = layers[key]
            layerType = type(layer)
            if layerType is not QgsVectorLayer:
                continue
            geometryType = layer.geometryType()
            if geometryType is not None and geometryType != 2:
                continue
            polylayers[layer.id()] = layer.name()
        return polylayers

    def getLayerByName(self, layName) -> Optional[QgsVectorLayer]:
        """
        Recherche dans le projet la couche donnée par son nom en paramètre.

        :param layName: le nom de la couche
        :type layName: str

        :return: la couche dont le nom correspond à celui donné en entrée, None sinon
        """
        for ml in QgsProject.instance().mapLayers().values():
            if ml.name() == layName:
                return ml
        return None

    def refreshLayers(self) -> None:
        """
        Rafraichissement à l'écran de l'ensemble des couches du projet.
        """
        for layer in self.mapCan.layers():
            layer.triggerRepaint()

    def countReportsByStatut(self, statut):
        """
        Compte le nombre de signalements ayant un statut donné en interrogeant directement la base SQLite.

        :param statut: le statut du signalement
        :type statut: str

        :return: le nombre de signalements dans la table 'Signalement' avec ce statut
        """
        # Utilise la méthode SQLite pour compter directement dans la base
        # plus rapide que de charger les features QGIS
        return SQLiteManager.countRowsFromTableWithCondition(
            cst.nom_Calque_Signalement,
            'Statut',
            statut
        )

    def asSelectedFeaturesInMap(self) -> bool:
        """
        Vérifie si la sélection comporte un ou plusieurs objets sans distinction de couches.

        :return: True si la sélection contient un ou plusieurs objets, False sinon
        """
        mapLayers = self.mapCan.layers()
        for layer in mapLayers:
            if type(layer) is QgsVectorLayer or type(layer) is GuichetVectorLayer:
                if len(layer.selectedFeatures()) > 0:
                    return True
        return False

    def makeSketchFromSelection(self) -> []:
        """
        Transformation en croquis du (ou des) objet(s) sélectionné(s) par l'utilisateur (peu importe la couche utilisée
        pour cette création).

        :return: la liste des croquis
        """
        # Chargement à partir du fichier de configuration des attributs de l'objet sélectionné.
        # Ces attributs deviendront les attributs du croquis.
        # attCroquis est un dictionnaire : key: nom calque, value: liste des attributs
        attCroquis = PluginHelper.load_attCroquis(self.projectDir)

        # La listes de croquis définitifs
        listCroquis = []
        mapLayers = self.mapCan.layers()
        # Recherche tous les objets sélectionnés sur la carte pour les transformer en croquis
        for lay in mapLayers:
            # Quelques vérifications d'usage
            if type(lay) is not QgsVectorLayer and type(lay) is not GuichetVectorLayer:
                continue
            if len(lay.selectedFeatures()) == 0:
                continue
            # Si le CRS de la couche n'est pas défini, on prévient l'utilisateur et on sort
            if not lay.sourceCrs().isValid():
                nom = lay.name()
                message = "La couche {0} ne peut pas être utilisée pour créer un signalement car son système " \
                          "de projection n'est pas défini. Veuillez le définir avant de créer " \
                          "un signalement.".format(nom)
                PluginHelper.showMessageBox(message)
                return []
            # Autant de croquis que d'objets sélectionnés qui peuvent être issus de différentes couches
            for f in lay.selectedFeatures():
                # la liste des croquis temporaires
                croquiss = []
                # le type du feature
                ftype = f.geometry().type()
                geom = f.geometry()
                isMultipart = geom.isMultipart()
                # if geom.isMultipart() => explode to single parts
                # Polygon
                if isMultipart and ftype == 2:
                    for poly in geom.asMultiPolygon():
                        croquiss.append(
                            self.makeSketch(QgsGeometry.fromPolygonXY(poly), ftype, lay.crs(), f[0]))
                # Line
                elif isMultipart and ftype == 1:
                    for line in geom.asMultiPolyline():
                        croquiss.append(
                            self.makeSketch(QgsGeometry.fromPolylineXY(line), ftype, lay.crs(), f[0]))
                # Point
                elif isMultipart and ftype == 0:
                    for pt in geom.asMultiPoint():
                        croquiss.append(
                            self.makeSketch(QgsGeometry.fromPointXY(pt), ftype, lay.crs(), f[0]))
                else:
                    croquiss.append(self.makeSketch(geom, ftype, lay.crs(), f[0]))

                # Transfert vers le croquis des éventuels attributs de l'objet sélectionné
                # Ajout du croquis temporaire vers la liste définitive
                for croquisTemp in croquiss:
                    if lay.name() in attCroquis:
                        for att in attCroquis[lay.name()]:
                            idx = lay.fields().lookupField(att)
                            attribut = SketchAttributes(att, f.attributes()[idx])
                            croquisTemp.addAttribut(attribut)
                    listCroquis.append(croquisTemp)

        return listCroquis

    def makeSketch(self, geom, ftype, layerCrs, fId) -> Optional[Sketch]:
        """
        Génère un croquis à partir d'une géométrie.
        Les coordonnées des points du croquis doivent être transformées dans le crs de l'espace collaboratif (4326).

        NB : une exception est envoyée vers le fichier de log, si problème dans la création du croquis.

        :param geom: la géométrie du futur croquis
        :type geom: QgsGeometry

        :param ftype: le type de l'objet géométrique
        :type ftype: QgsWkbTypes

        :param layerCrs: le système de coordonnées de référence du calque dont provient le feature
        :type layerCrs: QgsCoordinateReferenceSystem

        :param fId: l'id de l'objet géométrique (valeur du premier attribut du feature)
        :type fId: int

        :return: le croquis créé ou None si problème dans la création du croquis
        """
        newSketch = Sketch()
        geomPoints = []
        try:
            destCrs = QgsCoordinateReferenceSystem.fromEpsgId(cst.EPSGCRS4326)
            transformer = QgsCoordinateTransform(layerCrs, destCrs, self.QgsProject.instance())
            if ftype == 2:
                geomPoints = geom.asPolygon()
                if len(geomPoints) > 0:
                    geomPoints = geomPoints[0]  # les points du polygone
                else:
                    self.logger.debug(u"geomPoints problem " + str(fId))
                newSketch.type = newSketch.sketchType.Polygone
            elif ftype == 1:
                geomPoints = geom.asPolyline()
                newSketch.type = newSketch.sketchType.Ligne
            elif ftype == 0:
                geomPoints = [geom.asPoint()]
                newSketch.type = newSketch.sketchType.Point
            else:
                newSketch.type = newSketch.sketchType.Vide

            for pt in geomPoints:
                pt = transformer.transform(pt)
                newSketch.addPoint(Point(pt.x(), pt.y()))

        except Exception as e:
            self.logger.error(u"in makeCroquis:" + format(e))
            return None

        return newSketch

    def getUriDatabaseSqlite(self) -> QgsDataSourceUri:
        """
        Initialise la structure de connexion à la base SQLite.

        :return: la source de connexion
        """
        uri = QgsDataSourceUri(cst.EPSG4326)
        uri.setDatabase(SQLiteManager.getBaseSqlitePath())
        return uri
