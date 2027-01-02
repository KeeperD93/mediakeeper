# Changelog Portal

<!--
Changelog destiné aux utilisateurs du Portal (partie publique).
Ne pas y mentionner les changements strictement admin / backoffice — ceux-ci
vont dans CHANGELOG_FR.md. Un changement qui touche les deux surfaces doit
apparaître dans les deux fichiers.

Section [Unreleased] : on accumule ici les modifications visibles côté viewer
au fil du temps. Quand on décide de publier, on remplace `[Unreleased]` par
`[x.y.z] - YYYY-MM-DD` et on met à jour PORTAL_VERSION dans
backend/api/portal_changelog.py.
Cette section est volontairement sans date pour ne pas être affichée aux
utilisateurs.
-->

## [Unreleased]

### Added
- Quoi de neuf aujourd'hui ? — un pouce permet maintenant de réagir à une actualité, et la flèche à sa gauche ouvre cinq autres smileys : un par membre, à changer ou à retirer. Les membres voient les nombres, les administrateurs voient aussi les noms.
- Actualités et sondages — une actualité terminée ne pouvait plus être relue. Une nouvelle page du menu de l'avatar les garde, avec les résultats de sondages déjà montrés aux membres, sans les noms.

### Changed
- Quoi de neuf aujourd'hui ? — les retours à la ligne d'une actualité ou d'un bonus d'XP pouvaient disparaître. Chaque texte s'affiche maintenant comme il a été écrit, et une actualité peut avoir des titres, des couleurs et des listes.
- Trophées — le détail d'« Explorateur » disait combien de bibliothèques manquaient, sans dire lesquelles. Il les nomme maintenant, et rappelle depuis quelle date les lectures comptent, comme les autres trophées de ce genre.
- Connexion — l'icône du wiki ouvre maintenant le wiki de GitHub.
- Messages d'erreur — quand une erreur vient du serveur, une partie des messages porte maintenant une courte référence. La donner à l'administrateur lui permet de retrouver ce qui s'est passé.

### Fixed
- Trophées — « Explorateur » demandait aussi les bibliothèques fermées au membre dans Emby, et ne pouvait alors jamais être gagné. Seules celles que le membre peut ouvrir comptent maintenant.
- Quoi de neuf aujourd'hui ? — dans la vue compacte, une longue actualité pouvait être coupée sans « Lire la suite » avec certains navigateurs. Le bouton est maintenant toujours là.
- Quoi de neuf aujourd'hui ? — une actualité terminée ou supprimée pouvait encore s'afficher pendant une heure. Elle n'est maintenant plus là à l'ouverture suivante.
- Quoi de neuf aujourd'hui ? — ouverte par une notification, la fenêtre pouvait laisser la marque « Nouveau » sur une actualité pourtant lue. La marque part maintenant à la fermeture, comme d'habitude.
- Affiches — au clavier, la fiche d'un titre ne s'ouvrait pas et les boutons restaient invisibles. La touche Entrée ouvre maintenant la fiche, et un contour blanc montre l'affiche choisie.
- Notifications — au clavier, après « Charger plus », la touche Tab sortait de la fenêtre. Elle mène maintenant à la première notification ajoutée.
- Accueil — un même titre pouvait passer deux fois dans la bannière. Il n'y est plus qu'une fois.
- Chat — si deux membres ouvraient le portail au même instant pour la toute première fois, le chat ne répondait plus à personne. Cela n'arrive plus, et un chat déjà dans cet état remarche.
- Chat — sur une grande installation, une discussion animée pouvait ralentir tout le portail. Ce n'est plus le cas.
- Accueil — la rangée « Top 20 » pouvait mettre plus d'une minute à venir quand TMDB ne répondait pas, et rester sans la durée de ses titres après un redémarrage. Elle arrive maintenant en quelques secondes, et sa liste n'est préparée qu'une fois pour tous.
- Notifications — une demande, un problème ou une soirée traités deux fois au même moment prévenaient deux fois, ou de deux choses contraires. Une seule décision compte maintenant.
- Soirées ciné — la dernière place pouvait être donnée à plusieurs membres qui l'acceptaient ensemble. Les suivants lisent maintenant « complet ».
- Affiches — quand le service qui les fournit répondait par une erreur, une affiche pouvait rester absente une semaine. Elle est maintenant redemandée dès la visite suivante.

