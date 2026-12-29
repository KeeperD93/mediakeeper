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

### Fixed
- Application installée — sur téléphone, elle pouvait s'ouvrir sur un écran blanc après une mise à jour. Elle affiche maintenant toujours la dernière version.
- Disponibilité — une série absente pouvait s'afficher « Partiellement disponible », avec un bouton qui ouvrait un film sans rapport. Un film et une série de même numéro au catalogue ne sont plus confondus.
- Notifications — l'activation montre qu'elle est en cours, et dit d'où vient un échec.
- Rétrospective — elle montrait la langue d'origine des films, pas celle que tu écoutes. Tes vraies langues s'afficheront à partir de la rétrospective 2027.
- Notifications — un double appui sur « Activer » n'inscrit plus deux fois le même appareil.

## [1.0.0-rc.11] - 2026-12-28

### Added
- Notifications — trophées, niveaux, bonus d'XP, classement du mois, rétrospective du 1er janvier ; série de jours en danger, à activer.
- Trophées — « Trophée débloqué ! » s'affiche sur toutes les pages, un appui ouvre le trophée ; se coupe avec la cloche.
- Notifications — arrivées en bibliothèque : saison demandée, tes listes, séries suivies, films attendus ; tes genres, à activer.
- Notifications — soirée ciné : rappel 15 minutes avant, aussi sur ton téléphone.
- Notifications — un autre membre ajoute un titre à une de tes listes « Collaborative ».
- Notifications — ton compte : nouvel appareil, connexions refusées, mot de passe, pseudo, fin d'accès.
- Notifications — le serveur : maintenance, nouvelle actualité, nouvelle version du portail, sondages.
- Sondages — réponds dans « Quoi de neuf aujourd'hui ? », vois les votes en direct, gagne 100 XP s'il est ouvert à tous.
- Sondages — avant de répondre, tu sais ce que les autres verront ; anonyme, personne ne voit ton nom.
- Trophées — « Citoyen modèle » : réponds aux sondages ouverts à tout le monde.
- Notifications — quelqu'un écrit ton pseudo dans le chat ; un de tes signalements est traité.
- Aide — articles de départ aussi en anglais.
- Aide — trois articles neufs : créer et partager une liste ; suivre une série, attendre un film ; répondre à un sondage.
- Première connexion — assistant pas à pas (pseudo, profil, progression, notifications, aides animées).
- Quoi de neuf aujourd'hui ? — bonus d'XP en cours : multiplicateur, fin, actions et bibliothèques concernées.
- Installer l'application — proposé par l'assistant et le menu de l'avatar.
- Paramètres — onglet Notifications : activation par appareil, essai, liste des appareils.
- Notifications — choisis ce qui te prévient, dans Paramètres ou à la première connexion.
- Notifications — se déconnecter les arrête sur l'appareil ; elles y reprennent quand tu te reconnectes.
- Notifications — un autre compte se connecte sur l'appareil : celles du précédent s'y arrêtent.
- Notifications — toutes sur ton téléphone aussi, portail fermé, sauf la copie d'une de tes listes.
- Notifications — écran verrouillé : jamais le titre d'une soirée publique ni un titre adulte.
- Notifications — arrivées coup sur coup, elles sont réunies en une seule sur ton téléphone.
- Notifications — « Ne pas déranger » et « Un seul résumé par jour », à régler dans Paramètres.
- Données personnelles — l'export inclut tes choix de notifications, tes séries suivies ou finies, tes réponses aux sondages.
- Mon profil — « Reprendre la lecture » : progression et épisode repris sur chaque carte.
- Mon profil — « Rétrospective » : ton année en scènes animées (jours, mois, favoris, records, rival), que toi seul vois.
- Rétrospective — une carte sur Mon profil en décembre et janvier, puis toujours dans le menu de ton avatar.
- Paramètres — Identité : la page dit que la photo est enregistrée dès qu'elle est choisie.
- Fiche d'une série — « Suivre » : prévenu une seule fois quand plusieurs épisodes arrivent ensemble.
- Fiche d'un film à venir — « Me prévenir à la sortie », puis à son arrivée dans la bibliothèque.
- Listes et Calendrier — tes séries suivies et tes rappels de sortie, avec leur affiche.
- Fiche d'un titre — « Signaler comme adulte » : l'administrateur vérifie avant de le cacher, puis tu es prévenu.
- Connexion — « Se souvenir de moi », cochée d'avance, te garde connecté 90 jours après ta dernière visite.

### Changed
- Identité visuelle — nouveau logo et nouvelle bannière, icônes de l'application refaites.
- Identité visuelle — le nom « MediaKeeper » reprend les deux couleurs de la bannière.
- Bouton « + » — remplacé par le logo MediaKeeper, plus petit ; son menu nomme chaque choix.
- Première connexion — nouveautés présentées, bulle sur ce bouton à la fin, deux guides animés de plus (suivre, soirée ciné).
- Aide — articles Notifications (choix, horaires, appareils, iPhone) et Événements (rappel) remis à jour.
- Aide et classement — ils parlent de tes visites, plus de tes connexions.
- XP de visionnage — 20 XP par heure de titre vu en entier, au lieu de 10 par film et 3 par épisode.
- XP du jour — 10 XP au lieu de 2, à ta première visite de la journée, sans avoir à te reconnecter.
- Jours d'affilée et Régulier — dès 5 min regardées ; musique, livres audio et direct exclus.
- Télévision en direct — ne compte pas dans le temps regardé, l'XP ni les jours d'affilée.
- Jours d'affilée — les jours où le serveur était arrêté ne cassent plus la série.
- Trophées secrets — nom et icône visibles, description et progression cachées jusqu'au déblocage.
- Quoi de neuf aujourd'hui ? — refondu : actualités en tête, rangées par type, vue compacte, alerte d'expiration, « Pour vous », nouvelle version.
- Pseudos — mots réservés, imitations, alphabets mêlés et formes de pseudo provisoire refusés, 3 caractères (2 en chinois ou coréen).
- Pseudos — « MediaKeeper », « Modérateur », « Modératrice », « Moderator », « Support » et « Staff » ne peuvent plus être choisis.
- Pseudos — prévenu si le pseudo tapé est ton nom de connexion : tous les membres le verront.
- Trophée Organisateur — ne compte plus que les soirées tenues où quelqu'un est venu.
- Trophées — regarder veut dire voir en entier : lancer un titre ne suffit plus.
- Trophées — les épisodes comptent aussi pour les décennies.
- Trophées — un titre retiré de la bibliothèque compte toujours.
- Trophée « Voyageur temporel » — de vraies décennies, plus des années voisines.
- Trophée « Palette Mondiale » — compte les langues d'origine des œuvres.
- Trophée « Polyglotte » — seulement les sous-titres affichés depuis cette mise à jour ; tes paliers restent.
- Trophée « Globe-Trotter » — une lecture d'avant compte si le titre, toujours là, est un seul fichier en une seule langue.
- Trophée « Explorateur » — seulement les bibliothèques de films et de séries, même renommées.
- Trophée « Marathonien » — une soirée au-delà de minuit compte sur les deux jours ; dernier palier à 100 jours, au lieu de 50.
- Trophée « Bavard » — un message supprimé ne compte plus.
- Trophée « Complétiste » — toutes les saisons d'une série, vues en entier, deux semaines après son dernier épisode.
- Trophée « Une Saison d'un Trait » — tous les épisodes d'une saison (3 au moins) en 24 h, même délai.
- Trophées « Complétiste » et « Une Saison d'un Trait » — en pause deux semaines après la mise à jour, puis une semaine à chaque nouvelle bibliothèque de séries ; la mise à jour ne reprend aucun palier.
- Trophées « Complétiste » et « Une Saison d'un Trait » — ce que tu as fini compte pour de bon, même retiré ou suivi d'une saison de plus.
- Trophées « Complétiste » et « Une Saison d'un Trait » — ils retrouvent une série supprimée avant la mise à jour quand ses épisodes le confirment.
- Trophée « Collectionneur » — dernier palier à 150 trophées, au lieu de 200 : il n'y en a pas autant.
- Trophées « Demandeur » et « Ambassadeur » — paliers relevés, jusqu'à 500 demandes ; la mise à jour n'en reprend aucun.
- Trophée « Weekend Warrior » — 10, 20 puis 30 titres vus en entier le même week-end.
- Trophée « Maître du Genre » — cent titres différents d'un même genre : revoir le même ne compte plus.
- Trophées et XP — un recalcul relit tout ton historique : trophées, dates et niveau peuvent changer.
- Demander un titre — contenu adulte, s'il est autorisé : seulement si tu ne le masques pas.
- Connexion — tu te reconnectes une fois après cette mise à jour.
- Demander un titre — un quota automatique compte tes jours de visite, même sans te reconnecter.
- Soirées ciné — une soirée se prévoit au plus deux ans à l'avance.
- Déconnexion — ferme la connexion de cet appareil ; tes autres appareils restent connectés.
- Paramètres — Compte : la page dit qu'un mot de passe changé dans Emby ne déconnecte aucun appareil.
- Maintenance — la page d'attente s'ouvre d'elle-même, puis le portail revient tout seul.
- Journal des nouveautés — nouveau nom et nouvelle présentation : rubriques, recherche, une version à la fois.

