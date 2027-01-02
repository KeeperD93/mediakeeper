# Changelog

<!--
Section [Unreleased] : on accumule ici les petites modifications au fil du temps.
Quand on décide de publier, on remplace `[Unreleased]` par `[x.y.z] - YYYY-MM-DD`
et on met à jour APP_VERSION dans backend/api/changelog.py ainsi que la version
de frontend/package.json (un test vérifie qu'elles concordent).
Cette section est volontairement sans date pour ne pas être affichée aux utilisateurs.
-->

## [Unreleased]

### Action
- Confidentialité — MediaKeeper enregistre maintenant qui a vu et ouvert une actualité, et avec quel smiley chacun y a réagi. Si le texte de confidentialité de l'installation a été modifié, l'y ajouter ; de même après avoir remis les réglages d'une sauvegarde plus ancienne.
- Actualités et sondages — les actualités terminées et les résultats de sondages déjà montrés redeviennent visibles pour les membres, même ceux arrivés depuis. Avant la mise à jour, supprimer ce qui ne doit plus être lu, comme un code ou un lien.

### Added
- Actualités — rien ne disait si une actualité était lue. Chaque ligne montre maintenant combien de membres l'ont vue et ouverte, et leurs réactions ; un clic donne les noms et les dates.
- Actualités — les membres peuvent réagir à une actualité avec un smiley. Un réglage permet de couper les réactions, actualité par actualité.
- Actualités — les actualités terminées étaient mêlées aux autres. Elles ont maintenant leur historique, sous celles en cours, avec leurs chiffres ; les membres peuvent aussi les relire, tant qu'elles ne sont pas supprimées.
- Sondages — un résultat montré aux membres disparaissait après quelques jours. Il reste maintenant dans leur page « Actualités et sondages », sans les noms ; un résultat jamais montré n'y est pas.
- Doublons — un fichier supprimé était perdu tout de suite. Il attend maintenant dans une corbeille, 30 jours ou le délai choisi, et peut être remis en place. La place n'est libérée qu'ensuite.
- Actualités — le texte était brut, sans gras ni titre. Il se met maintenant en forme comme un article d'aide (titres, tailles, couleurs, listes, liens), et un aperçu montre le résultat avant la publication.
- Actualités — le texte en cours d'écriture était perdu si la fenêtre se fermait. Il est maintenant gardé au fur et à mesure dans le navigateur, et revient à la réouverture avec un bouton pour repartir de zéro.
- Gestionnaire de médias — une nouvelle version de la page peut être essayée. Un bouton y mène, un autre ramène à l'ancienne, qui reste celle qui s'ouvre au départ.
- Nouveau Gestionnaire — chaque fichier a son nouveau nom en face de lui, déjà rempli et modifiable. La ligne dit si le nom est sûr ou à vérifier, et rien d'incertain n'est coché d'office.
- Nouveau Gestionnaire — le modèle des noms et les remplacements automatiques sont les mêmes pour tous les administrateurs, et s'appliquent à tous les noms proposés.
- Nouveau Gestionnaire — « Renommer et ranger » envoie chaque fichier dans le dossier de son titre, celui qui existe déjà ou un nouveau. Les dossiers sont montrés avant le moindre déplacement.
- Nouveau Gestionnaire — les médiathèques rangées par lettre, par année, par genre ou par collection gardent leur rangement. Un titre déjà là est retrouvé dans son sous-dossier, et un nouveau va à sa lettre ou à son année.
- Nouveau Gestionnaire — un titre qui n'a pas encore de dossier va à l'emplacement choisi pour son genre : série, animé, documentaire ou film. Ce choix est retenu pour les suivants, et se change au moment de ranger.
- Nouveau Gestionnaire — renommer, déplacer, extraire et supprimer peuvent s'annuler, tout de suite ou plus tard depuis « Derniers gestes ». Les sous-titres et les images suivent leur vidéo.
- Nouveau Gestionnaire — les sous-titres suivent leur vidéo même sous un autre nom, comme « French.srt » ou ceux d'un dossier « Subs ». Ils prennent le nom de la vidéo et gardent leur langue.
- Nouveau Gestionnaire — quand le disque d'un emplacement n'est plus branché, il ne reste que son dossier, vide. Rien n'y est envoyé : ces fichiers seraient cachés au retour du disque.
- Nouveau Gestionnaire — ce qui est supprimé ou remplacé attend dans la même corbeille que celle de Doublons, 30 jours ou le délai choisi. « Supprimer tout de suite » reste proposé.
- Nouveau Gestionnaire — deux dossiers peuvent s'ouvrir côte à côte. Les fichiers passent de l'un à l'autre à la souris, ou avec couper et coller.
- Nouveau Gestionnaire — quand un fichier existe déjà à l'arrivée, les deux sont comparés : image, langues, durée, taille et date. Aucun n'est remplacé sans l'avoir demandé.
- Nouveau Gestionnaire — quand plusieurs séries portent le même nom, celle que vous avez déjà est choisie. Si vous n'en avez aucune, ou plusieurs, le titre reste à vérifier.
- Nouveau Gestionnaire — un film en version longue, du réalisateur ou 3D garde cette mention à la fin de son nom.
- Nouveau Gestionnaire — une visite guidée présente la page la première fois, avec des bulles sur chaque partie. Un bouton en forme de point d'interrogation la relance.
- Nouveau Gestionnaire — la fiche d'un fichier montre son image, ses pistes audio et ses sous-titres, et passe au fichier suivant sans se refermer. Elle prévient quand un nom annonce plusieurs langues et que le fichier n'en contient qu'une.
- Nouveau Gestionnaire — ranger ou extraire laisse derrière des dossiers sans vidéo. La page propose ensuite de les supprimer, après avoir montré ce qu'ils contiennent encore.
- Nouveau Gestionnaire — certaines saisons, souvent d'animés, n'existent pas sur TMDB sous le même numéro. Le titre de l'épisode est alors cherché dans ses autres numérotations et reste à vérifier, sinon celui qui est déjà dans le nom est gardé.
- Nouveau Gestionnaire — avant de ranger, la page dit quels épisodes ou films vous avez déjà sous un autre nom, avec les deux tailles. Ces fichiers restent où ils sont, sauf si vous demandez à garder les deux.
- Nouveau Gestionnaire — Emby relit la médiathèque tout seul, une minute après le dernier geste, pour montrer les nouveaux noms et les nouvelles places. Un clic droit sur un emplacement le demande tout de suite.
- Nouveau Gestionnaire — « À changer seulement » ne montre que les fichiers dont le nom n'est pas encore bon, pour voir d'un coup d'œil ce qu'il reste à faire dans un dossier.
- Nouveau Gestionnaire — « Renommer les dossiers… » propose le nom de chaque dossier coché : le titre et l'année, ou la saison écrite comme les autres. Chaque nom se corrige avant d'être appliqué.
- Surveillance — rien ne prévenait quand un disque se remplissait. Un message part maintenant sur le salon Discord de surveillance, s'il est réglé, quand il reste moins de 2 Go pour les données ou pour les sauvegardes.
- Messages d'erreur — rien ne reliait une erreur vue à l'écran à sa ligne dans les Journaux. Quand l'erreur vient du serveur, une partie des messages porte maintenant une courte référence, la même que dans les Journaux.

### Changed
- Barre latérale — les icônes Discord, GitHub et Wiki ne se voyaient que sur l'écran de connexion. Elles sont maintenant aussi en bas de la barre, au-dessus de « À propos ».
- Connexion — l'icône du wiki ouvre maintenant le wiki de GitHub.
- Gestionnaire de médias — la langue des titres se choisissait dans chaque navigateur. Elle est maintenant la même pour tous les administrateurs.
- Administrateurs — la liste des administrateurs de la configuration du serveur s'applique maintenant aussi au portail. Un administrateur sans compte Emby y est déconnecté quand son nom en est retiré, comme il l'est du tableau de bord. Un compte relié à Emby garde le rôle qu'il a dans la page « Utilisateurs », où il se change.

### Fixed
- Statistiques — une série recréée par Emby pouvait recevoir les lectures d'une autre du même nom, et un seul épisode celles de tout un import. MediaKeeper compare maintenant leurs numéros quand il les connaît, et laisse un tel import de côté.
- Statistiques — une série ou un film recréé sous un nom traduit restait « introuvable ». MediaKeeper le retrouve maintenant par la durée de ses fichiers ; pour une série, si les épisodes vus suffisent à la reconnaître.
- Statistiques — une série recréée puis renommée par Emby gardait l'ancien nom dans l'historique. Celles dont MediaKeeper change le nom en les rattachant, à partir de cette version, suivent maintenant le nom d'Emby, si les épisodes vus suffisent à les reconnaître.
- Statistiques — la liste des titres recréés répétait le nom d'une série pour chacun de ses épisodes. Ils sont maintenant réunis, avec leur nombre et la raison.
- Doublons — une règle pouvait supprimer la seule version française d'un film. Chaque version montre maintenant ses langues, et la seule à en parler une n'est plus jamais supprimée par une règle.
- Doublons — la fenêtre de « Garder » écrivait « Garder ce fichier » au-dessus du nom du fichier supprimé. Elle nomme maintenant ce qui reste et ce qui part, avec le dossier, la définition et la taille, et prévient quand une langue disparaît.
- Doublons — un film vu par deux chemins, son disque et le groupe de disques, passait pour deux copies : en supprimer une supprimait le film. MediaKeeper vérifie maintenant que l'autre version est toujours là avant de supprimer pour de bon.
- Doublons — un fichier rangé sous deux titres pouvait être supprimé alors que l'autre titre n'avait que lui. Les règles le laissent maintenant en place.
- Doublons — un fichier supprimé n'apparaissait dans l'historique qu'après un rechargement. Il y est tout de suite.
- Doublons — une version longue et la version cinéma passaient pour des copies. Les règles n'y touchent plus quand le nom du fichier le dit.
- Doublons — une règle modifiée n'était pas enregistrée, et l'ancienne revenait au rechargement. Chaque changement est maintenant gardé, et les règles sont les mêmes pour tous les administrateurs.
- Doublons — entre deux versions qui suivaient la même règle, la première de la liste était gardée, même la moins bonne. Les règles suivantes départagent maintenant, puis la meilleure reste.
- Doublons — la règle « Codec préféré » ne comprenait ni « H265 » ni « x265 », les autres noms de HEVC : la version voulue pouvait être supprimée. Elle les comprend maintenant.
- Doublons — la règle « Résolution minimum » gardait toujours la plus haute définition, même suivie de « Garder le plus petit ». Elle veut maintenant dire « au moins » : la règle suivante choisit parmi les versions assez hautes, et si aucune ne l'est, la plus haute reste.
- Qualité d'image — un film au format large, sans ses bandes noires, était noté en dessous de sa vraie qualité : un film 4K s'affichait « 1080p ». Doublons, Statistiques et Santé médias lisent maintenant aussi la largeur de l'image.
- Actualités — quand la liste ne pouvait pas être lue, elle s'affichait vide. Elle le dit maintenant, et propose de réessayer.
- Actualités — au-delà de vingt actualités, une ancienne actualité épinglée revenait une seconde fois après « Charger plus ». Chacune ne s'affiche maintenant qu'une fois.
- Aide — dans l'éditeur d'un article, la même taille de texte ne pouvait pas être choisie deux fois de suite. Le menu suit maintenant le texte sélectionné.
- Aide — dans l'éditeur d'un article, une ligne commençant par une année, comme « 2027. Une belle année », devenait une liste et s'affichait « 1. Une belle année ». Elle reste maintenant telle quelle, comme « M. Dupont » collé en texte simple.
- Administration du portail — un clic à côté d'une fenêtre de saisie la fermait et effaçait le texte, par exemple celui d'une actualité. Elle se ferme maintenant par la croix, « Annuler » ou la touche Échap.
- Administration du portail — au clavier, après un enregistrement refusé, la touche Tab passait derrière la fenêtre, par exemple celle d'une actualité. Elle y reste maintenant.
- Tableau de bord — un membre qui avait seulement laissé Emby ouvert pouvait apparaître comme « regarde », en pause et sans titre, et compter dans les lectures en cours. Seules les vraies lectures sont maintenant affichées.
- Sauvegardes — après un long arrêt du serveur, la première sauvegarde réussie effaçait toutes les anciennes. Les trois dernières complètes restent maintenant toujours, et une case permet de ne pas les garder.
- Sauvegardes — sans dossier de sauvegarde, la page affichait « Échec du chargement », et créer une sauvegarde échouait sans dire pourquoi. Elle explique maintenant quoi ajouter à votre fichier docker-compose, et le Planificateur aussi.
- Sauvegardes — restaurer une archive abîmée affichait une erreur générale. Le message dit maintenant que l'archive est invalide, pour que vous en choisissiez une autre.
- Sauvegardes — « Importer & restaurer » remplaçait vos réglages dès le fichier choisi, et « Restaurer » ne disait pas quoi. Une fenêtre nomme maintenant la sauvegarde, ce qu'elle remplacera et ce qui ne changera pas, avant toute modification.
- Démarrage — avec un partage réseau ou une clé USB branché sur le dossier des sauvegardes ou des journaux, MediaKeeper pouvait refuser de démarrer. Il démarre maintenant, et le journal dit seulement s'il ne peut pas y écrire.
- Guide de restauration — il remplaçait la base sans en garder de copie. Il contrôle maintenant l'archive d'abord, dit combien de comptes elle contient, garde la base en place pour pouvoir revenir en arrière, et liste ce qui est à refaire ensuite.
- Guides de mise à jour et des incidents — après une mise à jour ratée, ils faisaient remettre une sauvegarde sans raison. Ils disent maintenant que remettre la version précédente suffit, car rien n'a été écrit dans la base.
- Sauvegardes — une sauvegarde faite avec les journaux, ou d'une grosse base, pouvait être refusée au moment de la remettre alors qu'elle était bonne. Elle est maintenant acceptée.
- Gestionnaire de médias — renommer retirait la virgule d'un titre, comme « Un jour, une nuit », et collait les mots autour d'une barre oblique. La virgule reste maintenant, et la barre devient une espace.
- Gestionnaire de médias — dans « Configuration », le format des noms, les règles de remplacement et les profils s'enregistraient sans changer aucun nom. Ils s'appliquent maintenant, et sont les mêmes pour tous les administrateurs.
- Gestionnaire de médias — « Saison 10 » était rangée avant « Saison 2 ». Les dossiers, les fichiers et les séries du Suivi se rangent maintenant dans l'ordre des nombres.
- Gestionnaire de médias — avec plusieurs saisons dans la liste, un épisode pouvait recevoir le nom d'un autre. Un nom va maintenant au fichier qui porte son numéro, dans le dossier de sa saison.
- Gestionnaire de médias — ouvrir « Saison 01 » faisait oublier la série choisie. Elle reste maintenant choisie, et la saison ouverte se sélectionne toute seule.
- Gestionnaire de médias — la recherche automatique coupait certains titres, comme « Independence Day », cherché « Ind ». Elle cherche maintenant le titre entier.
- Gestionnaire de médias — déplacer une quinzaine de fichiers d'un disque à un autre bloquait MediaKeeper pour tout le monde, jusqu'à la fin des copies. Tout le monde peut maintenant continuer à naviguer pendant ce temps.
- Gestionnaire de médias — la fiche d'un fichier vide ou abîmé s'ouvrait sans rien dedans. Elle dit maintenant qu'il n'a pas pu être lu.
- Gestionnaire de médias — une copie vers un autre disque partait sans regarder la place, et pouvait le remplir avant d'échouer. Elle est maintenant refusée tout de suite quand il n'y en a pas assez, et l'original ne bouge pas.
- Gestionnaire de médias — derrière un proxy qui coupe après une ou deux minutes, un long déplacement était annoncé comme un échec alors qu'il continuait. L'écran dit maintenant qu'il continue peut-être, et de vérifier la liste.
- Gestionnaire de médias — avec les fichiers de plusieurs dossiers affichés ensemble, en supprimer un ramenait à la liste des dossiers. Seule sa ligne disparaît maintenant, et la liste reste ouverte une fois triée, filtrée ou renommée.
- Gestionnaire de médias — un fichier dont TMDB n'a pas l'épisode, comme la seconde moitié d'un épisode double, pouvait recevoir le nom d'un autre. Il garde maintenant son numéro, et sa ligne dit « Absent de TMDB ».
- Gestionnaire de médias — les vidéos en .ts, .m2ts, .webm ou .mpg n'apparaissaient pas dans la liste. Elles y sont maintenant.
- Gestionnaire de médias — changer seulement les majuscules d'un nom pouvait être refusé, comme si un autre fichier le portait. Le changement se fait maintenant.
- Statistiques — relancer un import qui travaillait encore pouvait bloquer toute l'application pendant des minutes. Le second attend maintenant la fin du premier, puis dit que les lectures sont déjà là.
- Statistiques — depuis une page restée ouverte, « Fusionner » pouvait envoyer les lectures d'un membre vers un autre effacé entre-temps. C'est maintenant refusé.
- Listes de l'administration — deux administrateurs qui ajoutaient quelque chose au même moment (épisode ignoré, titre suivi, exclusion des statistiques) perdaient l'un des deux choix. Les deux sont maintenant gardés.
- Double clic — un message signalé, une alerte lue, un doublon ignoré ou un réglage enregistré pour la première fois pouvaient donner une erreur, ou compter deux fois. Le geste est maintenant pris une seule fois.
- Accueil du portail — un titre mis en avant deux fois passait deux fois dans la bannière. Il n'y est plus qu'une fois, et l'ajouter de nouveau après l'avoir désactivé le remet en avant.
- Bibliothèque — un seul film mal renseigné dans Emby (numéro TMDB ou année impossible, nom très long) arrêtait la mise à jour de toute la bibliothèque : plus rien ne passait « Disponible ». Il est maintenant laissé de côté, et les autres continuent.
- Grandes installations — chaque message du chat, demande ou sondage faisait recompter tous les trophées, et pouvait ralentir tout le portail. Seuls les trophées concernés sont maintenant vérifiés.
- Demandes — une demande approuvée depuis une page restée ouverte, ou par deux administrateurs au même moment, prévenait le membre deux fois, ou de deux choses contraires. Une seule décision compte maintenant, et le second administrateur est averti.
- Sous-titres — le même lot lancé deux fois au même moment téléchargeait tout en double et comptait deux fois sur le quota. Le second lancement est maintenant refusé, et un lot qui échoue au départ ne bloque plus les suivants.
- Suivi — un épisode s'affichait « ignoré » même quand le serveur ne l'avait pas enregistré. Il revient maintenant dans la liste, avec un message.
- Journaux — une valeur que la base de données ne peut pas enregistrer remplissait le journal d'une longue trace. Elle est maintenant refusée, avec une seule ligne.
- Planificateur — quand le serveur démarrait avec une mauvaise date, presque toutes les tâches automatiques s'arrêtaient jusqu'au redémarrage suivant. Chacune repart maintenant à son rythme habituel.
- Planificateur — une tâche qui ne répondait plus, par exemple sur un disque réseau figé, bloquait toutes les suivantes. Elle est maintenant arrêtée au bout d'une heure ou de six selon la tâche, et les autres reprennent.
- Utilisateurs — un accès arrivé à sa fin restait ouvert tant qu'une longue analyse de la bibliothèque tournait. Il se ferme maintenant sans attendre la fin de l'analyse.
- Planificateur — quand Emby était éteint ou refusait la clé de MediaKeeper, presque toutes les tâches s'affichaient comme réussies. La page dit maintenant pourquoi Emby est indisponible, et les tâches repartent toutes seules à son retour.
- Surveillance — une base de données coupée envoyait une quinzaine de messages, et une panne d'Emby n'était pas nommée. Chaque panne a maintenant un seul message, qui dit ce qui manque, puis un autre à son retour, même après un redémarrage.
- Bibliothèque — quand TMDB ne répondait plus, l'analyse attendait titre par titre, parfois plus d'une demi-heure, et les demandes ne passaient plus « Disponible ». Elle s'arrête maintenant après quelques essais, garde ce qui était connu et réessaie plus tard.
- Notifications Discord — les films et séries arrivés pendant une panne de Discord, ou à plus de trente d'un coup, n'étaient jamais annoncés. Ils attendent maintenant jusqu'à un jour et partent dès que Discord répond.
- Notifications Discord — rallumées après plusieurs semaines, elles annonçaient des dizaines de titres arrivés depuis longtemps. Seuls ceux de la dernière journée sont maintenant annoncés.
- Notifications Discord — un redémarrage pendant l'envoi des ajouts renvoyait ceux qui étaient déjà partis. L'envoi reprend maintenant où il s'était arrêté.
- Remontées — un signalement accepté juste avant un redémarrage pouvait disparaître sans avoir été envoyé. Il revient maintenant dans la liste à traiter.
- Affiches — quand TMDB répondait par une erreur, une affiche pouvait rester absente une semaine dans le navigateur, avec le cache d'images activé. Elle est maintenant redemandée dès la visite suivante.

## [1.0.0-rc.12] - 2026-12-31

### Changed
- Barre latérale — une nouvelle version de MediaKeeper passait inaperçue. Une carte animée l'annonce maintenant, jusqu'à l'ouverture de ses nouveautés.
- Changelog — toutes les lignes ont été réécrites pour plus de compréhension.

### Fixed
- Soirées ciné — l'annonce d'une soirée ouverte à tous partait aussi aux comptes désactivés ou supprimés. Seuls les comptes ouverts la reçoivent.
- Quoi de neuf aujourd'hui ? — un membre désactivé ou supprimé restait jusqu'à une heure sur le podium. Il en disparaît aussitôt.
- Statistiques — « titres laissés de côté » s'arrêtait à 50 et comptait les musiques de générique. Le nombre est maintenant juste, et une flèche montre que la liste s'ouvre.

## [1.0.0-rc.11] - 2026-12-28

### Action
- Avant la mise à jour — faire une sauvegarde complète. Cette version change beaucoup la base de données, et la sauvegarde permettra de revenir en arrière.
- Connexion — tout le monde doit se reconnecter une fois après la mise à jour.
- Portail — pour entrer sur le portail, un administrateur utilise son mot de passe MediaKeeper.
- Utilisateurs — lancer une fois « Synchroniser les ID Emby ». Si la fenêtre « Liens Emby à vérifier » s'ouvre, régler les comptes qu'elle montre.
- Portail — choisir le pays dans les paramètres du portail. Si le portail est en français, la France est déjà choisie.
- Trophées et XP — mettre le portail en maintenance, puis lancer une fois le recalcul complet : Configuration › Debug › Maintenance › Recalcul complet. Il applique les nouvelles règles à tout l'historique.
- Confidentialité — le texte de confidentialité de l'installation ne parle pas des sondages. Y ajouter que les réponses des membres sont enregistrées.
- Connexion — si `JWT_EXPIRE_MINUTES` avait été augmenté, remettre 60. Ce réglage ne compte plus que lorsque la case « Se souvenir de moi » est décochée.

### Added
- Actualités — des sondages peuvent être créés, avec des réponses à choisir ou à écrire, anonymes ou non. Leur durée se règle, et les résultats se suivent en direct.
- Actualités — une actualité peut avoir une image et être épinglée.
- Outils de debug — le recalcul complet refait les trophées et l'XP de tous les membres d'après leur historique. Il montre le résultat avant de l'appliquer, et s'annule pendant 30 jours.
- Outils de debug — un catalogue des trophées dit comment chacun se gagne, qui l'a déjà et où en est un membre.
- Bonus d'XP — un bonus peut ne compter que pour certaines bibliothèques, par exemple celle de Noël.
- Maintenance — les jours où le serveur était arrêté peuvent être déclarés. Ils ne cassent plus les jours d'affilée des membres.
- Notifications sur téléphone — un nouvel onglet les active pour tout le serveur et dit si elles fonctionnent.
- Notifications — les administrateurs sont prévenus d'une demande à valider, d'un nouveau problème, d'un message de chat signalé, d'un doublon ou d'un compte expiré. Les plus importantes arrivent aussi sur le téléphone.
- Notifications — un membre est prévenu quand son signalement est traité, et quand la maintenance est activée.
- Contenus adultes — un membre peut signaler un titre adulte. Un nouvel onglet permet de valider ou de refuser chaque signalement.
- Utilisateurs — la fiche d'un membre permet de le relier à un compte Emby, même si ce compte est déjà pris par un autre.
- Utilisateurs — un membre bloqué ou supprimé dans Emby est déconnecté du portail automatiquement.
- Fiche d'un titre — sur le portail, les administrateurs voient qui a regardé un titre, jusqu'où et combien de fois.
- Connexion — la case « Se souvenir de moi » garde connecté 90 jours après la dernière visite. Sans elle, la session dure une heure.
- Pays de l'installation — l'assistant devine le pays, qui peut être changé dans les paramètres du portail. L'âge conseillé et les plateformes de streaming en dépendent.
- Portail — s'il manque la clé TMDB ou le pays, la cloche et l'accueil du portail le signalent.
- Paramètres du portail — les titres qui n'ont aucun genre peuvent être cachés. C'est activé d'avance.
- Statistiques — quand un renommage oblige Emby à recréer un titre, ses anciennes lectures lui sont rendues.
- Statistiques — un outil répare les genres des épisodes déjà enregistrés.
- Sécurité — un bandeau prévient quand MediaKeeper est ouvert sans connexion chiffrée.
- Sécurité — le bouton « Purger » efface les tentatives de connexion de plus de 90 jours.
- Planificateur — de nouvelles tâches s'occupent des annonces, des rappels de soirée ciné, du résumé du jour et de l'XP des sondages.
- Instance de test — une installation déclarée comme instance de test (`MK_INSTANCE_ROLE`) n'agit plus d'elle-même sur Emby ni sur les membres.

### Changed
- Identité visuelle — MediaKeeper a un nouveau logo, une nouvelle bannière et de nouvelles icônes.
- XP de visionnage — un titre vu en entier rapporte 20 XP par heure. Avant, un film donnait 10 XP et un épisode 3, quelle que soit leur durée.
- XP du jour — la première visite de la journée rapporte 10 XP au lieu de 2, même sans se reconnecter.
- Statistiques — une journée compte dans les jours d'affilée dès 5 minutes regardées. La musique, les livres audio et la télévision en direct ne comptent pas.
- Trophées — toutes les règles et tous les textes ont été revus : un trophée se gagne maintenant exactement comme son texte le dit. Seul le recalcul complet peut en reprendre un.
- Trophées — les 100 % ne demandent plus les trophées impossibles, par exemple ceux des séries quand la bibliothèque n'en a aucune.
- Trophées secrets — ils s'affichaient tous « ??? ». Les membres voient maintenant leur nom et leur icône, mais pas la façon de les gagner.
- Outils de debug — donner ou retirer un trophée ou de l'XP dit d'abord ce que cela va changer.
- Portail — la fenêtre « Quoi de neuf aujourd'hui ? » est refaite : les actualités d'abord, puis ce qui concerne le membre.
- Quota de demandes automatique — il compte les jours où le membre est venu, même s'il ne s'est pas reconnecté.
- Contenus adultes — quand ils sont autorisés, seuls les membres qui ne les masquent pas peuvent les demander.
- Utilisateurs — un accès se ferme à l'heure exacte de sa date de fin. Avant, il restait ouvert jusqu'au passage suivant de la tâche planifiée.
- Sécurité — bloquer un nom ou une adresse ferme aussi les pages déjà ouvertes, en une minute environ.
- Maintenance — les membres voient la page d'attente en une minute environ, puis le portail revient tout seul.
- Déconnexion — se déconnecter ferme la connexion de cet appareil seulement. Les autres appareils restent connectés.
- Doublons — la recherche demande beaucoup moins de mémoire sur une grande bibliothèque.
- Réseau — les images gardées sur le disque ne dépassent plus 2 Go environ.
- Problèmes — le mot « ticket » est remplacé partout par « problème ».
- Changelog — la page est refaite : les actions à faire d'abord, puis les nouveautés par sujet, avec une recherche.

### Fixed
- Statistiques — importer un historique comptait deux fois les jours déjà enregistrés par MediaKeeper. L'import ajoute maintenant seulement les jours qui manquent.
- Statistiques — un import rangeait les lectures à la mauvaise heure, prenait de la musique pour un film et oubliait les genres. Tout cela est corrigé.
- Statistiques — la langue notée était la première du fichier, et non la langue écoutée. C'est maintenant la bonne, et seuls les sous-titres affichés comptent.
- Statistiques — un titre arrêté peu après le début pouvait être compté jusqu'à la fin. Seul le temps vraiment regardé compte.
- Statistiques — une bibliothèque renommée perdait ses anciennes lectures. Elle les garde.
- Statistiques — un épisode n'avait pas de genre. Il prend maintenant celui de sa série.
- Tableau de bord — un chiffre impossible à charger s'affichait « 0 ». C'est maintenant un tiret.
- Menu de gauche — les compteurs gardaient un vieux chiffre quand le serveur ne répondait pas. Ils s'effacent.
- Gestionnaire — déplacer, extraire ou réunir des fichiers pouvait en écraser d'autres sans prévenir. MediaKeeper demande maintenant l'accord avant de remplacer un fichier.
- Gestionnaire — remplacer un fichier supprimait l'ancien avant d'avoir le nouveau : une coupure pouvait le faire perdre. L'ancien ne part qu'une fois le nouveau en place.
- Gestionnaire — si la liste changeait pendant la confirmation, un autre fichier pouvait être supprimé à la place. Seuls les fichiers choisis sont touchés.
- Gestionnaire — appuyer sur Suppr pour retirer un nom proposé demandait aussi de supprimer le vrai fichier. Seul le nom est retiré.
- Gestionnaire — supprimer un raccourci effaçait le vrai contenu. Seul le raccourci est supprimé.
- Gestionnaire — un dossier illisible, ou plein de fichiers que MediaKeeper ne sait pas montrer, s'affichait « Dossier vide ». Il dit maintenant ce qu'il en est.
- Gestionnaire — « Organiser les dossiers » pouvait mélanger deux séries sous un même nom. Il refuse deux noms identiques, et demande avant de réunir deux dossiers.
- Gestionnaire — un onglet entier ou le dossier des sauvegardes pouvait être supprimé, déplacé ou renommé par erreur. C'est maintenant refusé.
- Gestionnaire — un échec s'affichait sous forme de code. Une phrase dit pourquoi, et la question de suppression compte les fichiers qui vont partir.
- Gestionnaire — « Générer les noms » prenait l'épisode 100 pour l'épisode 10. Il lit le numéro en entier, et marque d'un « ? » les noms dont il n'est pas sûr.
- Doublons — « Appliquer les règles » supprimait tout de suite, sans vérifier la version gardée. La liste des fichiers s'affiche d'abord, et la dernière version d'un titre n'est jamais supprimée.
- Doublons — des fichiers différents, comme deux épisodes ou les deux parties d'un film, pouvaient passer pour des doublons. Ils sont signalés, et les règles n'y touchent pas.
- Sous-titres — retirer plusieurs pistes d'un coup pouvait enlever la mauvaise. Seules les pistes choisies partent.
- Sous-titres — remplacer ou supprimer un fichier de sous-titres demande maintenant une confirmation.
- Sous-titres — le téléchargement automatique reprenait des sous-titres déjà présents dans certaines langues, comme le néerlandais ou le grec. Il les reconnaît.
- Sous-titres — au-delà de 50 nouveaux titres d'un coup, le téléchargement automatique oubliait les autres. Tout ce qui arrive est vérifié pendant une semaine.
- Sous-titres — les téléchargements échouaient quand Emby et MediaKeeper ne voyaient pas les dossiers au même endroit. Ils fonctionnent, et chaque échec dit sa raison.
- Sous-titres — la bibliothèque restait vide sur un très grand écran et affichait un mauvais nombre de pages. Les deux sont corrigés.
- Santé — une analyse coupée en route faisait oublier les problèmes déjà trouvés. Ils sont gardés, et la page dit que l'analyse n'est pas complète.
- Planificateur — une tâche arrêtée par un redémarrage restait « en cours » pour toujours. Elle peut être relancée.
- Planificateur — une tâche en échec attendait son prochain tour, parfois le lendemain. Elle réessaie après quelques minutes, et une panne qui dure n'envoie qu'une alerte.
- Planificateur — la page n'affichait pas l'avancement des tâches longues. La barre suit maintenant la tâche dès « Lancer ».
- Suivi — une coupure d'Emby ou de TMDB pendant une analyse vidait la liste. Les derniers résultats sont gardés.
- Suivi — la page gardait l'analyse lancée à la main, même vieille de plusieurs jours. Elle montre toujours la dernière.
- Suivi — les dates de sortie s'affichaient un jour trop tôt en Amérique. Elles sont justes partout.
- Suivi — un épisode annoncé par Emby sans fichier comptait comme présent, et un épisode sans date comme manquant. Les deux sont corrigés.
- Sauvegardes — avec « garder les N dernières », des sauvegardes de réglages seuls chassaient les sauvegardes complètes. Les deux sortes sont maintenant comptées à part.
- Utilisateurs — le filtre par étiquette ne trouvait personne si l'étiquette avait un accent, comme « Invité ». Il marche maintenant.
- Utilisateurs — importer des comptes Emby pouvait créer un membre en double. Un nom déjà pris est ignoré, et l'import va bien plus vite.
- Utilisateurs — un membre créé à la main ne gagnait ni XP ni trophées. Il en gagne dès qu'il se connecte avec son compte Emby.
- Utilisateurs — un accès terminé pouvait rester ouvert dans Emby, ou un accès prolongé se fermer quand même. La date de fin est maintenant respectée.
- Utilisateurs — l'historique d'XP notait le retrait demandé, même si le membre avait moins d'XP. Il note ce qui a vraiment été retiré.
- Connexion — un nom commençant par une majuscule accentuée, comme « Émile », ne pouvait pas se connecter. Il le peut.
- Connexion — un compte désactivé dans Emby affichait « Identifiants incorrects ». Le message dit que le compte est peut-être désactivé, et qui contacter.
- Mot de passe — un changement refusé ne disait pas pourquoi. Il dit quelle règle n'est pas respectée.
- Déconnexion — la page du compte précédent pouvait revenir avec le bouton « Retour » du navigateur. Ce n'est plus possible.
- Sécurité — la limite de demandes par visiteur ne protégeait presque plus aucune page. Elle s'applique de nouveau à tout le serveur.
- Confidentialité — un compte effacé à la demande d'un membre pouvait être enregistré de nouveau. Il ne revient plus.
- Mises à jour — après une mise à jour, la page pouvait garder l'ancienne version. À partir de la prochaine, la nouvelle s'affiche dès le premier chargement.
- Emby ou TMDB lents — une page qui attendait leur réponse faisait attendre tout le monde. Les autres pages répondent normalement.
- Portail et Discord — l'âge conseillé et les plateformes de streaming étaient toujours ceux de la France. Ce sont ceux du pays choisi.
- Portail — « Demandé par » et les événements montraient le nom de connexion d'un membre. Ils montrent son pseudo.
- Aide — un article fourni, une fois modifié, revenait en double après un redémarrage. Il ne revient plus.
- Actualités et bonus d'XP — quand un enregistrement échouait, rien ne le disait. Un message l'annonce, et la saisie est gardée.
- Apparence — la modifier effaçait les choix faits sur le portail. Ils sont gardés.
- Assistant d'installation — la langue choisie ne valait que pour l'administration : les membres recevaient un portail en français. Elle vaut maintenant pour tout le monde.
- Assistant d'installation — il ne disait pas que le portail reste vide sans clé TMDB. Il le dit.
- Recherche — « élite » ne trouvait pas « Élite ». Les majuscules ne gênent plus, quel que soit l'alphabet.
- Langue — des textes, des tailles de fichiers et des nombres restaient en français dans l'interface anglaise. Ils suivent la langue de l'application.
- Langue — un navigateur ni en français ni en anglais affichait MediaKeeper en français. Il l'affiche en anglais.
- Fenêtres — appuyer sur Échap pour annuler une confirmation fermait aussi la fenêtre ouverte derrière. Seule la confirmation se ferme.
- Fenêtres et menus — la page se lisait à travers. Le fond est de nouveau flou.
- Paramètres — une clé d'API collée avec une espace en trop passait le test, puis ne marchait pas. L'espace est retirée à l'enregistrement.
- Boutons « Copier » — sur une adresse sans https, ils ne copiaient rien et ne le disaient pas. Ils copient, ou annoncent l'échec.
- Journaux — des clés et des mots de passe pouvaient apparaître dans le détail d'une erreur. Ils sont masqués, comme dans le reste des journaux.

## [1.0.0-rc.10] - 2026-11-11

### Action
- Fuseau horaire — le choisir dans Paramètres › Général. Sans lui, les heures affichées restent décalées.
- Proxy inverse — si MediaKeeper est derrière un proxy inverse, refaire le réglage des proxys de confiance en suivant le guide de déploiement.
- Confidentialité — relire le texte de confidentialité de l'installation : il doit dire ce qui est gardé après la suppression d'un compte.

### Added
- Paramètres — le fuseau horaire de MediaKeeper peut être choisi. L'assistant d'installation le demande dès le début, avec la langue.
- Outils de debug — un outil retire les trophées gagnés à cause d'un mauvais fuseau horaire.

### Changed
- Classement du portail — seule l'activité des membres compte. L'XP des trophées et celle donnée par un administrateur n'y entrent plus.
- Tableau de bord — le widget du classement montre le niveau de chaque membre et ses trophées du mois.
- Statistiques — les jours, les heures et les records suivent le fuseau horaire choisi. Les jours d'affilée ne retombent plus à zéro chaque matin.
- Utilisateurs — un compte Emby gagne de l'XP et des trophées sans s'être jamais connecté au portail.
- Utilisateurs — un compte « Inactif » est maintenant « Jamais activé » ou « Désactivé », selon le cas.
- Utilisateurs — le bouton « Créer un administrateur » remplace « Créer un utilisateur ». Il donne un mot de passe provisoire.

### Fixed
- Statistiques — une lecture restée ouverte sur un appareil éteint comptait, et le temps vraiment regardé était un peu sous-estimé. Les deux sont corrigés.
- Connexion — les mots de passe faux d'un membre pouvaient compter pour un autre. Chaque nom a ses trois essais, remis à zéro après une connexion réussie.
- Connexion — le message dit maintenant pourquoi ça ne marche pas : temps d'attente, Emby injoignable ou compte inactif.
- Connexion — l'écran ne révèle plus rien sur un compte tant que le mot de passe n'est pas bon.
- Connexion — un membre au mot de passe provisoire pouvait déjà ouvrir le portail et le chat. Il doit d'abord en choisir un nouveau.
- Sécurité — derrière un proxy, un visiteur pouvait se faire passer pour une autre adresse. La fausse adresse est ignorée.
- Sécurité — « Débloquer » laissait parfois la personne bloquée. Son nom et son adresse sont maintenant libérés ensemble.
- Sécurité — un blocage posé à la main pouvait être remplacé par un blocage automatique plus court. Le vôtre est gardé.
- Sauvegardes — une restauration s'annonçait réussie sans rien remettre en place. Les réglages reviennent maintenant comme au jour de la sauvegarde.
- Sauvegardes — une sauvegarde dont les clés secrètes sont illisibles ne peut plus être restaurée par erreur : elle est refusée.
- Confidentialité — une personne effacée qui regardait encore Emby retrouvait un compte. Ce n'est plus le cas, et sa photo et son nom sont supprimés aussi.
- Utilisateurs — « Jamais connectés » listait des membres déjà venus, et la synchronisation Emby reliait des comptes locaux. Les deux sont corrigés.
- Démarrage — après un changement de l'utilisateur du conteneur (PUID), la clé de chiffrement et les images devenaient illisibles. Ce n'est plus le cas.
- Planificateur — un changement qui échouait n'affichait rien. La raison s'affiche, et la page se met à jour au retour sur l'onglet.
- Tableau de bord — le classement montrait des membres au profil privé. Ils n'y apparaissent plus.

## [1.0.0-rc.9] - 2026-10-23

### Added
- Mises à jour — la barre latérale signale quand une nouvelle version est disponible. Ce message peut être désactivé.
- Demandes — une demande déjà approuvée peut être refusée, avec un motif.
- Demandes — un titre marqué « Disponible » par erreur peut revenir en arrière. MediaKeeper demande aussi confirmation si le titre est introuvable dans Emby.
- Demandes — un interrupteur cache les demandes déjà disponibles dans la liste.

### Changed
- Statistiques — le temps de visionnage ne compte plus les pauses, les lecteurs oubliés ni la musique. Tout l'historique est recalculé.
- Demandes — une demande terminée est archivée au lieu d'être supprimée : les totaux restent justes.
- Demandes — la page est plus compacte sur téléphone.
- Sauvegardes — une sauvegarde manuelle contient la base de données sans avoir à cocher la case.

### Fixed
- Demandes — un titre arrivé dans Emby ne passait pas en « Disponible » si les notifications Discord étaient coupées. Il y passe dans tous les cas.
- Demandes — des affiches manquaient et la carte « Disponibles » affichait un mauvais total. Les deux sont corrigés.
- Demandes — un double clic n'envoie plus deux fois la même action, et un échec est maintenant signalé.
- Sauvegardes — restaurer depuis un fichier choisi sur l'ordinateur ne remettait rien en place. Les parties cochées sont restaurées, puis listées.
- Sauvegardes — une sauvegarde incomplète pouvait chasser une bonne. Elle est signalée, et les bonnes sont gardées.
- Sauvegardes — MediaKeeper se figeait pendant une sauvegarde. Il reste utilisable, et un échec est expliqué.
- Statistiques — « Top visionnage » ignorait la période choisie. Il la suit, et les titres « plus vus » sont classés par temps regardé.
- Remontées — les signalements d'un administrateur attendaient sa propre validation. Ils partent directement.
- Chat — un membre déconnecté de force recevait encore les messages. Tout s'arrête en 30 secondes au plus.
- Utilisateurs — forcer une déconnexion ou changer un mot de passe ne fermait pas toutes les sessions. Tous les autres appareils sont maintenant déconnectés.
- Confirmations — un double clic ou la touche Entrée pouvait valider sans le vouloir. Ce n'est plus possible.
- Erreurs — des codes techniques s'affichaient. Ce sont maintenant des phrases traduites.
- Téléphone — la page zoomait toute seule à l'ouverture d'un menu. Elle ne bouge plus.

## [1.0.0-rc.8] - 2026-10-11

### Changed
- Modération des remontées — elle s'ouvre directement depuis la fenêtre de signalement.
- Statistiques — la réparation des bibliothèques affiche un rapport : ce qui est réparé, ce qui ne l'est pas, et les erreurs.

### Fixed
- Sauvegardes — le nombre de sauvegardes à garder n'était pas respecté après une sauvegarde manuelle. Il l'est.
- Statistiques — certaines bibliothèques portaient un mauvais nom, et les vidéos d'introduction étaient comptées. Les deux sont corrigés.
- Interface — des listes, des calendriers et des barres de défilement restaient en blanc. Tout suit le thème sombre.
- Sécurité — des composants utilisés par MediaKeeper avaient des failles connues. Ils sont mis à jour.

## [1.0.0-rc.7] - 2026-07-07

### Added
- Remontées — un bug ou une idée peut être signalé, et part dans un salon Discord. Cela se règle dans les paramètres.
- Modération des remontées — les signalements des membres attendent l'accord d'un administrateur, qui peut les corriger, les valider ou les refuser.
- Planificateur — les signalements refusés sont effacés tout seuls après un délai réglable.

## [1.0.0-rc.6] - 2026-06-30

### Added
- Gestionnaire — l'ordre des onglets se change en les faisant glisser.

### Changed
- Utilisateurs — un membre sans pseudo est affiché sous un pseudo tiré au hasard, plus sous son nom de connexion.

### Fixed
- Gestionnaire — il ne s'ouvrait pas toujours sur le premier onglet. C'est corrigé.

## [1.0.0-rc.5] - 2026-06-30

### Added
- Utilisateurs — chaque membre peut avoir un quota de demandes, fixé à la main ou ajusté chaque nuit selon son activité.
- Utilisateurs — les permissions et les quotas de plusieurs membres peuvent être changés à la fois.
- Statistiques — la page Activité montre jusqu'où chaque titre a été regardé. Les membres se filtrent, et les colonnes s'élargissent.
- Portail — la langue par défaut des membres, les demandes de contenu adulte et un lien de don se règlent dans les paramètres.
- Chat — la durée pendant laquelle les messages sont gardés est réglable.
- Planificateur — une tâche relit la bibliothèque d'Emby pour savoir ce qui est disponible.
- Listes — les listes supprimées par les membres peuvent être vues et restaurées.
- Grandes listes — demandes, problèmes, utilisateurs et historiques se lisent page par page, sans tout charger d'un coup.

### Changed
- Interface — elle est environ 10 % plus compacte sur ordinateur, pour en montrer plus à la fois.
- Configuration — l'écran est réorganisé par sections, avec un seul bouton pour tout enregistrer.
- Statistiques — les lectures d'un même titre faites à la suite sont regroupées sur une seule ligne.
- Tableau de bord — les 30 prochaines sorties s'affichent au lieu de 20, et les épisodes du même jour sont regroupés.
- Mode maintenance — le message choisi s'affiche aussi sur la page de connexion. Seuls les administrateurs peuvent entrer.

### Fixed
- Langue — les titres, les résumés, les dates et les statuts restaient souvent en anglais, ou dans la langue du navigateur. Ils suivent la vôtre, notifications Discord comprises.
- Gestionnaire — renommer un dossier avec un nom vide faisait perdre des fichiers. C'est maintenant refusé.
- Gestionnaire — renommer un dossier principal pouvait le sortir des dossiers autorisés. Ce n'est plus possible.
- Gestionnaire — annuler un renommage de plusieurs fichiers s'arrêtait parfois au milieu. L'annulation va au bout, ou peut être relancée.
- Gestionnaire — les fichiers n'étaient pas alignés avec leurs nouveaux noms. Ils le sont.
- Statistiques — un film comptait dès son lancement, et une série à chaque épisode. Un film compte une fois vu, une série une fois par spectateur.
- Statistiques — des bibliothèques portaient le nom d'un sous-dossier. Elles portent leur vrai nom.
- Sauvegardes — le nombre de sauvegardes à garder ne s'appliquait pas aux sauvegardes automatiques. Il s'applique.
- Notifications Discord — l'adresse du salon ne s'enregistrait pas. Elle s'enregistre.
- Problèmes — le filtre par statut faisait planter la page. Il fonctionne.
- Avatars — la photo choisie par un membre ne s'affichait pas partout. Elle s'affiche.
- Sécurité — un administrateur pouvait se bloquer lui-même par erreur. C'est maintenant refusé.
- Sécurité — la longueur des clés secrètes se devinait à l'écran. Elle ne se voit plus.
- Erreurs réseau — une liste vide s'affichait quand le serveur ne répondait pas. Un message dit maintenant ce qui se passe.

## [1.0.0-rc.4] - 2026-05-30

### Added
- Assistant d'installation — il présente aussi le portail des membres.

### Changed
- Interface — le thème sombre est refait, avec des textes plus lisibles et les couleurs de MediaKeeper. Le choix de la couleur d'accent est retiré pour l'instant.
- Avatars — un anneau de couleur montre le niveau de chaque membre, du bronze au légendaire.
- Planificateur — les tâches sont rangées par catégories.
- Menu latéral — cliquer sur un module ouvre son sous-menu sans changer de page.

### Fixed
- Affiches — une page avec beaucoup d'affiches en laissait certaines vides. Elles se chargent toutes.
- Avatars — une photo changée dans Emby mettait jusqu'à 7 jours à apparaître. Elle apparaît en 5 minutes.
- Utilisateurs — le journal et l'historique d'XP montraient des noms de code. Ils montrent des phrases.
- Planificateur — le nom des tâches restait en anglais. Il est traduit.
- Soirées ciné — accepter une invitation annonçait à tort un conflit d'horaire. Ce message n'apparaît plus sans raison.
- Connexion — changer les majuscules d'un nom permettait d'essayer plus de mots de passe. Tous ces essais comptent ensemble.
- Sécurité — les dossiers de médias, les images et les adresses de notification sont mieux protégés contre les demandes trafiquées.

## [1.0.0-rc.3] - 2026-05-22

### Fixed
- Connexion — l'assistant cachait l'écran qui demande de changer le mot de passe. Cet écran s'affiche de nouveau.
- Assistant d'installation — l'étape des dossiers proposait des noms en anglais. Elle démarre vide, et peut être remplie plus tard.

## [1.0.0-rc.2] - 2026-05-22

### Added
- Mot de passe perdu — une commande (`scripts/reset_admin`) redonne l'accès à un administrateur.

### Fixed
- Connexion — se connecter à une installation toute neuve faisait planter MediaKeeper. C'est corrigé.
- Connexion — certaines erreurs s'affichaient en code illisible. Ce sont maintenant des phrases.
- Démarrage — quand MediaKeeper est utilisé sans https, le message au démarrage dit quel réglage changer (`COOKIE_SECURE=false`).

## [1.0.0-rc.1] - 2026-05-21

### Added
- Portail — un bouton oblige un membre à choisir un nouveau pseudo.
- Portail — le nombre minimum et maximum de places d'une soirée ciné est réglable.
- Tableau de bord — sur téléphone, l'ordre des cartes se choisit avec « Personnaliser ».
- Paramètres — MediaKeeper peut garder les images et les adresses déjà vues, pour charger les pages plus vite.

### Changed
- Tableau de bord — la disposition de départ est revue, avec 8 cartes et un bandeau plus court sur téléphone.
- Téléphone — les onglets, les statistiques, les notifications et les affiches sont mieux rangés sur un petit écran.
- Interface — les filtres, les interrupteurs et les listes ont la même apparence sur toutes les pages.
- Suivi — la barre de recherche, les filtres et l'export sont réunis au même endroit.

### Fixed
- Connexion — le nom devait être tapé avec les bonnes majuscules. Ce n'est plus nécessaire.
- Connexion — une session expirée affichait une erreur. MediaKeeper se reconnecte seul, ou explique quoi faire.
- Santé — la configuration ne s'enregistrait plus. Elle s'enregistre, avec un message de confirmation.
- Doublons — la page est plus rapide à ouvrir, et passer d'un onglet à l'autre ne la dérange plus.
- Tableau de bord — le bouton « Lecture » ouvrait une mauvaise adresse Emby. Il ouvre le bon titre.

## [0.9.9] - 2026-05-14

### Added
- Utilisateurs — chaque membre a une fiche complète : identité, accès, sécurité, activité, trophées, notes et historique.
- Utilisateurs — les droits de chacun se règlent un par un : chat, demandes, problèmes, listes.
- Utilisateurs — un accès peut avoir une date de fin, à prolonger en un clic. Le compte se désactive seul ce jour-là.
- Utilisateurs — les comptes Emby peuvent être importés, et d'autres créés à la main. Un membre supprimé peut être restauré.
- Utilisateurs — un administrateur peut envoyer un message à un membre et exporter toutes ses données.
- Demandes — la page est refaite, avec une recherche, des filtres et des actions sur plusieurs demandes à la fois.
- Demandes — les demandes disponibles peuvent quitter la liste toutes seules après quelques jours.
- Actualités — des actualités peuvent être publiées sur le portail, avec une date de début et de fin.
- Maintenance — le portail peut être fermé aux membres, avec un message personnalisé.
- Confidentialité — les membres peuvent lire la politique de confidentialité, télécharger leurs données et demander la suppression de leur compte. C'est désactivé au départ.
- Sauvegardes — une sauvegarde contient la base de données et la clé qui permet de la relire. Un guide explique comment la restaurer.
- Sécurité — les connexions, les jetons et les échanges avec les services extérieurs sont mieux protégés. Les mots de passe ne s'écrivent plus dans les journaux.
- Alertes — un message peut être envoyé quand un incident grave arrive : base de données, planificateur ou sauvegarde.
- Gestionnaire — des fichiers peuvent être sélectionnés en traçant un cadre à la souris.
- Gestionnaire — la recherche TMDB accepte une année, pour distinguer un film de son remake.
- Suivi — chaque épisode disponible montre ses langues audio.
- Accessibilité — MediaKeeper s'utilise mieux au clavier et avec un lecteur d'écran, et respecte le réglage « Réduire les animations ».
- Outils de debug — tous les trophées peuvent être revérifiés, et un trophée retiré à tout le monde.
- À propos — une nouvelle page présente MediaKeeper, ses outils et ses licences.

### Changed
- Portail — les problèmes et les listes se modèrent maintenant directement sur le portail.

### Fixed
- XP — une longue pause ou une bande-annonce rapportait de l'XP. Seul le temps vraiment regardé compte.
- Statistiques — un redémarrage créait de fausses lectures de plus de 24 heures. Il n'en crée plus.
- Utilisateurs — vider un champ, comme le prénom, ne l'effaçait pas. Il est effacé.
- Utilisateurs — supprimer un membre effaçait aussi ses messages. Ils restent, sans son nom.
- Notifications Discord — l'ajout d'une série entière, d'une saison ou d'un épisode a maintenant son propre message.
- Notifications — un long message était coupé. Il s'affiche en entier.
- Suivi — une même série pouvait apparaître deux fois dans les manquants. Elle n'apparaît qu'une fois.
- Planificateur — « Lancer maintenant » affichait une erreur sur certaines tâches. Elles se lancent.
- Trophées — « Marathonien Ultime » : un problème qui touchait son obtention a été résolu.
- Mises à jour — une mise à jour de la base de données pouvait échouer sans le dire. Elle va au bout, ou s'arrête proprement.
- Application — l'icône s'affichait mal sur Android. Elle est refaite.
- Tableau de bord — des textes et des chiffres dépassaient de leurs cartes dans une petite fenêtre. Ils tiennent.

## [0.9.8] - 2026-04-28

### Added
- Problèmes — un membre peut signaler un problème sur un film, une série, un épisode ou autre chose, et en discuter avec un administrateur.
- Demandes — une nouvelle page gère les demandes, avec des filtres, un tri et des statistiques de la semaine.
- Sécurité — un nouvel onglet montre les connexions et permet de bloquer un nom ou une adresse. Cinq mots de passe faux bloquent tout seuls.
- Sécurité — les clés d'Emby, de TMDB et d'OpenSubtitles sont chiffrées.
- Paramètres — un administrateur peut changer son mot de passe.
- Listes — les listes publiques des membres peuvent être modérées.
- Tableau de bord — de nouvelles cartes montrent les demandes à traiter et les prochains événements du portail.
- Téléphone — l'administration s'utilise sur un petit écran, avec une barre de navigation en bas.
- Gestionnaire — au moment de déplacer un fichier, MediaKeeper propose le bon dossier, ou d'en créer un.
- Gestionnaire — les mots à retirer d'un nom de fichier avant de chercher son titre sont réglables.

### Changed
- Gestionnaire — les fenêtres pour déplacer, organiser et renommer sont refaites, plus grandes et plus claires.
- Menu latéral — chaque module montre ses pages directement dans le menu.
- Notifications — ouvrir la cloche marque tout comme lu.
- Notifications Discord — plusieurs épisodes d'une même saison arrivent en un seul message.
- Adresses des pages — elles ont changé : les favoris du navigateur sont à refaire.

### Fixed
- Notifications Discord — le résumé, l'année ou l'affiche manquait souvent. MediaKeeper attend maintenant qu'Emby les ait.
- Notifications Discord — un délai réglé en secondes était compté en minutes. Il est respecté.
- Gestionnaire — un renommage échouait si la liste n'était plus à jour, ou si le titre finissait par « … ». Les deux sont corrigés.
- Gestionnaire — la sélection au cadre prenait les mauvais fichiers après un défilement. Elle prend les bons.
- Demandes — un titre arrivé dans Emby mettait longtemps à devenir disponible. Cela prend moins d'une minute.
- Téléphone — des titres et des boutons étaient coupés sur le tableau de bord, le suivi, les statistiques et les demandes. Ils tiennent à l'écran.
- Statistiques — des mots et des durées restaient en anglais. Ils sont traduits.

### Removed
- Thèmes — les thèmes clairs et colorés sont retirés pour l'instant. Seul le thème sombre reste.

## [0.9.7] - 2026-04-17

### Added
- Profil des membres — chacun choisit ses genres préférés et reçoit des idées selon ses goûts.
- Profil des membres — de nouvelles cartes montrent le plus long marathon, le mois record et les heures préférées.
- Trophées — sept trophées « Maîtres » et quatre trophées mythiques donnent un effet animé autour de la photo.
- Trophées — un membre peut en épingler cinq sur son profil et choisir le titre qu'il porte.
- Assistant d'installation — les dossiers se choisissent en les parcourant, sans taper leur chemin.
- Demandes — un message dit combien de demandes il reste dans le mois. Les administrateurs n'ont pas de limite.

### Changed
- Classement — il montre les 15 premiers du mois, avec des flèches pour les places gagnées ou perdues.
- Tableau de bord — le classement du mois remplace la liste des membres les plus actifs.
- Demandes — le vote est retiré : un titre ne peut être demandé qu'une fois.

### Fixed
- Demandes — le bouton « Demander » de la fiche d'un titre n'ouvrait pas la fenêtre de demande. Il l'ouvre.
- Demandes — un titre demandé n'affichait pas tout de suite « Demandé ». Il l'affiche.
- Reprendre la lecture — chaque épisode d'une série prenait une place. Une série n'apparaît plus qu'une fois.
- Profil des membres — « masquer le contenu adulte » et le titre choisi ne s'enregistraient pas. Ils s'enregistrent.
- Suivi — un épisode ignoré par l'administrateur était encore proposé à la demande. Il ne l'est plus.

## [0.9.6] - 2026-04-14

### Added
- Trophées — les membres peuvent en gagner plus de 150, et 29 trophées secrets de plus.
- Niveaux — regarder des titres rapporte de l'XP et fait monter de niveau, jusqu'au 50.
- Trophées — certains donnent un titre, affiché à côté du nom dans le classement.
- Profil des membres — il montre aussi la date d'inscription, le jour favori et les titres les plus revus.

### Fixed
- Statistiques — le temps de visionnage total restait à 0. Il est juste.
- Trophées secrets — certains ne se débloquaient jamais. Ils se débloquent.

## [0.9.5] - 2026-04-13

### Added
- Profil des membres — la page est refaite, avec les genres préférés, le jour favori et les trophées.
- Rangs — chaque membre a un rang, du bronze au légendaire, visible sur son profil.
- Classement — il affiche la photo et le titre de chaque membre.

### Changed
- Classement — il compte l'XP gagnée dans le mois, plus le nombre de lectures.

## [0.9.4] - 2026-04-05

### Added
- Sous-titres — le module est refait : la bibliothèque se parcourt, avec les sous-titres de chaque film et de chaque épisode.
- Sous-titres — ils se cherchent et se téléchargent depuis OpenSubtitles, un par un ou pour plusieurs titres à la fois.
- Sous-titres — ils peuvent se télécharger tout seuls pour chaque nouveau titre.
- Sous-titres — une piste audio ou des sous-titres peuvent être retirés d'un fichier.
- Sous-titres — un outil corrige les sous-titres décalés ou aux accents abîmés.
- Sous-titres — 28 langues sont reconnues, dont l'arabe, le chinois, le japonais et l'hindi.

### Changed
- Langue — toute l'interface est traduite en français et en anglais.

### Fixed
- Sous-titres — les sous-titres en images n'étaient pas comptés. Ils le sont.
- Sous-titres — la fenêtre d'un film ne s'ouvrait plus. Elle s'ouvre.
- Statistiques — l'onglet se rechargeait sans fin. Il se charge une fois.

## [0.9.3] - 2026-04-02

### Added
- Gestionnaire — les onglets se créent librement, et leur dossier se choisit en le parcourant.
- Gestionnaire — le clic droit, la sélection au cadre et la touche Retour arrière pour remonter d'un dossier fonctionnent dans la liste.
- Gestionnaire — une extraction peut être annulée depuis l'historique.
- Santé — les fichiers se filtrent par type.

### Changed
- Gestionnaire — le nettoyage des noms retire aussi ce qui est entre crochets ou parenthèses.
- Tableau de bord — les prochaines sorties gardent les épisodes des deux derniers jours.

### Fixed
- Suivi — les films et les séries suivis n'apparaissaient pas dans le calendrier. Ils y sont.
- Dates — les heures étaient décalées de deux heures. Elles sont justes.
- Santé — les filtres disparaissaient quand rien ne correspondait. Ils restent affichés.
- Planificateur — les tâches de plus d'une heure partaient à une heure imprévisible. Elles partent de minuit.

## [0.9.2] - 2026-03-31

### Added
- Statistiques — plusieurs lignes d'activité peuvent être supprimées à la fois.

### Changed
- Interface — le graphique des genres et les boutons d'export du suivi sont plus grands.

### Fixed
- Tableau de bord — la carte « Doublons » comptait aussi les doublons ignorés. Elle ne les compte plus.
- Statistiques — les titres exclus comptaient encore dans les statistiques des membres. Ils ne comptent plus.
- Statistiques — la fiche d'un membre s'ouvrait sous le menu. Elle s'ouvre devant.

## [0.9.1] - 2026-03-29

### Added
- Santé — une nouvelle page repère les fichiers en vieux format, de faible qualité ou sans sous-titres, et donne une note à la bibliothèque.
- Sous-titres — une nouvelle page permet d'en chercher et d'en télécharger depuis OpenSubtitles.
- Changelog — une page présente les nouveautés de chaque version.
- Notifications Discord — elles existent en français et en anglais.
- Statistiques — le nombre de jours affichés dans les graphiques est réglable.

### Changed
- Dates — elles s'affichent dans le fuseau horaire du navigateur.

### Fixed
- Tableau de bord — les prochaines sorties et le compteur du suivi tardaient à s'afficher. Ils sont là dès l'ouverture.
- Notifications Discord — le message d'essai n'était pas du bon type, et les affiches disparaissaient ensuite. Les deux sont corrigés.
- Statistiques — le graphique d'activité ignorait le nombre de jours choisi. Il le suit.

## [0.9.0] - 2026-03-15

### Added
- Sauvegardes — toute la configuration peut être sauvegardée, téléchargée et restaurée.
- Sauvegardes — elles peuvent se faire toutes seules, à l'heure choisie.

### Changed
- Assistant d'installation — il est entièrement refait.

## [0.8.0] - 2026-03-01

### Added
- Planificateur — toutes les tâches automatiques se gèrent depuis les paramètres.
- Assistant d'installation — il guide pas à pas la première configuration.

## [0.7.0] - 2026-02-15

### Added
- Apparence — onze thèmes au choix, avec des arrondis et un fond d'écran réglables.
- Paramètres — ils sont rangés en onglets.

## [0.6.0] - 2026-02-10

### Added
- Langue — MediaKeeper existe en français et en anglais. Il prend la langue du navigateur, et elle se change en haut de l'écran.

## [0.5.0] - 2026-02-01

### Added
- MediaKeeper — première version : tableau de bord, statistiques, doublons, journaux, suivi, notifications et paramètres.
- Tableau de bord — il montre les lectures en cours et six cartes à organiser librement.