## [1.0.0-rc.12] - 2026-12-31

### Added
- Trophées — le compteur de certains trophées, comme « Globe-Trotter », ne disait pas ce qui comptait déjà. Un clic dessus montre maintenant les langues, genres, décennies ou bibliothèques comptés, et combien il en manque.

### Changed
- Journal des nouveautés — toutes les lignes ont été réécrites pour plus de compréhension.

### Fixed
- Application — sur téléphone, elle pouvait s'ouvrir sur un écran blanc après une mise à jour. Elle affiche maintenant toujours la dernière version.
- Disponibilité — une série absente pouvait s'afficher « Partiellement disponible », avec un bouton qui ouvrait un film sans rapport. Un film et une série de même numéro au catalogue ne sont plus confondus.
- Demandes — quand un film était demandé, la série de même numéro au catalogue semblait l'être aussi, et ne pouvait plus être demandée. Chacun a maintenant son propre état.
- Rétrospective — elle montrait la langue d'origine des films, et non la langue écoutée. Les langues écoutées s'afficheront à partir de la rétrospective 2027.
- Notifications — l'activation pouvait échouer sans rien dire. L'écran montre ce qui se passe et explique d'où vient un échec.
- Notifications — deux appuis rapides sur « Activer » inscrivaient deux fois le même appareil. Il n'est inscrit qu'une fois.
- Demandes — une demande de plus de 14 saisons n'en montrait que 14. Elles sont maintenant toutes affichées, dans l'ordre.
- Fiche d'un titre — sans affiche, le texte de la bannière tenait dans une colonne étroite. Il prend maintenant toute la largeur.
- Profils et classement — quand le serveur ne répondait pas, un profil semblait introuvable et le classement vide. Une panne s'annonce maintenant comme telle, avec un bouton pour réessayer.

## [1.0.0-rc.11] - 2026-12-28

### Added
- Notifications — MediaKeeper prévient maintenant même quand le portail est fermé, sur téléphone ou ordinateur, si les notifications sont activées dans Paramètres › Notifications.
- Notifications — chaque membre choisit ce qui le prévient : demandes, listes, séries suivies, trophées, soirées ciné, sondages, sécurité du compte.
- Notifications — « Ne pas déranger » les coupe à certaines heures. Il est aussi possible de n'en recevoir qu'un résumé par jour.
- Notifications — sur un écran verrouillé, le titre d'une soirée publique ou d'un contenu adulte n'apparaît jamais.
- Notifications — elles s'arrêtent sur un appareil après une déconnexion, et reprennent à la reconnexion.
- Fiche d'une série — le bouton « Suivre » prévient quand de nouveaux épisodes arrivent dans la bibliothèque.
- Fiche d'un film à venir — « Me prévenir à la sortie » envoie une notification le jour de la sortie, puis une autre quand le film arrive dans la bibliothèque.
- Listes et calendrier — les séries suivies et les rappels de sortie s'y retrouvent.
- Rétrospective — l'année racontée en scènes animées : jours, mois, favoris, records et rival. Chacun est seul à voir la sienne, depuis le menu de son avatar.
- Sondages — les réponses se donnent dans « Quoi de neuf aujourd'hui ? », avec les votes en direct. Un sondage ouvert à tous rapporte 100 XP.
- Sondages — ce que les autres verront est annoncé avant de répondre. Dans un sondage anonyme, personne ne voit les noms.
- Première connexion — un assistant aide à choisir le pseudo, le profil et les notifications, et fait visiter le portail.
- Installer l'application — le menu de l'avatar propose d'installer MediaKeeper comme une application.
- Trophées — une fenêtre « Trophée débloqué ! » annonce chaque trophée gagné, sur n'importe quelle page.
- Trophées — « Citoyen modèle » récompense les réponses aux sondages ouverts à tous.
- Mon profil — « Reprendre la lecture » montre où chaque titre s'est arrêté, et à quel épisode.
- Mes listes — une liste collaborative dit qui a ajouté chaque titre. Son propriétaire peut retirer un participant, et chacun peut la quitter.
- Connexion — la case « Se souvenir de moi » garde la session ouverte 90 jours après la dernière visite. Avant, elle se fermait au bout d'une heure.
- Contenus adultes — un titre adulte peut être signalé depuis sa fiche. L'administrateur vérifie, puis la personne est prévenue de sa décision.
- Quoi de neuf aujourd'hui ? — un bonus d'XP en cours s'y affiche, avec sa date de fin et ce qu'il concerne.
- Aide — trois nouveaux articles expliquent les listes, les séries suivies et les sondages. Les articles existent aussi en anglais.