### Fixed
- Trophées de langues — ils comptent la langue que tu écoutes et les sous-titres que tu affiches.
- Trophées de genres — les films d'un historique importé comptent aussi, et un genre nommé en deux langues n'en fait qu'un.
- Accueil — le bandeau reste sur son titre pendant toute la bande-annonce.
- Bouton Surprise — documentaires et dessins animés bien rangés, dans toutes les langues ; onglet « Film d'animation ».
- Bouton Surprise — toutes les cartes tiennent sur l'écran, et le tirage vient toujours de l'onglet ouvert.
- Mes listes — l'onglet « Publiques » affiche les listes rendues publiques.
- Listes « Collaborative » — chacun peut y ajouter des titres, dans celles déjà créées aussi ; on ne retire que les siens.
- Mes listes — le propriétaire voit qui a ajouté chaque titre et peut retirer un contributeur ; chacun peut quitter une liste.
- Mes listes — un titre retiré quitte aussitôt l'écran, et une liste publique porte le pseudo de son auteur.
- Mes listes — le commentaire d'une liste dit qu'il est lu par ceux qui la voient, plus « Note personnelle ».
- Boutons « Copier » — ils marchent aussi en http, ou disent que la copie a échoué.
- Page d'un titre et calendrier — la date de sortie n'est plus affichée un jour trop tôt en Amérique.
- Masquer les contenus adultes — cache aussi ceux que TMDB n'étiquette pas, et ceux des listes.
- Demander un titre — un film pornographique non étiqueté est refusé lui aussi.
- Demander un titre — sur une très grande bibliothèque, un titre déjà là n'est plus dit absent.
- XP du jour, quota du mois et Top 20 — jours et mois commencent à minuit, à l'heure de l'instance.
- Aide — sept guides réécrits : demandes, quotas, pseudo, XP, paliers, classement, événements.
- Aide — sept autres articles réécrits d'après les écrans : surprise, problèmes, état d'une demande, recommandations, avatar, visibilité, paramètres.
- Aide — un article que l'administrateur modifie ne réapparaît plus en double.
- Barre d'XP — même pourcentage dans le résumé du jour et le profil.
- Notifications — barre à la bonne durée, message entier sur petits téléphones.
- Paramètres — cases à cocher à leur vraie taille sur téléphone.
- Cloche — un message de l'administration s'affiche en entier, plus seulement son titre.
- Notifications — un problème répondu et traité dans la même minute ne prévient qu'une fois.
- Événements — un événement supprimé ou fermé ne reste plus bloqué sur « Chargement ».
- Événements — « En cours » s'affiche sur un événement commencé ; plus de bouton « Accepter » si l'organisateur t'a retiré.
- Problèmes — un problème supprimé ne reste plus bloqué sur « Chargement ».
- Cloche — depuis un problème ouvert, elle mène bien à un autre.
- Cloche et calendrier — sur téléphone, le bouton en bas à droite passe dessous et ne cache plus rien.
- Problèmes — dates : deux-points à la bonne place en français et en anglais.
- Aide, Problèmes et trophées — boutons, icônes et textes en couleur plus lisibles.
- Aide — puces et numéros d'étape affichés, plus de texte sous la croix ; toutes les catégories visibles sur téléphone.
- Problèmes — le mot « ticket » laisse la place à « problème » sur tous les écrans.
- Quoi de neuf aujourd'hui — Top 3 du mois aligné sur le classement (étiquette « VOUS »).
- Quoi de neuf aujourd'hui ? — Série et Problèmes ouverts affichés même à 0, sans trou.
- Quoi de neuf aujourd'hui ? — se ferme aussitôt, accueil flouté derrière, plus de croix.
- Quoi de neuf aujourd'hui ? — le défilement s'arrête à la fin de la fenêtre.
- Quoi de neuf aujourd'hui ? — les flèches des nouveautés disparaissent quand il n'y a plus rien à voir.
- Reconnexion — « Reconnexion au serveur… » ne s'affiche plus à tort quand beaucoup de pages sont ouvertes.
- Carrousels, défilements et compteurs — instantanés avec « Réduire les animations ».
- Trophées — pulsation des secrets et effets des gagnés coupés avec « Réduire les animations ».
- Badges épinglés — deux épinglages rapprochés ne s'écrasent plus.
- Paramètres — changer de photo n'efface plus la pastille des actualités, l'onglet Confidentialité ni une saisie en cours.
- Trophées — en épingler un ne cache plus l'onglet Confidentialité des Paramètres.
- Mon profil — jours de la semaine et durées dans la langue de l'application.
- Mon profil — « Jour favori » : toujours 7 barres après un changement de langue.
- Mon profil — temps regardé : une lecture coupée en début de titre ne compte plus jusqu'au bout.
- Mon profil — « Plus long marathon » : films et épisodes seulement, et deux écrans à la fois comptent une fois.
- Genres — les séries comptent pour les genres du profil et les trophées de genre.
- Mon profil — tes genres sont justes, quelle que soit la langue des fiches de la bibliothèque.
- Mon profil — un genre vu une seule fois dit « 1 vu », plus « 1 vus ».
- Nombres — écrits dans la langue de l'application, plus dans celle du navigateur.
- Niveaux — niveau 1 partout dès 0 XP, barre qui avance aussitôt.
- Bouton en bas à droite — annoncé par les lecteurs d'écran (messages non lus), menu parcourable au clavier.
- Barre d'onglets sur téléphone — libellés entiers sur les petits écrans.
- Paramètres — « Enregistrer » n'est plus caché par les onglets du téléphone ni par le bouton en bas à droite.
- Paramètres — la barre « Enregistrer » n'apparaît que s'il y a quelque chose à enregistrer.
- Paramètres — Compte affiche ton identifiant de connexion, plus ton pseudo.
- Paramètres — sur téléphone, le texte qui défile ne se lit plus à travers les onglets ni « Enregistrer ».
- Paramètres — onglets tous de la même taille ; la page ne bouge plus de l'un à l'autre.
- Profil public — la page garde sa largeur, même presque vide.
- Bouton en bas à droite et son chat — passent sous les fenêtres ouvertes.
- Connexion — le navigateur remplit le nom et le mot de passe enregistrés.
- Connexion — animations coupées avec « Réduire les animations ».
- Connexion — un double appui n'ouvre plus deux sessions, Entrée relance après un refus.
- Connexion — se connecter quand Emby est lent ne fait plus attendre les membres déjà connectés.
- Connexion — la page est en anglais pour un navigateur ni en français ni en anglais.
- Emby ou TMDB lents — l'accueil, le profil et les affiches ne font plus attendre les autres pages.
- Jours d'affilée — un appareil éteint au début d'un titre non vu ne compte plus.
- Jours d'affilée — un film fini après minuit compte aussi pour le nouveau jour.
- Signalement — compteur de la description sur sa vraie limite (1 500), envoi bloqué avant toute coupure.
- Crédits — le point suit directement le lien.
- Événements bonus — XP arrondie au plus proche, les moitiés vers le haut.
- Demandes — « Demandé par » affiche le pseudo, plus le nom de connexion (« vous » pour vos demandes).
- Événements — le pseudo remplace le nom de connexion (invités, créateur, notifications).
- Événements — plus d'erreur en répondant à l'invitation d'un organisateur supprimé.
- Listes et événements publics — ceux d'un compte fermé ne se voient plus, sauf par qui y participe.
- Mes listes — une liste repassée en « Privée » disparaît de chez ceux qui la remplissaient.
- Recherche — les recherches récentes sont rangées par compte.
- Textes — « <3 » ne fait plus disparaître la suite d'un message.
- Pseudos — un pseudo devenu refusé se change aussitôt, sans attendre six mois.
- Quoi de neuf aujourd'hui ? — nouveau pseudo, avatar, titre ou profil privé pris en compte aussitôt.
- Quoi de neuf aujourd'hui ? — XP, niveau et prochain trophée justes dès qu'un administrateur les change.
- Profil et Paramètres — la barre d'XP compte depuis le début du niveau, comme dans « Quoi de neuf aujourd'hui ? ».
- Pseudos — « déjà pris » repère accents, majuscules, sosies et lettres rares ; un doublon ou un pseudo refusé existant est à rechoisir.
- Pseudos — « déjà pris » ne se dit que d'un pseudo affiché.
- Paramètres — Identité : une photo refusée dit pourquoi (trop grande, format, fichier vide).
- Paramètres — Identité : le message à côté du pseudo suit toujours le dernier texte tapé.
- Pseudos — un pseudo vidé est refusé avec un message, au lieu d'être ignoré.
- Pseudos — un pseudo réservé dit pourquoi il est refusé.
- Administrateurs — pseudo gardé partout, suivi d'une icône « Administrateur » ; s'il n'a jamais été confirmé, le portail le demande.
- Mon profil — « Reprendre la lecture » : rangée alignée sur les autres, flèche gauche seulement si besoin.
- Mon profil — « Reprendre la lecture » : vignette d'Emby au lieu de la jaquette étirée.
- Mon profil — « Reprendre la lecture » : les titres présents dans Emby ne manquent plus.
- Mon profil et « Dernières lectures » — deux titres du même nom ont chacun leur carte, un titre à peine ouvert n'en a plus.
- « Dernières lectures » — mêmes marques « vu » que Mon profil, sans les titres exclus des statistiques.
- Mon profil — séries : la bonne affiche, la bonne page, et « Le plus revu » compte aussi les séries.
- Mon profil — classement : « +1 place » au lieu de « +1 places ».
- Accueil du portail — la page ne descend plus d'un coup quand le grand bandeau apparaît.
- Accueil du portail — les rangées gardent leur place pendant le chargement : plus rien ne saute si tu fais défiler.
- Accueil du portail — moins de travail au chargement : les rangées se préparent quand tu les atteins.
- Accueil du portail — au retour, les rangées déjà vues s'affichent aussitôt et se mettent à jour ensuite.
- Accueil du portail — ses animations s'arrêtent tant qu'une fenêtre est ouverte par-dessus.
- Bandes-annonces — plusieurs lectures en même temps ne bloquent plus le portail.
- Trophée « Photogénique » — ne s'obtient qu'en envoyant sa propre photo de profil.
- Trophées secrets — un problème qui touchait leur obtention a été résolu : « Trick or Treat », « Esprit de Noël », « Valentine », « Pâques », « Vendredi 13 », « Bonne Année », « Summer Vibes », « Lève-tôt », « Oiseau de Nuit », « Insomniaque », « Le Gourmand », « Le Dimanche », « Fidèle », « Le Nostalgique », « Le Retardataire », « Le Classique », « Le Puriste », « Le Bilingue », « 4K Addict », « Pilote », « Le Papillon », « Le Zappeur », « L'Indécis », « Doublé », « Triplé », « Le Fantôme », « Le Solitaire », « Le Synchronisé », « Le Roi », « No Life », « Background Noise », « Nuit Blanche Ultime », « Marathonien Ultime », « Le Collectionneur Ultime » et « La Totale ».
- Trophées secrets — ils se gagnent quelle que soit la langue des fiches de la bibliothèque.
- Trophées « Maître des Spéciaux » et « Maître du Profil » — impossibles jusqu'ici, ils se gagnent enfin.
- Trophées — le 100 % redevient atteignable : ni « La Totale », ni « Citoyen modèle », ni les 10 ans d'« Ancien » ne sont demandés.
- Trophées — seul au classement, ceux qui demandent un autre joueur ne comptent plus dans le 100 %.
- Trophées — le 100 % ne demande plus ce que la bibliothèque n'a pas du tout, comme des séries ; ceux que tu as comptent toujours.
- Trophées — un film réidentifié dans Emby compte avec sa vraie année et sa vraie langue.
- Trophées — après une réinstallation d'Emby, un titre jamais vu ne compte plus à la place d'un autre.
- Trophées et XP — un ancien profil désactivé ne prend plus tes lectures.
- Trophées — quand deux membres partagent un compte Emby, chacun gagne sur ses seules lectures.
- Points de visionnage — sur un compte Emby partagé, versés au membre nommé sur la lecture, et à personne sinon.
- Confidentialité — un compte effacé sur demande n'est plus réenregistré.
- Soirées ciné — une soirée complète refuse la place en trop au lieu de la promettre.
- Soirées ciné — les fenêtres (création, détail) s'utilisent entièrement au clavier.
- Soirées ciné — un invité retiré, une soirée finie ou complète : le message s'affiche, plus de page blanche.
- Soirées ciné — annulée pendant que tu y es assis : la salle le dit et se ferme.
- Soirées ciné — la barre d'un participant démarre avec la salle, ou là où il reprend le film.
- Soirées ciné — salle pleine : tu es prévenu, puis assis dès qu'une place se libère.
- Soirées ciné — chat de la salle : ton message porte aussitôt ton pseudo, plus « moi ».
- Soirées ciné — chat de la salle : les messages continuent de s'afficher après le 200e.
- Soirées ciné — le bandeau annonce chaque soirée à son tour, et s'arrête derrière une fenêtre.
- Soirées ciné — retiré d'une soirée privée, tu ne la vois plus au calendrier ; la cloche te le dit.
- Soirées ciné — ouvrir la salle sans avoir accepté affiche la soirée, avec son bouton « Accepter ».
- Soirées ciné — arrivé en avance, tu es assis à l'ouverture de la salle, si la page est devant toi.
- Soirées ciné — un marathon reste ouvert six heures par film, au calendrier comme dans la salle.
- Soirées ciné — portail dans une autre langue qu'Emby : toutes les bandes-annonces défilent, plus une seule.
- Soirées ciné — « Film suivant » n'avance que d'un film à la fois, et dit quand il échoue.
- Soirées ciné — marathon : l'étiquette « En retard » se lit en entier.
- Soirées ciné — une soirée publique commencée reste au calendrier : tu peux encore la rejoindre.
- Soirées ciné — qui entre dans la salle s'assied chez les autres en trois secondes, plus en quinze.
- Surprise ! — le halo de la carte choisie n'est plus coupé au bord.
- Soirées ciné — les invités se cherchent par pseudo.
- Chat — un signalement donne au modérateur le pseudo de son auteur.
- Chat — un pseudo provisoire garde le même nom, dans ta langue, en direct comme au rechargement.
- Chat — le signalement d'un message ne prévient pas son auteur, même modérateur.
- Chat — un message supprimé disparaît aussitôt des autres écrans.
- Fenêtres superposées — Échap ne ferme que celle du dessus (création de liste, bande-annonce).
- Confirmations — la touche Tab y reste, puis le clavier reprend sa place.
- Trophées et calendrier — leur fenêtre s'utilise au clavier, et Échap la ferme.
- Tous les trophées — les catégories sont dans ta langue, « Curateur » et « Bibliothécaire » ont leur icône.
- Tous les trophées — catégories, trophées et épingles accessibles au clavier et aux lecteurs d'écran.
- Session expirée — un envoi qui n'est pas parti n'annonce plus une réussite.
- Déconnexion — la page se recharge : la cloche et les compteurs y sont ceux du compte suivant.
- Redémarrage du serveur — une page ouverte se recharge, et tu restes connecté.
- Connexion — réussie juste après une mise à jour, elle n'affiche plus « Connexion impossible ».
- Mises à jour — à partir de la suivante, la nouvelle version s'affiche au premier chargement de la page.
- Retour du navigateur — la page d'un compte ne revient plus après sa déconnexion.
- Déconnexion — annoncée seulement une fois confirmée par le serveur, sinon un message invite à réessayer.
- Demander — la fenêtre s'ouvre aussi pour un administrateur du portail sans accès au tableau de bord.
- Application installée — hors connexion, elle garde la dernière version ouverte.
- Connexion — réussit aussi quand la mémoire du navigateur est pleine.
- Connexion — un refus dit que le compte est peut-être désactivé, et qui contacter.
- Connexion — le refus d'un compte Emby non relié à MediaKeeper dit pourquoi et qui contacter.
- Connexion — deux comptes au même nom, à une majuscule près, peuvent de nouveau se connecter.
- Session — un serveur occupé un instant n'oblige plus à se reconnecter.
- Accueil — pendant une coupure de TMDB, la plupart des rangées gardent leur dernière liste.
- Accueil — « Oscars & primés » : les films les mieux notés, plus des films de Noël.
- Accueil — « Plateformes » : celles qui existent dans le pays de ton serveur.
- Accueil — sans grand bandeau, la première rangée n'est plus cachée sous la barre du haut.
- Catalogue pas encore prêt — une phrase le dit, à la place d'un accueil et de recherches vides.
- Catalogue — un titre accentué venu d'un Mac est reconnu, et n'y manque plus.
- Fiche d'un titre — âge conseillé et « Où le voir en streaming » du pays de ton serveur, jamais d'un autre.
- Titres et résumés — dans ta langue, même quand Emby les range dans une autre.
- Fiche d'un titre — durée bien écrite : « 2h08 » au lieu de « 2h8 ».
- Fiche d'un titre — langue d'origine bien écrite : « Cantonais » au lieu de « Cn ».
- Fiche d'un titre — « Détails » : étiquettes et valeurs bien alignées sur ordinateur.
- Fiche d'un titre — toujours le bon titre, même en revenant en arrière pendant un chargement.
- Données personnelles — l'export marche aussi avec un nom écrit en russe, en japonais ou autre.
- Profil privé — ton pseudo ne s'affiche plus sur les titres que tu demandes, sauf pour un administrateur.
- Titres demandés — demandes anonymes : « Demandé le… », plus de vide à la place du nom.
- Trophées de fête — les années où tu les as gagnés s'affichent dans la fenêtre des trophées.
- Cloche, calendrier et chat — le fond redevient flou : la page derrière ne se lit plus à travers.
- Menu de l'avatar — sur un écran peu haut, il défile jusqu'à « Déconnexion ».
- Bandes-annonces — une vidéo refusée par YouTube laisse la place à la suivante ; un message dit quand aucune ne marche.