### Changed
- Connexion — chacun doit se reconnecter une fois après cette mise à jour.
- XP de visionnage — un titre vu en entier rapporte 20 XP par heure. Avant, un film donnait 10 XP et un épisode 3, quelle que soit leur durée.
- XP du jour — la première visite de la journée rapporte 10 XP au lieu de 2, même sans se reconnecter.
- Jours d'affilée — une journée compte dès 5 minutes regardées. La musique, les livres audio et la télévision en direct ne comptent pas.
- Jours d'affilée — un jour où le serveur était arrêté ne remet plus le compteur à zéro.
- Trophées — un titre doit être vu en entier pour compter. Avant, le lancer suffisait.
- Trophées — un titre retiré de la bibliothèque compte toujours pour ceux qui l'ont vu.
- Trophées — l'administrateur peut lancer un recalcul qui relit tout l'historique. Les trophées, leurs dates et les niveaux peuvent alors changer.
- Trophées secrets — ils s'affichaient tous « ??? ». Leur nom et leur icône sont maintenant visibles, mais pas la façon de les gagner.
- Trophée « Voyageur temporel » — il comptait les années, et quelques films d'années voisines suffisaient. Il faut maintenant de vraies décennies différentes.
- Trophées de langues — « Globe-Trotter » compte la langue écoutée, « Palette Mondiale » la langue d'origine des titres, et « Polyglotte » les sous-titres affichés.
- Trophée « Complétiste » — il faut voir toutes les saisons d'une série en entier. Il se gagne deux semaines après la sortie ou l'ajout du dernier épisode, et reste acquis si la série est supprimée.
- Trophée « Une Saison d'un Trait » — il faut voir toute une saison en 24 heures, 3 épisodes au moins, avec le même délai de deux semaines.
- Trophées — des paliers changent : 100 jours au lieu de 50 pour « Marathonien », 150 trophées au lieu de 200 pour « Collectionneur ». La mise à jour ne reprend aucun palier gagné.
- Trophée « Organisateur » — seules comptent les soirées qui ont vraiment eu lieu et où quelqu'un est venu.
- Trophée « Maître du Genre » — il faut cent titres différents d'un même genre. Revoir le même titre ne compte plus.
- Trophée « Bavard » — un message supprimé ne compte plus.
- Pseudos — un pseudo qui imite « Administrateur » ou celui d'un autre membre est refusé. Un ancien pseudo devenu interdit est à rechoisir à la prochaine visite.
- Pseudos — l'écran prévient quand le pseudo choisi est aussi le nom de connexion, car tout le monde le verra.
- Quoi de neuf aujourd'hui ? — la fenêtre est refaite : les actualités d'abord, puis les chiffres du membre et les nouveautés. Une version compacte existe aussi.
- Bouton en bas à droite — le « + » devient le logo de MediaKeeper, et son menu nomme chaque choix : chat, surprise, soirée ciné.
- Demandes — un nombre de demandes calculé automatiquement dépend maintenant des visites, et plus des connexions.
- Déconnexion — elle ferme seulement l'appareil utilisé. Les autres appareils restent connectés.
- Maintenance — la page d'attente s'ouvre toute seule, puis le portail revient tout seul.
- Soirées ciné — une soirée se prévoit au plus deux ans à l'avance.
- Journal des nouveautés — la page est refaite, avec des sujets, une recherche et une version à la fois.
- Identité visuelle — MediaKeeper a un nouveau logo, une nouvelle bannière et de nouvelles icônes.

### Fixed
- Accueil — la page sautait pendant qu'elle se chargeait. Chaque rangée garde maintenant sa place.
- Accueil — à chaque retour, tout se rechargeait. Les rangées déjà vues s'affichent tout de suite, puis se mettent à jour.
- Accueil — pendant une bande-annonce, le grand bandeau pouvait repartir au premier titre. Il reste sur le titre choisi.
- Accueil — « Oscars & primés » montrait des films de Noël. La rangée montre maintenant les films les mieux notés.
- Accueil — les plateformes de streaming étaient toujours celles de la France. Ce sont celles du pays du serveur.
- Surprise — les documentaires se mélangeaient aux films et aux séries. Ils ont leur propre choix, comme les films d'animation.
- Bandes-annonces — une vidéo refusée par YouTube bloquait le lecteur. La suivante se lance toute seule, et un message prévient si aucune ne marche.
- Titres et résumés — un membre français pouvait les lire en anglais, selon la langue d'Emby. Chacun les lit dans sa langue.
- Fiche d'un titre — l'âge conseillé et « Où le voir en streaming » étaient toujours ceux de la France. Ils suivent le pays du serveur.
- Fiche d'un titre — les dates de sortie s'affichaient un jour trop tôt en Amérique. Elles sont justes partout.
- Fiche d'un titre — des détails s'affichaient mal, comme « 2h8 » pour 2 h 08. Ils sont corrigés.
- Contenus adultes — « Masquer les contenus adultes » laissait passer des titres que le catalogue ne signale pas. Ils sont cachés partout, dans les listes aussi, et ne peuvent plus être demandés.
- Demandes — sur une très grande bibliothèque, un titre déjà là pouvait être dit absent. Toute la bibliothèque est maintenant lue.
- Demandes — « Demandé par » montrait le nom de connexion. C'est le pseudo, et rien du tout si le profil est privé.
- Mes listes — une liste rendue publique n'apparaissait pas dans l'onglet « Publiques ». Elle y est.
- Mes listes — une liste « Collaborative » refusait les titres des autres membres. Chacun peut en ajouter, et retirer les siens.
- Mes listes — une liste repassée en « Privée » restait chez ceux qui y participaient. Elle disparaît de chez eux.
- Trophées de genres — les séries ne comptaient pas. Elles comptent, dans les genres du profil aussi.
- Trophées — sur un compte Emby partagé, chacun pouvait gagner grâce aux lectures de l'autre. Chacun ne gagne plus que sur les siennes.
- Trophées — atteindre 100 % était impossible. Les trophées infaisables, par exemple ceux des séries quand la bibliothèque n'en a aucune, ne sont plus demandés.
- Trophées — « Maître des Spéciaux » et « Maître du Profil » étaient impossibles à gagner. Ils se gagnent.
- Trophées secrets — « Trick or Treat », « Esprit de Noël », « Valentine » et « Pâques » étaient impossibles à gagner : un problème qui touchait leur obtention a été résolu.
- Trophées secrets — une trentaine d'autres pouvaient se gagner ou se manquer à tort : un problème qui touchait leur obtention a été résolu.
- Trophée « Photogénique » — il pouvait se débloquer sans rien faire si le compte Emby avait déjà une photo. Il faut envoyer la sienne.
- Tous les trophées — les catégories restaient en anglais. Elles sont traduites, et la liste s'utilise au clavier.
- Jours d'affilée — un film fini après minuit ne comptait pas pour le nouveau jour. Il compte.
- Jours d'affilée — lancer un très long film puis éteindre l'appareil aussitôt pouvait valider la journée. Ce n'est plus le cas.
- Niveaux — sous 100 XP, certains écrans affichaient le niveau 0. C'est le niveau 1 partout.
- Barre d'XP — le profil et « Quoi de neuf aujourd'hui ? » n'affichaient pas les mêmes chiffres. Les deux comptent depuis le début du niveau.
- Mon profil — une série pouvait montrer l'affiche d'une autre, et « Le plus revu » oubliait les séries. Les deux sont corrigés.
- Mon profil — dans les dernières lectures, deux titres du même nom n'en faisaient qu'un. Chacun a sa carte.
- Mon profil — les jours de la semaine restaient en français. Ils suivent la langue choisie, comme les nombres.
- Paramètres — sur téléphone, le bouton « Enregistrer » était en partie caché. Il est visible, et n'apparaît que s'il y a quelque chose à enregistrer.
- Paramètres — une photo refusée affichait un message général. L'écran dit si elle est trop grande ou au mauvais format.
- Pseudos — deux membres pouvaient porter le même pseudo si l'un avait une majuscule accentuée. Un pseudo déjà pris est toujours refusé.
- Pseudos — un pseudo refusé ne disait pas pourquoi. La raison s'affiche.
- Soirées ciné — un invité retiré tombait sur une page blanche. Un message lui explique ce qui se passe.
- Soirées ciné — après six heures, le bouton « Film suivant » d'un marathon ne faisait plus rien. La salle reste ouverte six heures par film.
- Soirées ciné — quelqu'un qui entrait dans la salle pouvait mettre quinze secondes à apparaître sur son siège. Il en faut trois.
- Soirées ciné — une soirée publique commencée disparaissait du calendrier. Elle y reste, et il est encore possible de la rejoindre.
- Soirées ciné — une soirée complète pouvait accepter une personne de trop. Elle la refuse, et la prévient quand une place se libère.
- Chat — écrire « <3 » faisait disparaître la suite du message. Le texte est gardé en entier.
- Chat — signaler un modérateur le prévenait lui-même. L'alerte va aux autres membres de l'équipe.
- Problèmes et événements — quand l'un d'eux avait été supprimé, sa page restait bloquée sur « Chargement ». Un message le dit.
- Connexion — avec un compte désactivé dans Emby, l'écran disait « Identifiants incorrects ». Il dit que le compte est peut-être désactivé, et qui contacter.
- Connexion — le navigateur ne remplissait pas le nom et le mot de passe enregistrés. Il les remplit.
- Déconnexion — sur un appareil partagé, la personne suivante pouvait voir les recherches récentes ou les compteurs de la précédente. Chacun ne voit que les siens.
- Aide — des articles décrivaient des règles ou des boutons qui n'existent pas. Quatorze articles sont réécrits.
- Aide — des titres et des icônes en violet foncé ne se lisaient presque pas. Ils sont plus clairs.
- Données personnelles — le téléchargement échouait quand le nom de connexion était écrit en russe ou en japonais. Il fonctionne.
- Fenêtres — appuyer sur Échap pour annuler une confirmation fermait aussi la fenêtre ouverte derrière. Seule la confirmation se ferme.
- Fenêtres — la page se lisait à travers la cloche, le calendrier ou le chat. Le fond est de nouveau flou.
- Réduire les animations — des carrousels et des trophées bougeaient malgré ce réglage de l'appareil. Ils ne bougent plus.
- Boutons « Copier » — sur une adresse sans https, ils ne copiaient rien et ne le disaient pas. Ils copient, ou annoncent l'échec.
- Emby ou TMDB lents — une page qui attendait leur réponse faisait attendre tout le monde. Les autres pages répondent normalement.