### Removed
- Fenêtre « Nouveautés » après une mise à jour — remplacée par « Quoi de neuf aujourd'hui ? ».

## [1.0.0-rc.10] - 2026-11-11

### Added
- Classement — onglets Aujourd'hui, Semaine, Mois et Tout temps, aussi sur Mon profil.
- Classement du mois — compteur des trophées distribués dans le mois.
- Classement du mois — niveau de chaque joueur affiché sur toutes les lignes.
- Classement du mois — trophées gagnés dans le mois affichés sur chaque ligne.

### Changed
- Classement du mois — seule l'activité compte (visionnages, connexions, demandes), plus les trophées.
- Trophée Compétiteur — calculé sur le classement, une fois le mois terminé (2 joueurs minimum).
- Classement du mois — votre ligne remplace la barre du haut (lien « Voir ma place »).
- Classement du mois — page épurée (sans halos, couronne en coin).
- Classement — page à largeur fixe sur ordinateur, plus de décalage entre onglets.
- Classement — positions du Top 10 sans bulle, étiquette « VOUS » plus petite.
- Classement — podium : cadre de métal avec un éclat qui tourne.
- Mon profil — classement aligné sur la page Classement.
- Trophées, classement, Mon profil, Quoi de neuf aujourd'hui — au fuseau de l'instance.
- Trophée Régulier — débloqué sur la plus longue série, pas seulement l'actuelle.
- Trophée « Fidèle » — un problème qui touchait son obtention a été résolu.
- XP et trophées — gagnés dès la première lecture Emby, même avant toute connexion.
- Profil privé — page dédiée « Ce profil est privé », sans pseudo ni avatar.