### Removed
- Nouveautés après une mise à jour — cette fenêtre disparaît. Les nouveautés s'annoncent dans « Quoi de neuf aujourd'hui ? ».

## [1.0.0-rc.10] - 2026-11-11

### Added
- Classement — il s'affiche pour aujourd'hui, la semaine, le mois ou depuis toujours, aussi sur Mon profil.
- Classement du mois — chaque ligne montre le niveau du joueur et les trophées gagnés dans le mois.

### Changed
- Classement du mois — seule l'activité compte : visionnages, connexions et demandes. L'XP des trophées n'y entre plus.
- Classement — la page est plus simple, et un lien « Voir ma place » mène à sa propre ligne.
- Trophée « Compétiteur » — il se gagne une fois le mois terminé, s'il y a au moins deux joueurs.
- Trophée « Régulier » — la plus longue série de jours compte, et plus seulement celle en cours.
- Trophée « Fidèle » — un problème qui touchait son obtention a été résolu.
- XP et trophées — ils se gagnent dès la première lecture sur Emby, même avant de venir sur le portail.
- Heure — le classement, les trophées et le profil suivent le fuseau horaire du serveur.
- Profil privé — les autres voient une page « Ce profil est privé », sans pseudo ni photo.

### Fixed
- Temps de visionnage — des lectures coupées comptaient. Seul le temps vraiment regardé compte.
- Connexion — chaque nom a trois vrais essais, remis à zéro après une connexion réussie. L'écran dit combien de temps attendre.
- Classement — un profil privé y apparaissait encore. Il n'y est plus.
- Mon profil — les lectures étaient retrouvées par le pseudo, et pouvaient se mélanger à celles d'un autre membre. Elles suivent le compte Emby.
- XP — l'XP pouvait se perdre quand deux gains arrivaient en même temps. Elle est toujours comptée.
- Mes listes — leur ordre changeait tout seul, et créer une liste affichait parfois une erreur à tort. Les deux sont corrigés.
- Soirées ciné — le nombre de places restantes ne s'affichait pas. Il s'affiche.
- Première connexion — plusieurs fenêtres s'ouvraient à la suite après le choix du pseudo. Ce n'est plus le cas.
- Données personnelles — le fichier à télécharger contient aussi les connexions et les informations du compte.
- Suppression du compte — la fenêtre dit maintenant ce qui est gardé après la suppression.
- Téléphone et tablette — le classement et la barre du haut débordaient de l'écran. Ils tiennent.