### Fixed
- Mes listes — ordre stable, même après la modification d'une liste.
- Soirées ciné — places restantes et capacité affichées en chiffres.
- Temps de visionnage — seul le temps vraiment regardé compte.
- Suppression du compte — la fenêtre dit ce qui reste conservé.
- Connexion — trois vrais essais, compteur remis à zéro après une connexion réussie.
- Connexion — messages clairs : attente affichée, serveur média injoignable, compte inactif.
- Connexion — double appui ou Entrée maintenue : un seul essai compté.
- Données personnelles — l'export inclut les connexions réussies et les informations du compte.
- Classement du mois — singulier respecté (« 1 joueur classé », « 1 jour restant »).
- Barre du haut — une seule ligne sur tablette, onglets défilants si besoin.
- XP — un gain simultané n'écrase plus celui qui vient d'être attribué.
- XP — l'échec des trophées d'un joueur ne prive plus les autres d'XP.
- XP — versée au compte utilisé quand deux comptes partagent le même compte Emby.
- Listes — créer une liste ou changer sa visibilité ne signale plus d'erreur à tort.
- Trophées — débloqués même quand deux vérifications du même joueur se croisent.
- Classement du mois — titre choisi affiché aussi de la 2e à la 13e place.
- Classement du mois — page compacte sur téléphone, plus rien de coupé à droite.
- Classement du mois — XP du Top 10 lisibles.
- Classement du mois — étiquette « VOUS » traduite et entière.
- Classement du mois — carte du 1er lue en entier par les lecteurs d'écran.
- Mon profil — classement lisible sur ordinateur portable.
- Mon profil — trophées rangés par rareté réelle, sans les comptes désactivés ou locaux.
- Classement — un profil privé n'y apparaît plus, comme promis dans les réglages.
- Mon profil — plus de pourcentage ni de barre sans place au classement.
- Portail — classement, pseudos générés et maintenance dans la langue de l'application.
- Première connexion — plus de fenêtres enchaînées après le choix du pseudo.
- Mon profil et trophées — lectures liées au compte Emby, plus au pseudo.