## [1.0.0-rc.9] - 2026-10-23

### Added
- Accueil — un bouton « Lecture » apparaît sur les grands bandeaux quand le titre est déjà dans Emby.
- Notifications — quand une demande est refusée, la cloche le dit, avec le motif.

### Changed
- Téléphone — la page des listes est plus compacte.

### Fixed
- Accueil — le grand bandeau proposait « Demander » pour un titre déjà dans Emby. Il ne le propose plus.
- Mon profil — les pauses gonflaient le temps de visionnage. Il est maintenant réaliste.
- Demandes — une demande passe toute seule en « Disponible » dès que le titre arrive.
- Demandes — une saison manquante, un titre refusé ou un titre qui n'est plus dans Emby peuvent être redemandés.
- Demandes — un envoi raté affichait un code technique. C'est maintenant une phrase claire.
- Problèmes — si l'envoi échoue, le texte est gardé et un message explique pourquoi.
- Mes listes — un double clic pouvait créer deux fois la même liste. Une seule est créée.
- Chat — des messages se perdaient avec plusieurs onglets ou appareils. Ils arrivent partout.
- Chat — le nombre de messages non lus était faux. Il ne compte que ceux qui n'ont pas été vus.
- Trophée « Ambassadeur » — il compte toutes les demandes devenues disponibles, même archivées.
- Confirmations — un double clic ou la touche Entrée pouvait valider sans le vouloir. Ce n'est plus possible.
- Téléphone — la page zoomait toute seule à l'ouverture d'un menu. Elle ne bouge plus.

## [1.0.0-rc.8] - 2026-10-11

### Fixed
- Interface — des listes, des calendriers et des barres de défilement restaient en blanc. Tout suit le thème sombre.
- Crédits — la page affichait une mauvaise version. Elle affiche la bonne.

## [1.0.0-rc.7] - 2026-07-07

### Added
- Signaler — le menu de l'avatar permet de signaler un bug ou de proposer une idée, si l'administrateur l'autorise.

## [1.0.0-rc.6] - 2026-06-30

### Changed
- Pseudos — un membre sans pseudo apparaît sous un pseudo tiré au hasard, comme « Renard-Bleu-42 ». Avant, son nom Emby était visible.
- Pseudos — la fenêtre de première connexion propose ce pseudo, à garder ou à changer.

## [1.0.0-rc.5] - 2026-06-30

### Added
- Affiches — la durée et la note du titre s'affichent au passage de la souris. Sur téléphone, le titre et la note sont écrits dessous.
- Langue — « Par défaut » suit la langue choisie par l'administrateur.
- Grandes listes — problèmes, listes et notifications se lisent page par page, ou avec « Charger plus ».
- Soutien — un cœur en haut de l'écran ouvre le lien de don du serveur, s'il y en a un.

### Changed
- Notifications — celles de plus de six mois sont effacées toutes seules.
- Notifications — elles sont marquées lues à la fermeture de la cloche, et non à son ouverture.
- Quoi de neuf aujourd'hui ? — les nouveautés restent affichées jusqu'à la prochaine visite.
- Avatars — au niveau 50, l'anneau devient un arc-en-ciel animé.
- Contenus adultes — le réglage pour les masquer est rangé dans les préférences, sous les genres.