## [1.0.0-rc.9] - 2026-10-23

### Added
- Accueil — bouton Lecture sur les bandeaux pour les titres déjà dans Emby.
- Notifications — refus d'une demande signalé dans la cloche, avec le motif.

### Changed
- Accueil — repères de navigation du bandeau agrandis sur ordinateur.
- Listes — page plus compacte sur téléphone.

### Fixed
- Accueil — bandeaux plus faciles à toucher, utilisables au clavier, sans survol collant.
- Accueil — le bandeau n'affiche plus « Demander » sur un titre déjà dans Emby.
- Accueil — animations réduites respectées : bandeaux immobiles, ajouts récents sans glissement.
- Accueil — les titres mis en avant gardent leur image (cache d'images activé).
- Profil — temps de visionnage et répartition films/séries réalistes (pauses et reprises ne les faussent plus).
- Demandes — passage automatique en Disponible dès l'arrivée du contenu demandé.
- Demandes — redemande possible : saisons manquantes, titres refusés (fiche, bandeau) ou absents d'Emby.
- Demandes — jaquette manquante rétablie (nouvelles demandes et demandes existantes).
- Demandes — disponibles bien retirées de l'onglet après le délai choisi par l'admin.
- Demandes — envoi en échec : message clair au lieu d'un code technique.
- Jaquettes — boutons « Demander » et « Redemander » correctement libellés.
- Trophées — Ambassadeur compte les demandes disponibles ; Demandeur et Ambassadeur gardent les archivées.
- Problèmes — formulaire de signalement et filtres accessibles (clavier, lecteurs d'écran, téléphone).
- Problèmes — signalement en échec : message clair, saisie conservée.
- Listes — échecs expliqués, plus de liste créée deux fois, sans survol collant.
- Problèmes et Listes — couleurs du portail conservées après connexion (pastilles actives avec halo).
- Remontées — fenêtre aux couleurs du portail, plus accessible, échecs expliqués, plus de zoom sur téléphone.
- Chat — messages en temps réel sur chaque onglet et appareil, sans perte à la reconnexion.
- Chat — un appareil figé ne bloque plus les messages des autres.
- Chat — non-lus exacts : seuls les messages réellement affichés sont marqués lus.
- Erreurs — messages lisibles et traduits (saisie refusée, démarrage, erreur serveur, trop de tentatives).
- Confirmations — en file d'attente, sans validation involontaire (double clic, touche Entrée).
- Fenêtres — Maj+Tab reste dans la fenêtre ouverte.

## [1.0.0-rc.8] - 2026-10-11

### Fixed
- Interface — contrôles natifs (listes, calendriers, défilement) affichés en thème sombre.
- Crédits — la version affichée correspond de nouveau à la version installée.

## [1.0.0-rc.7] - 2026-07-07

### Added
- Remontées — signalez un bug ou une suggestion au mainteneur depuis le menu du compte (si autorisé).

## [1.0.0-rc.6] - 2026-06-30

### Changed
- Confidentialité — pseudo aléatoire (« Renard-Bleu-42 ») au lieu de l'identifiant Emby pour les comptes sans pseudo.
- Choix du pseudo — la modale 1ʳᵉ connexion pré-remplit le pseudo généré (à garder ou changer).

## [1.0.0-rc.5] - 2026-06-30

### Added
- Jaquettes — durée du film ou série affichée au survol partout.
- Jaquettes — note TMDB (étoile dorée) affichée au survol.
- Jaquettes — titre, date et note affichés sous la vignette sur mobile.
- Préférences — option « Par défaut » : la langue suit le défaut du portail.
- Problèmes — navigation par pages avec choix du nombre affiché (10/25/50/100).
- Listes — bouton « Charger plus » pour voir au-delà de 50 titres.
- Listes — onglet « Public » : « Charger plus » au-delà de 50 listes.
- Notifications — bouton « Charger plus » pour voir les anciennes notifications.
- Soutien — cœur d'en-tête ouvrant le lien de don du serveur (si configuré).

### Changed
- Notifications — celles de plus de 6 mois supprimées automatiquement.
- Fiche média — couleur de la note TMDB harmonisée en doré.
- Avatars — anneau légendaire (niv. 50) : arc-en-ciel animé sur toutes les surfaces.
- Préférences — le réglage « masquer le contenu adulte » déplacé ici, sous les genres.
- Accueil — Populaires et Mieux notés viennent désormais de Découvrir.
- Quoi de neuf — les nouveautés restent jusqu'à votre prochaine visite.
- Notifications — marquées lues à la fermeture du panneau (surbrillance conservée à l'ouverture).
- Formulaires — champs aux coins plus nets, distincts des filtres arrondis.
- Fiche détail — accent et arrondis alignés sur la palette du portail.
- Navigation mobile — onglet actif teinté de l'accent du portail.

### Fixed
- Personne & saga — filmographie, biographie et collection affichées dans votre langue.
- Profil — titres des carrousels (vus récemment, à finir, mes demandes) dans votre langue.
- Bandes-annonces — bouton « Essayer une autre » quand une vidéo est bloquée dans votre pays.
- Accueil — bande-annonce du visuel : carrousel en pause, reprise à la fermeture.
- Onglets et menu du bas — lettres de bord des libellés non rognées.
- Fiche détail — halo blanc intermittent des onglets au défilement corrigé.
- Invitations — les profils privés et les admins ne peuvent plus être invités.
- Notifications — navigation clavier (Échap pour fermer) et fin des doublons au chargement.
- Notifications — surbrillance des non-lues suit la couleur d'accent de votre thème.
- Reprendre la lecture — affiche uniquement vos titres en cours.
- Demandes — refusées (au lieu d'être laissées passer) si la vérification adulte ne joint pas TMDB.
- Listes — l'historique des collaborateurs affiche les pseudos, jamais les logins Emby.
- Jaquettes — durée d'un titre à venir affichée dès que TMDB la publie.
- Jaquettes — plus de décalage laissant un vide sombre sous l'affiche.
- Accueil — bandeau vedette : un titre déjà demandé affiche « En attente ».
- Demandes — les demandes de film en un clic affichent succès ou refus.
- Mode maintenance — le portail est désormais entièrement verrouillé (page d'attente seule).
- Surprise — titre et synopsis du tirage affichés dans votre langue.
- Accueil — titres et synopsis des carrousels affichés dans votre langue.
- Paramètres — couleurs de votre rang appliquées dès l'ouverture (plus de flash).
- Salle ciné — bouton « Lancer » centré sur l'écran, ouverture Emby fiabilisée.
- Salle ciné — bande-annonce reprend au retour de l'onglet Emby.
- Salle ciné — décompte d'intro synchronisé avec le compte à rebours.
- Salle ciné — plus de requêtes en boucle après avoir quitté la salle.
- Salle ciné — les personnes rejoignant après vous apparaissent sans rafraîchir.
- Salle ciné — changer d'onglet ne fait plus quitter votre siège.
- Demandes — titres affichés dans votre langue.
- Mes Listes — titres affichés dans votre langue (lignes, historique, export).
- Problèmes — titres des tickets affichés dans votre langue (liste, détail).
- Fiche média — lien TMDB ouvre dans la langue de l'app.
- Dates affichées dans votre langue (au lieu de celle du navigateur).
- Découvrir — listes (tendances, populaires, etc.) affichées dans votre langue.
- Découvrir — page « Récemment ajoutés » : titres et synopsis dans votre langue.
- Découvrir — historique et mes demandes : titres dans votre langue.
- Changelog — versions sans nouveauté masquées (plus de cartes vides).
- Avatars personnalisés affichés dans les contributeurs de listes et le sélecteur d'utilisateurs.
- Pastilles « déjà demandé » affichées sur les grandes listes.
- Quoi de neuf — barre XP pleine au niveau max (sans niveau 51).
- Quoi de neuf — un ajout du jour reste visible même après fermeture de l'overlay.
- Recommandés pour vous — le carrousel d'accueil affiche 20 titres distincts.
- Contenu adulte — le masquage s'applique à toutes les listes, recherche et recommandations.
- Demandes — les titres adultes ne sont demandables que si l'administrateur l'autorise.
- Notifications — messages admin et notifs de listes affichent un libellé lisible.
- Soirée ciné — événement privé : capacité suivie des invités (sélecteur masqué).
- Erreurs réseau — message clair affiché au lieu d'une liste vide trompeuse.
- Invitations — la recherche ne traite plus les caractères spéciaux comme des jokers.

## [1.0.0-rc.4] - 2026-05-30

### Changed
- Avatars — anneau coloré par niveau (bronze → légendaire) partout.
- Soirée ciné — avatars des sièges au style du classement.

### Fixed
- Bandeau événements — lisible (statique) en mode mouvement réduit.
- Pastille Dispo — plus de clignotement quand l'index rattrape son retard.
- Affiches de la home — plus de vignettes cassées au premier chargement.
- Navigation — pastilles de disponibilité et de demande chargent même en défilement rapide.

## [1.0.0-rc.3] - 2026-05-22

## [1.0.0-rc.2] - 2026-05-22

## [1.0.0-rc.1] - 2026-05-21

### Added
- Salle de cinéma — vue mobile dédiée (grille avatars 3 colonnes).
- Salle de cinéma — progression par participant, tag « En retard ».
- Salle de cinéma — présence temps réel (sièges libérés à la déconnexion).
- Salle de cinéma — timer de lecture en direct pour tout événement.
- Soirées ciné — capacité par événement choisie à la création (5/10/15/20).

### Changed
- Pied de page — bandeau d'attribution retiré (crédits conservés sur la page Crédits).
- Unification visuelle des jaquettes (toutes surfaces) avec retrait PEGI sur fiche détail
- Accueil : rythme des listes uniformisé (titres aérés, jaquettes serrées).
- Sous-titres — bibliothèque : 3 jaquettes par ligne sur mobile.
- Page détail — densification mobile (plus d'info sur petit écran).
- Page détail — retrait du bandeau « Disponible sur Emby » (info redondante).
- Page détail — sidebar premium (icônes, pastille statut, libellés capitalisés).
- Découvrir — grille resserrée sur mobile (auto-fit + clamp).
- Page personne — hero responsive (photo + titre adaptés au mobile).
- Jaquettes mobile : actions retirées, clic direct sur la fiche.
- Accueil mobile : synopsis des héros masqués pour aérer.
- Accueil — héros : diaporama d'images (10 s, fondu enchaîné).
- Quoi de neuf — overlay affiché une seule fois par jour (bouton Fermer suffit).
- Listes — 3 jaquettes par ligne sur mobile, espace resserré.
- Salle de cinéma — sièges dynamiques centrés, badge « Complet ».
- Salle de cinéma — sièges affichent avatar + pseudo, panneau marathon repositionné.
- Salle de cinéma — bouton « Lancer » toujours cliquable, intro synchronisée.

### Fixed
- Soirées ciné : événements passés verrouillés (salle fermée, accept bloqué, pastille « Terminé »).
- Choix du pseudo : modal ré-armé à chaque connexion, overlays masqués jusqu'à validation.
- Accueil : rafale de toasts « Trop de tentatives » supprimée au chargement
- Jaquettes : restauration contour blanc + médailles Top 3 (or/argent/bronze).
- Jaquettes : durée affichée au survol (cache TMDB pour le Top 20).
- Jaquettes : tooltips dates restaurés sur tous les rubans diagonaux.
- Jaquettes : correction panel coincé après clic sur statut « Demandé ».
- Jaquettes : animation pulse « Nouveau » rendue fluide (GPU).
- Page détails : ruban de statut et chip disponibilité alignés sur le portail.
- Jaquettes : tooltip du bouton signet renommé en « Ajouter à une liste ».
- Hero Emby : titre réduit sur mobile pour libérer la zone vidéo.
- Hero Emby : jaquettes mobile à hauteur normale (plus d'espace mort).
- Navigation mobile : « Mon profil » remonté en 2ème position.
- Demandes — message d'erreur clair quand la demande échoue (quota, doublon, blacklist).
- Jaquettes mobile : pastille disponibilité repositionnée (plus de chevauchement).
- Fiche personne — badge statut des demandes à nouveau visible sur la filmographie.
- Recherche — refonte live TMDB avec cache 5 min (jaquettes toujours fraîches).
- Fiche détail — langue et pays traduits dans la langue de l'interface.
- Fiche détail — langue originale lue depuis TMDB (au lieu première piste).
- Accueil — bandes-annonces héros : officielles + récentes prioritaires (meilleure VF).
- Accueil — changement manuel de slide héros : compteur 10 s réinitialisé.
- Accueil — bandes-annonces héros : lecture à la demande, plus d'auto-play en fond.
- Préférences — barre Enregistrer reste visible après changement de langue ou genre.
- Préférences — synopsis, recommandations et bandes-annonces rechargés à la nouvelle langue.
- Préférences — onglets sticky : retrait du flou qui parasitait les cartes.
- Salle de cinéma — s'adapte à toute taille d'écran sans scroll vertical.
- Salle de cinéma — URL bloquée aux non-invités, audio coupé après l'intro.

## [0.3.0] - 2026-05-14

### Added
- Pages publiques de profil — carte, bio, genres et trophées accessibles depuis le classement
- Bouton « Voir mon profil public » pour prévisualiser exactement ce que voient les autres
- Profil — alias anonyme « Utilisateur 1234 » tant qu'aucun pseudo n'est défini
- Pseudo personnalisé — choix obligatoire à la première connexion, contrôle de disponibilité, modifiable tous les 6 mois
- Pseudos réservés (« admin », « administrateur », « administrator », « root »)
- Avatar personnalisé — importez votre image (5 Mo max), retour à l'avatar par défaut possible
- Aperçu en direct des titres et cosmétiques d'avatar avant validation
- Page Paramètres premium en 5 onglets (identité, apparence, préférences, visibilité, compte)
- Paramètres — onglet Compte affiche la date d'expiration (ou « Aucune limite »)
- Connexion — page d'identification dédiée au portail
- Connexion — indicateur de série de connexions et lien direct pour le mot de passe
- Salle de cinéma — marathon : avancement temps réel, film suivant verrouillé à 85 %
- Recherche — suggestions instantanées, recherches récentes, navigation clavier, raccourci Ctrl/Cmd+K
- Tickets — choix précis du film, série, saison ou épisode au signalement (ou hors médias)
- Tickets — page de détail repensée : aperçu visuel, avatars, badge admin, statut clair
- Tickets — fermeture auto après 7 jours d'inactivité, alerte admin à l'ouverture, filtres statut/source/type
- Centre d'aide intégré au menu avatar — 15 articles classés, recherche, lecteur plein écran
- Aide modifiable par les administrateurs — éditeur riche, sauvegarde auto, brouillons, corbeille 30 jours
- Chat — compteur de messages non lus persistant, historique chargé à l'ouverture, connexion temps réel maintenue
- Chat — bouton signalement animé puis verrouillé après envoi
- Notifications — admins et modérateurs voient les messages de chat signalés
- Notifications — un administrateur peut envoyer un message ciblé qui apparaît dans la cloche
- Classement mensuel — tous les utilisateurs visibles, comptes locaux et désactivés exclus
- XP et trophées cumulés dès l'activation du compte par un administrateur
- Trophées — 14 nouveaux trophées débloquables (sociaux, marathons, classiques, surprises)
- Trophées listes — deux familles Curateur et Bibliothécaire (5 paliers chacune)
- Crédits — nouvelle page partenaires accessible depuis le pied de page
- Mention légale ajoutée en pied de page
- Page introuvable — vraie 404 accessible avec retour au portail
- Accessibilité — lien « Aller au contenu principal » au focus clavier

### Changed
- Classement — refonte premium showcase : hero champion du mois, bandeau stats, top 100, podium enrichi
- Classement — avatar du 1er ne tourne plus, anneau or statique
- Cartes média — ruban diagonal « Disponible » retiré (le point vert suffit)
- Avatars — fond intérieur aligné au fond de page, silhouette plus présente, icône en remplacement de la lettre
- Crédit TMDB — bandeau compact sur une ligne, padding réduit
- Notifications — icônes harmonisées en lieu et place des emojis
- Accueil et profil — espacement réduit sur mobile
- Salle de cinéma — enchaînement de bandes-annonces avec transition noire, bouton Infos sur le trailer en cours
- Salle de cinéma — jaquette affichée à l'écran après le compte à rebours
- Demandes — auto-nettoyage des demandes disponibles après un délai (réglé par l'admin)
- Listes — pseudos anonymisés côté propriétaire et contributeurs
- Paramètres — onglet actif synchronisé avec l'URL (lien direct et refresh)
- Quoi de neuf aujourd'hui — Top 3 du mois aligné sur le widget Classement, votre position en 4ᵉ ligne hors podium
- Tickets — filtres allégés (pills statut, type, tri), filtre Source retiré
- Tickets — raccourci « Mes tickets » retiré du menu avatar (doublon de l'onglet Problèmes)
- URLs standardisées (anciens favoris à recréer)
- Barre du haut — roue crantée retirée (configuration côté admin)
- Barre du haut — bouton Tableau de bord devient une icône maison à droite des notifications
- Barre du haut — onglets décalés du logo
- Notifications — ouvrir la cloche marque tout comme lu (bouton « Tout marquer » retiré)
- Onglets internes harmonisés sur le style glass du reste de l'app
- Barre de navigation mobile — onglet actif encadre icône + libellé, onglet « Listes » ajouté
- Barre du haut mobile allégée — Tableau de bord, Listes, Calendrier, Administration regroupés dans le menu avatar
- Profil mobile — carte d'identité compactée (largeur, paddings, avatar réduits)
- Profil — halos tournants et pulsation brumeuse retirés (visuel allégé)
- Trophées — pulsation brumeuse retirée des cartes (halo coloré statique conservé)
- Voir tous les trophées — animations résiduelles retirées des lignes
- Trophées — XP de récompense réduit pour lisser la progression (XP déjà cumulé ajusté)

### Fixed
- Accueil — image de fond visible quand la bande-annonce ne démarre pas (au lieu d'un écran noir)
- Accueil — bandes-annonces : fondu noir cinématique entre deux trailers, prochain pré-chargé
- Accueil — taper la bande-annonce active/coupe le son (bouton son retiré)
- Hero « Récemment ajouté » — bande-annonce opaque en plein cadre, transitions alignées sur le hero principal, dégradés fondus avec la barre du haut
- Hero « Récemment ajouté » — bouton « Plus d'infos » désormais visible (rendu cassé corrigé)
- Hero « Récemment ajouté » — fin de bande-annonce passe au film suivant au lieu de boucler
- Mobile — barre du haut toujours opaque, nom « MediaKeeper » désormais affiché à côté du logo
- Mobile — espace réduit accueil, dropdown cloche non tronqué, crédit TMDB wrap propre
- Mobile — boutons demander, lecture, re-demander et ajout liste toujours visibles sur les jaquettes
- Mobile — voir tous les trophées en cartes compactes, tap pour déplier les détails
- Mobile — grille des trophées du profil limitée à 2 lignes par page (fluidité préservée)
- Mobile — effet d'avatar « couronne divine » et profil légendaire optimisés
- Quoi de neuf aujourd'hui — avatars et images remplissent leur cercle sur mobile, taille réduite sur grands écrans
- Quoi de neuf aujourd'hui — barre de défilement stylisée (gradient accent, fin du slab blanc)
- Modale Signaler un problème — dropdown média se ferme au clic ailleurs
- Profil public — avatar sans photo affiche l'icône silhouette
- Profil public — barre XP affiche le seuil du niveau suivant (au lieu du courant)
- Profil privé — page dédiée au lieu d'une erreur générique depuis le classement
- Toast trophée — ne se ré-affiche plus à chaque refresh
- Surprends-moi — erreurs intermittentes 500 sur clics rapides successifs corrigées
- Recherche — jaquettes des résultats s'affichent désormais correctement
- Carrousels — card « Voir plus » a les mêmes coins arrondis que les jaquettes adjacentes
- Page détails média — page ouverte en haut systématiquement
- Modale pseudo — plus de texte qui fuit en bas à gauche pendant la transition
- Demandes — passage automatique à « Disponible » et notification dès l'arrivée du média
- Top du mois — séries comptées 1 fois par utilisateur (plus de gonflage par épisodes)
- Top genres — chaque série compte une fois par genre
- Top du mois et genres — visionnages comptés à partir de 85 % de la durée
- Trophées — déblocage immédiat sur chat, demandes, tickets, avatar, événements
- Trophées — pourcentage global aligné sur les seuls trophées atteignables
- Tableau de bord — raccourci masqué pour les modérateurs sans accès backoffice
- Pastille de disponibilité — séries complètes ne s'affichent plus en « partiellement disponibles » après ré-import
- Articles d'aide — modifications conservées pendant la frappe
- Chat — salon par défaut créé automatiquement, fil fonctionnel dès la première ouverture
- Titres d'onglet du navigateur corrigés sur les pages Demandes
- Page Changelog — fond aligné sur le reste du module
- Popups cloche et calendrier — repositionnés juste sous l'icône sur grands écrans
- Barre du haut — rayon des coins du bouton calendrier et recherche aligné sur les autres icônes
- Liste des demandes admin — action sur une ligne ne renvoie plus en haut
- Création d'événement — clic à côté ne ferme plus la fenêtre, recherche limitée aux titres en bibliothèque
- Bandeau d'événement à venir — fond transparent, texte plus discret, collé sous la barre du haut
- Marque renommée « MediaKeeper » (K majuscule) partout dans l'interface

## [0.2.0] - 2026-04-20

### Added
- Overlay « Quoi de neuf aujourd'hui ? » : résumé quotidien du module Demandes avec nouveautés bibliothèque, événements à venir, classement du mois, quota de demandes, tickets ouverts, prochain trophée à décrocher et série de visionnages
- Menu avatar : nouvelle entrée « Quoi de neuf aujourd'hui ? » pour rouvrir le résumé à tout moment
- Admin demandes : saisie d'un motif au rejet d'une demande, affiché au survol du tag « Rejetée » côté utilisateur
- Listes de lecture personnelles : créer une liste, la rendre privée / publique / collaborative, ajouter les films et séries, exporter en JSON ou CSV, copier une liste publique, panneau déplié avec items, contributeurs et historique
- Nouveau bouton « Listes » dans la barre du haut, à droite du cœur
- Refonte visuelle premium des pages Demandes, Listes et Problèmes : rangées pleine largeur avec arrière-plan du média, barre de statut animée, avatar du demandeur, numérotation, filtres par type (films / séries), action rapide approuver / refuser / supprimer en icônes
- Clic sur la jaquette dans la liste des demandes ouvre la fiche du média
- Bouton « copier le titre » au survol des rangées
- Jaquettes : bouton « Ajouter à une liste » au survol, accroché au bord droit
- Fiche détaillée d'un média : bande-annonce YouTube inline dans le hero (plus de lightbox), nouveaux carrousels « Par le réalisateur », « Avec l'acteur principal » et « Dans la même franchise »
- Nouvelles pages Personne (filmographie filtrable réalisation / interprétation) et Franchise (liste ordonnée des films de la saga), accessibles depuis les crédits d'une fiche

### Changed
- Jaquettes : tags d'état affichés en bandeau diagonal, palette recalibrée (bronze, ardoise, indigo, émeraude, rouille)
- Accueil : chargement plus rapide, chaque rangée apparaît dès qu'elle est prête au lieu d'attendre la plus lente
- Onglet « À voir aussi » : section « Titres similaires » retirée (peu pertinente sur les nouveautés), recommandations étendues à 20 titres
- Demande supprimée par un admin : l'utilisateur peut immédiatement la soumettre à nouveau
- Refonte complète de la fiche détaillée : hero plein écran avec affiche, logos studios, score et popularité, certification d'âge, onglets Vue d'ensemble / Distribution / Extras & avis / À voir aussi
- Fiche détaillée enrichie : mots-clés, plateformes de streaming (FR), équipe clé (scénario, musique, photo, montage, production), équipe étendue (20 rôles), avis utilisateurs, extras (bande-annonces, teasers, making-of, coulisses), liens TMDB / IMDb / site officiel, bannière saga dédiée
- Tag « Rejeté » passé au rouge pour mieux se distinguer du tag « Demandée », libellé au masculin sur les jaquettes
- Menu avatar : entrée « Quoi de neuf » renommée « Changelog »

### Fixed
- Profil : section « Mes listes » désormais peuplée (elle restait vide à cause d'une erreur silencieuse)
- Export CSV d'une liste : colonnes titre, année et date d'ajout, fichier nommé d'après la liste
- Fiche média : bande-annonce affichée dans l'ordre langue utilisateur → anglais → langue originale, plus jamais manquante sur les titres étrangers
- Fiche média : synopsis affiché en anglais quand aucune traduction française n'existe, au lieu de « Aucun synopsis disponible »
- Items des listes : affiche, titre et année visibles (plus uniquement l'identifiant TMDB)
- Historique d'une liste : le titre du média ajouté ou retiré s'affiche désormais entre guillemets
- Tag diagonal d'état (« Rejetée x3 », « En cours »…) : contenu centré dans le bandeau, plus de débordement vers le bord de l'affiche
- Accueil : bandeaux diagonaux « Rejetée » et « Validée » affichent à nouveau leur libellé (ils apparaissaient vides)
- Bandeau « Rejetée xN » : libellé recentré quand le compteur x2/x3 est présent
- Jaquettes de l'accueil : les demandes rejetées affichent désormais le tag « Rejetée » et le bouton « Re-demander » (au lieu de repasser à « Demander » comme si rien ne s'était passé)
- Carrousels de la fiche détaillée (Distribution, Recommandations, Par le réalisateur, …) maintenant parfaitement alignés à gauche
- Barre d'onglets de la fiche média : ne reste plus figée en haut au scroll
- Profil : le bouton « Re-demander » d'une demande refusée ouvre désormais l'overlay de demande et passe en « Demandée » une fois la resoumission validée
- Fiche média : le bouton « Ajouter à une liste » ouvre un overlay avec les listes existantes (plus la page dédiée)
- Profil : carte « Vos genres » plus dense en Full HD — les tuiles internes (jour préféré, marathon, ratio…) s'affichent désormais en colonnes au lieu de s'empiler verticalement, alignant la hauteur avec « Trophées »
- Alignement des carrousels : titre et première jaquette désormais parfaitement calés sur le même axe, sur toutes les rangées
- Onglet « À voir aussi » : carrousels désormais alignés pleine largeur comme sur l'accueil
- Cartes de l'onglet « À voir aussi » : pastille de disponibilité, bouton « Lancer » et tags (nouveauté, visionné…) affichés comme sur l'accueil
- Bloc Saga de la fiche média : mêmes cartes interactives (pastille, lancer, demander, tags) que sur l'accueil
- Fiche média : les statuts « Approuvée / Refusée / Demandée / Disponible » sont maintenant affichés en tag sur la jaquette (sous l'âge), plus en bouton désactivé
- Fiche média : statut technique (« Returning Series », « Post Production »…) traduit en français

## [0.1.0] - 2026-04-18

### Added
- Popup « Quoi de neuf ? » dédié au viewer Demandes, distinct de celui de l'admin
- Bouton « Re-demander » sur les demandes refusées + badge x2/x3 indiquant le nombre de soumissions

### Changed
- Messages d'erreur du backend traduits côté interface plutôt qu'affichés en dur

### Fixed
- Statut d'une demande mis à jour instantanément après action admin sur toutes les pages
- Disponibilité d'un titre récemment ajouté refletée sous 1 minute au lieu de nécessiter un rechargement
- Quota mensuel et XP protégés contre la perte sous clics rapides
- Écran profil, bandes « Top année » et « À venir » chargent plus vite
- Page profil ne déborde plus horizontalement sur mobile quand les statistiques sont bien remplies