### Fixed
- Langue — beaucoup de titres, de résumés et de dates restaient en anglais ou dans la langue du navigateur. Ils suivent la langue choisie.
- Contenus adultes — le réglage pour les masquer n'agissait pas partout. Il s'applique aux listes, à la recherche et aux idées de titres.
- Demandes — un titre adulte ne peut être demandé que si l'administrateur l'autorise.
- Demandes — demander un film en un clic n'affichait rien. Un message dit si la demande est acceptée ou refusée.
- Accueil — un titre déjà demandé s'affiche maintenant « En attente » sur le grand bandeau.
- Reprendre la lecture — la rangée montre seulement les titres en cours.
- Confidentialité — un profil privé pouvait être invité à une soirée, et un nom de connexion apparaissait dans l'historique des listes. Les deux sont corrigés.
- Salle de cinéma — changer d'onglet faisait perdre son siège. Le siège est gardé.
- Salle de cinéma — les derniers arrivés n'apparaissaient pas sans recharger la page. Ils apparaissent.
- Salle de cinéma — le compte à rebours et l'introduction n'étaient pas synchronisés. Ils le sont.
- Bandes-annonces — si une vidéo est bloquée dans un pays, un bouton en propose une autre.
- Maintenance — une partie du portail restait accessible. Seule la page d'attente s'affiche.
- Avatars — la photo choisie par un membre ne s'affichait pas partout. Elle s'affiche.
- Quoi de neuf aujourd'hui ? — au niveau maximum, un niveau 51 s'affichait. Il a disparu.
- Erreurs réseau — une liste vide s'affichait quand le serveur ne répondait pas. Un message dit ce qui se passe.

## [1.0.0-rc.4] - 2026-05-30

### Changed
- Avatars — un anneau de couleur montre le niveau de chacun, du bronze au légendaire.

### Fixed
- Affiches — certaines restaient vides au premier chargement. Elles se chargent toutes.
- Affiches — l'indication « Disponible » clignotait, ou manquait pendant un défilement rapide. Elle reste affichée.
- Événements — le bandeau qui défile devient fixe si l'appareil réduit les animations.

## [1.0.0-rc.3] - 2026-05-22

## [1.0.0-rc.2] - 2026-05-22

## [1.0.0-rc.1] - 2026-05-21

### Added
- Salle de cinéma — elle s'utilise sur téléphone, avec les avatars de chacun.
- Salle de cinéma — la progression de chaque participant est visible, et une étiquette signale ceux qui sont en retard.
- Salle de cinéma — un siège se libère dès que quelqu'un part.
- Soirées ciné — le nombre de places se choisit à la création de la soirée.

### Changed
- Accueil — le grand bandeau fait défiler des images toutes les 10 secondes. La bande-annonce ne se lance plus que sur demande.
- Affiches — elles ont la même apparence partout. Sur téléphone, un appui ouvre directement la fiche.
- Quoi de neuf aujourd'hui ? — la fenêtre s'ouvre une seule fois par jour.
- Fiche d'un titre — elle montre plus d'informations sur téléphone.

### Fixed
- Recherche — elle interroge directement le catalogue en ligne, pour des affiches toujours à jour.
- Demandes — quand une demande échoue, le message dit pourquoi : limite atteinte, déjà demandé ou titre bloqué.
- Fiche d'un titre — la langue originale était celle de la première piste du fichier. C'est la vraie, et son nom est traduit.
- Préférences — changer de langue ne changeait pas les résumés ni les bandes-annonces déjà affichés. Ils se rechargent.
- Préférences — le bouton « Enregistrer » disparaissait après un changement. Il reste visible.
- Accueil — une rafale de messages « Trop de tentatives » apparaissait au chargement. Elle a disparu.
- Soirées ciné — une soirée terminée pouvait encore être acceptée. Elle est fermée.
- Salle de cinéma — l'adresse de la salle s'ouvrait sans invitation. Elle est réservée aux invités.
- Pseudos — tant qu'aucun pseudo n'est choisi, la fenêtre revient à chaque connexion.

## [0.3.0] - 2026-05-14

### Added
- Profils — chaque membre a une page publique avec ses genres et ses trophées. Un bouton montre la sienne comme les autres la voient.
- Pseudos — le pseudo se choisit à la première connexion, et peut changer tous les six mois.
- Avatars — chacun peut envoyer sa propre photo.
- Paramètres — une nouvelle page réunit l'identité, l'apparence, les préférences, la visibilité et le compte.
- Aide — le menu de l'avatar ouvre un centre d'aide de 15 articles, avec une recherche.
- Recherche — des propositions s'affichent pendant la frappe, avec les recherches récentes.
- Problèmes — un signalement peut viser un film, une série, une saison ou un épisode précis.
- Problèmes — un problème sans réponse se ferme tout seul après 7 jours.
- Chat — il garde le nombre de messages non lus, et un message peut être signalé.
- Salle de cinéma — pour un marathon, le film suivant s'ouvre quand celui en cours est presque fini.
- Trophées — quatorze nouveaux trophées, et deux familles pour ceux qui créent des listes.
- Connexion — le portail a sa propre page de connexion.
- Crédits — une page présente les services utilisés par MediaKeeper.
- Accessibilité — un raccourci au clavier mène directement au contenu.

### Changed
- Classement — la page est refaite, avec un podium et les 100 premiers.
- Profils — les pages et les trophées bougent moins et se chargent plus vite sur téléphone.
- Téléphone — la barre du haut est allégée. Le calendrier, les listes et l'administration sont dans le menu de l'avatar.
- Notifications — ouvrir la cloche marque tout comme lu.
- Mes listes — les participants apparaissent sous leur pseudo, plus sous leur nom de connexion.
- Demandes — une demande devenue disponible quitte la liste après un délai choisi par l'administrateur.
- Trophées — ils rapportent moins d'XP, pour une progression plus régulière. L'XP déjà gagnée a été ajustée.
- Adresses des pages — elles ont changé : les favoris du navigateur sont à refaire.

### Fixed
- Accueil — un écran noir s'affichait quand la bande-annonce ne démarrait pas. Une image prend sa place.
- Demandes — une demande passe en « Disponible » dès que le titre arrive, et la personne est prévenue.
- Trophées — certains se débloquaient avec du retard. Ils se débloquent tout de suite après un message, une demande ou un événement.
- Trophées — l'annonce d'un trophée revenait à chaque rechargement de la page. Elle ne s'affiche qu'une fois.
- Trophées — le pourcentage comptait des trophées impossibles à gagner. Il ne compte plus que les autres.
- Titres populaires — une série comptait autant de fois que ses épisodes. Elle compte une fois par personne.
- Disponibilité — une série complète pouvait s'afficher « Partiellement disponible ». Elle s'affiche complète.
- Surprise — des clics rapides affichaient une erreur. Ils n'en affichent plus.
- Chat — il fonctionne dès la première ouverture, sans rien préparer.
- Profil privé — l'ouvrir depuis le classement affichait une erreur. Une page explique que le profil est privé.
- Événements — cliquer à côté de la fenêtre de création la fermait. Elle reste ouverte.
- Recherche — les affiches des résultats ne s'affichaient pas. Elles s'affichent.
- Téléphone — des textes et des fenêtres étaient coupés. Ils tiennent à l'écran.

## [0.2.0] - 2026-04-20

### Added
- Quoi de neuf aujourd'hui ? — un résumé du jour montre les nouveautés, les événements, le classement et le prochain trophée à gagner.
- Mes listes — des listes de films et de séries peuvent être créées, privées, publiques ou à plusieurs, et téléchargées.
- Fiche d'un titre — elle est refaite : distribution, avis, bonus, plateformes de streaming et titres proches.
- Personnes et sagas — un clic sur un nom ou une saga montre tous ses films.
- Demandes — le motif d'un refus est affiché.
- Affiches — un bouton ajoute le titre à une liste.

### Changed
- Accueil — chaque rangée s'affiche dès qu'elle est prête, sans attendre les autres.
- Affiches — l'état d'une demande est écrit en travers de l'affiche, avec des couleurs plus claires.
- Demandes — une demande supprimée par l'administrateur peut être refaite tout de suite.

### Fixed
- Mon profil — « Mes listes » restait vide. Les listes s'affichent.
- Fiche d'un titre — la bande-annonce ou le résumé manquait quand il n'existait pas en français. La version anglaise s'affiche.
- Accueil — un titre refusé affichait de nouveau « Demander ». Il affiche « Refusée » et propose de redemander.
- Affiches — les étiquettes d'état étaient vides ou débordaient. Elles sont lisibles.
- Mes listes — un titre n'était parfois qu'un numéro. Son affiche, son nom et son année s'affichent.

## [0.1.0] - 2026-04-18

### Added
- Demandes — un titre refusé peut être redemandé. L'affiche dit combien de fois il a été demandé.
- Journal des nouveautés — le portail a sa propre fenêtre de nouveautés.

### Fixed
- Demandes — le changement d'état d'une demande se voit tout de suite, sur toutes les pages.
- Disponibilité — un titre ajouté dans Emby apparaît en moins d'une minute, sans recharger la page.
- Demandes — des clics rapides pouvaient fausser le nombre de demandes et l'XP. Ce n'est plus possible.
- Mon profil — la page débordait de l'écran sur téléphone. Elle tient.
