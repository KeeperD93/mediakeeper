# Changelog

<!--
Section [Unreleased] : on accumule ici les petites modifications au fil du temps.
Quand on décide de publier, on remplace `[Unreleased]` par `[x.y.z] - YYYY-MM-DD`
et on met à jour APP_VERSION dans backend/api/changelog.py ainsi que la version
de frontend/package.json (un test vérifie qu'elles concordent).
Cette section est volontairement sans date pour ne pas être affichée aux utilisateurs.
-->

## [Unreleased]

### Changed
- Barre latérale — une nouvelle version s'annonce par une carte animée, jusqu'à l'ouverture de ses notes.

## [1.0.0-rc.11] - 2026-12-28

### Action
- Avant la mise à jour — faites une sauvegarde complète : la base de données change beaucoup.
- Utilisateurs — « Synchroniser les ID Emby » à relancer une fois, puis « Liens Emby à vérifier » à régler s'il s'ouvre.
- Portail — un administrateur entre avec son mot de passe MediaKeeper.
- Connexion — tout le monde se reconnecte une fois après cette mise à jour.
- Connexion — `JWT_EXPIRE_MINUTES` ne règle plus que la case décochée : remettez 60 si vous l'aviez augmenté.
- Portail — pays à choisir dans ses paramètres, sauf si sa langue est le français (France d'office).
- Trophées et XP — à lancer une fois, portail en maintenance : Configuration › Debug › Maintenance › Recalcul complet.
- Confidentialité — votre texte ne parle pas des sondages : ajoutez-y les réponses des membres.

### Added
- Actualités — épingler une actualité, repérée dans la liste.
- Actualités — donner une image à une actualité en collant son adresse, avec aperçu.
- Actualités — sondages : réponses à choisir ou à écrire, anonymes ou non, public, durée, résultats, historique.
- Planificateur — tâche « XP des sondages » : verse à la fin l'XP des sondages aux noms cachés.
- Statistiques — l'historique d'un titre recréé après un renommage est rattaché, seul ou à la demande.
- Outils de debug — recalcul complet des trophées et de l'XP : simulation, sauvegarde, annulation pendant 30 jours.
- Statistiques — après un import d'historique, le recalcul complet donne les trophées qu'il prouve.
- Outils de debug — catalogue des trophées : comment obtenir chacun, qui l'a, progression d'un membre.
- Events XP — un bonus peut se limiter aux titres de bibliothèques choisies, même renommées ensuite.
- Maintenance — jours de pause : déclarer une coupure, qui ne casse plus les séries.
- Notifications poussées — nouvel onglet : interrupteur d'instance, adresse de contact, état de la chaîne.
- Statistiques — Outils : réparer les genres des épisodes déjà enregistrés.
- Paramètres du portail — interrupteur, allumé d'avance : cacher les titres sans aucun genre.
- Pays de l'installation — choisi dans l'assistant, qui devine le vôtre, ou dans les paramètres du portail.
- Portail — clé TMDB manquante ou pays à choisir : signalés dans la cloche et sur son accueil.
- Sécurité — un bandeau prévient quand l'instance répond sans chiffrement.
- Sécurité — bouton « Purger » : vider les tentatives de connexion de plus de 90 jours.
- Planificateur — tâche « Annonces du portail » : actualité parue, nouvelle version, accès bientôt terminé.
- Planificateur — tâche « Résumé du jour des notifications », envoyé à l'heure choisie par chaque membre.
- Planificateur — tâche « Vérifier les comptes Emby » : déconnecte du portail un membre bloqué ou supprimé dans Emby.
- Planificateur — tâches « Notifications de progression », « Notifications d'arrivée en bibliothèque » et « Rappels des soirées ciné ».
- Maintenance — l'activer prévient les membres ; modifier son texte ne prévient personne.
- Modération — traiter un signalement d'un membre (remontée, message du chat, titre adulte) le prévient.
- Cloche du portail — administrateurs prévenus : demande à valider ; doublon et problème de Santé trouvés par l'analyse, compte expiré.
- Problèmes — la réponse d'un membre sur son problème prévient les administrateurs, cloche et téléphone.
- Téléphone — équipe prévenue : demande à valider, nouveau problème, message de chat signalé, page Santé.
- Contenus adultes — nouvel onglet : valider ou refuser les titres signalés, annoncés dans la cloche.
- Instance de test — déclarée comme telle (`MK_INSTANCE_ROLE`), elle n'agit plus d'elle-même sur Emby ni les membres, et garde sa propre connexion.
- Utilisateurs — « Relier à un compte Emby » depuis la fiche d'un membre, même repris à un autre, noté au journal.
- Portail — fiche d'un titre : voir qui l'a regardé, jusqu'où et combien de fois (administrateurs).
- Connexion — « Se souvenir de moi », cochée d'avance : 90 jours après la dernière visite ; décochée, 1 heure.

### Changed
- Identité visuelle — nouveau logo et nouvelle bannière, icônes de l'application refaites.
- Identité visuelle — le nom « MediaKeeper » reprend les deux couleurs de la bannière.
- Tableau de bord — widget du classement aligné sur la page Classement.
- Statistiques — série de jours dès 5 min regardées ; musique, livres audio et direct exclus.
- Télévision en direct — ne compte pas dans le temps regardé, l'XP ni les jours d'affilée.
- XP de visionnage — 20 XP par heure de titre vu en entier, au lieu de 10 par film et 3 par épisode.
- XP du jour — 10 XP au lieu de 2, à la première visite du portail (« Première visite du jour » dans l'historique XP).
- Aide — articles XP, classement et quotas, si personne ne les a modifiés : « visite » remplace « connexion ».
- Problèmes — le mot « ticket » laisse la place à « problème », tableau de bord compris.
- Quota de demandes automatique — compte les jours de visite, même sans se reconnecter.
- Portail — trophées secrets : nom et icône visibles, description et progression cachées jusqu'au déblocage.
- Planificateur — « Scan de la watchlist » : sans lui, ou sans clé TMDB, les trophées de saison ou de série entière ne se gagnent plus.
- Portail — trophées : règles et textes revus, chacun se gagne quand son texte le dit ; seul le recalcul complet en reprend.
- Portail — trophées : sans aucune série, ou sans TMDB, le 100 % ne demande plus ceux qui en ont besoin.
- Outils de debug — retirer ou réinitialiser un trophée de saison ou de série oublie aussi les séries déjà finies.
- Outils de debug — trois onglets ; donner ou retirer un trophée ou de l'XP dit son effet avant de confirmer.
- Portail — « Quoi de neuf aujourd'hui ? » refondu : actualités en tête, vue compacte, alerte d'expiration, « Pour vous ».
- Paramètres du portail — contenu adulte autorisé : demandable seulement par les membres qui ne le masquent pas.
- Déconnexion — le serveur ferme la connexion de cet appareil ; les autres restent connectés.
- Sécurité — un nom ou une adresse bloqués perdent aussi les pages déjà ouvertes, en une minute environ.
- Sécurité — un nom bloqué sur le portail le ferme aussi à un administrateur, qui garde son tableau de bord.
- Utilisateurs — une date de fin d'accès s'applique à l'heure dite, sans attendre la tâche planifiée.
- Maintenance — les membres passent sur la page d'attente en une minute environ, puis reviennent seuls au portail.
- Doublons — la recherche prend beaucoup moins de mémoire sur une grande bibliothèque.
- Réseau — le cache d'images garde 2 Go au plus, jusqu'à ce qu'on le vide.
- Changelog — nouvelle présentation : actions à faire d'abord, rubriques, recherche, une version à la fois.

### Fixed
- Statistiques — importer un historique n'ajoute que les jours que MediaKeeper n'a pas relevés.
- Statistiques — l'import accepte aussi les sauvegardes au format .jsonl.
- Statistiques — import : lectures rangées à l'heure où elles ont commencé, musique plus prise pour un film.
- Statistiques — l'import n'invente plus de bibliothèque « Films », « Séries » ou « Musique ».
- Statistiques — les films importés ont leurs genres, repris du serveur ou de TMDB.
- Statistiques — un genre nommé en deux langues ne compte plus pour deux.
- Statistiques — la langue notée est celle qu'on écoute, et les sous-titres ceux qu'on affiche.
- Statistiques — un nom d'appareil, de titre ou de genre trop long est raccourci.
- Sauvegardes — le guide restaure une sauvegarde plus ancienne sur une installation déjà mise à jour.
- Sauvegardes — « Par nombre » garde N complètes avec la base et N sans ; la dernière avec la base reste toujours.
- Discord — les annonces suivent la langue par défaut de l'instance tant qu'aucune n'est choisie.
- Assistant d'installation — la langue choisie devient aussi celle du portail et des annonces.
- Langue — un navigateur ni en français ni en anglais ouvre MediaKeeper en anglais.
- Discord — une annonce en anglais dit « Season 3 », plus « Saison 3 ».
- Gestionnaire — déplacer, extraire ou fusionner n'écrase plus aucun fichier sans votre accord.
- Gestionnaire — un remplacement ou un déplacement interrompu ne fait plus perdre de fichier.
- Gestionnaire — un élément en cours de déplacement ne peut plus être renommé, remplacé ni supprimé.
- Gestionnaire — supprimer, déplacer ou renommer un raccourci ne touche plus à l'original.
- Gestionnaire — un onglet entier ou le dossier des sauvegardes ne peut plus être supprimé, déplacé ni renommé.
- Gestionnaire — supprimer, déplacer, extraire ou renommer ne touche que ce qui a été choisi, même si la liste change.
- Gestionnaire — tant que des noms sont proposés, Suppr ne supprime aucun fichier et Retour arrière garde le dossier.
- Gestionnaire — les noms proposés à des fichiers partent avec leur dossier, et ceux montrés sont ceux envoyés.
- Gestionnaire — « Générer les noms » suit le numéro de chaque fichier ; un nom deviné porte un « ? ».
- Gestionnaire — « Organiser les dossiers » refuse deux noms identiques ; réunir deux dossiers demande votre accord.
- Gestionnaire — un dossier plein ou illisible n'est plus dit vide.
- Gestionnaire — un onglet peut porter un nom dans tous les alphabets.
- Gestionnaire — titres et dossiers de saison dans la langue de l'interface, tant qu'aucune n'est choisie.
- Administration en anglais — tailles, espace libre, nombre de lectures et « 7j » ne restent plus en français.
- Gestionnaire — la question de suppression nomme ce qui part et compte les fichiers des dossiers.
- Gestionnaire — annuler un déplacement ou un renommage ne touche plus un fichier arrivé depuis à sa place.
- Gestionnaire — un déplacement, un renommage ou une suppression en échec dit pourquoi.
- Gestionnaire — « Informations » reconnaît le Dolby Vision.
- Apparence — l'enregistrer n'efface plus vos choix du portail (résumé déjà vu) ni votre langue.
- Apparence — la description ne parle plus d'une couleur d'accent.
- Planificateur — une tâche coupée par un arrêt ne reste plus « en cours » : elle peut être relancée.
- Doublons — les règles listent les fichiers avant de supprimer et vérifient d'abord la version gardée.
- Doublons — épisodes, parties ou durées différents : signalés, les règles n'y touchent pas.
- Doublons — la dernière version d'un titre reste toujours ; un refus dit pourquoi, et quoi régler.
- Sous-titres — retirer plusieurs pistes n'enlève que les pistes choisies ; la copie de secours est indiquée.
- Sous-titres — une question prévient si le retrait raccourcit la langue d'une piste gardée, comme « français (France) ».
- Doublons et retrait de pistes — un fichier en cours de déplacement ou de renommage n'est plus touché.
- Sous-titres — remplacer ou supprimer un fichier de sous-titres demande confirmation.
- Sous-titres — un film ne liste plus les fichiers de sous-titres d'un autre titre.
- Sous-titres — un téléchargement décalé affiche de nouveau l'alerte et sa correction.
- Sous-titres — téléchargement automatique : un sous-titre néerlandais, tchèque, roumain ou grec déjà là n'est plus repris.
- Sous-titres — téléchargés même si Emby voit les dossiers sous un autre chemin, à côté du bon fichier seulement.
- Sous-titres — une piste n'est plus retirée d'une autre version du film rangée sous le même nom.
- Sous-titres — téléchargement automatique : tout ce qui arrive est regardé une semaine, les plus récents d'abord.
- Sous-titres — aucun téléchargement perdu quand le dossier refuse l'écriture ; chaque échec dit sa raison.
- Sous-titres — l'historique se filtre par toutes les langues qu'il contient.
- Sous-titres — la bibliothèque ne prend plus des sous-titres en images pour du texte, comme la recherche.
- Sous-titres — bibliothèque filtrée et recherche de pistes : le nombre de résultats et de pages est le vrai.
- Sous-titres — la bibliothèque s'affiche aussi sur un très grand écran, en 4K par exemple.
- Sous-titres — un épisode gardé en deux fichiers compte une fois sur la carte de sa série.
- Santé — une analyse coupée au milieu le dit, et n'oublie plus les problèmes des titres non relus.
- Santé — les résultats d'une ancienne version s'ouvrent tous, et la liste va jusqu'au bout.
- Santé — l'analyse que vous lancez est suivie jusqu'au bout, et son échec est dit.
- Planificateur — une tâche en échec réessaie après quelques minutes, base injoignable comprise ; sa ligne l'indique.
- Alertes — une panne qui dure n'en envoie qu'une par tâche, et n'en cache plus une autre.
- Planificateur — la barre d'avancement d'une tâche longue s'affiche, dès « Lancer ».
- Planificateur — plus rien ne dépasse sur un petit téléphone.
- Planificateur — une tâche ne peut plus s'arrêter en route sans le dire.
- Planificateur — scan d'index Emby : au-delà de 10 000 films ou séries, tout est lu.
- Bonus d'XP — seules les actions qui rapportent sont proposées.
- Bonus d'XP, Mise en avant, Configuration — un enregistrement raté est annoncé, l'écran revient comme avant.
- Actualités et bonus d'XP — les fenêtres s'utilisent entièrement au clavier, et défilent sur téléphone.
- Fiche joueur — l'historique des points ne peut plus afficher un total négatif.
- Suivi — une analyse lancée pendant une coupure d'Emby ou de TMDB ne vide plus la liste.
- Suivi — le calendrier des sorties ne perd plus des séries en silence quand Emby ne répond pas.
- Suivi — les dates de sortie ne sont plus affichées un jour trop tôt en Amérique.
- Suivi — la recherche d'un titre répond dans votre langue.
- Tableau de bord — le fil d'activité nomme les titres, quelle que soit la langue d'Emby.
- Recherches, exclusions et tris — une majuscule accentuée, grecque ou cyrillique ne gêne plus.
- Utilisateurs — filtrer par une étiquette accentuée trouve ses membres.
- Utilisateurs, actualités et bonus d'XP — rôle « Administrateur », onglet choisi et étiquettes redeviennent lisibles.
- Suivi — un épisode qu'Emby annonce sans en avoir le fichier n'est plus compté comme présent.
- Suivi — une série qu'Emby ne relie pas à TMDB est suivie aussi, si son titre est reconnu.
- Portail — un titre accentué venu d'un Mac est reconnu, et ne manque plus au catalogue.
- Suivi — la page montre la dernière analyse automatique, et la garde quand un fichier est remplacé.
- Suivi — un épisode annoncé sans date est « à venir », et non plus « manquant ».
- Suivi — une longue analyse ne finit plus en erreur : la page la suit, puis se met à jour seule.
- Suivi — la page ne dit plus « Aucun scan disponible » pendant qu'elle s'ouvre.
- Menu de gauche — les pastilles ne gardent plus un chiffre périmé quand le serveur ne répond pas.
- Actualités — type de chaque ligne traduit dans la liste.
- Aide — un article de départ modifié n'est plus recréé ; un double que personne n'a modifié va à la corbeille.
- Aide — un article de départ jamais modifié se met à jour tout seul à chaque version, même rouvert dans l'éditeur.
- Aide — un article de départ supprimé définitivement ne revient plus au redémarrage.
- Aide — supprimer un article se confirme dans l'application, plus dans une fenêtre du navigateur.
- Portail — ouverture immédiate pour un administrateur, sans la pause d'un tiers de seconde.
- Actualités — un enregistrement refusé dit pourquoi, la fenêtre reste ouverte pour corriger.
- Actualités — une suppression qui échoue le dit, au lieu d'annoncer une réussite.
- Barre d'XP — même pourcentage dans le résumé du jour et le profil.
- Notifications — en-tête au nom de la page, barre à la bonne durée, message entier sur petits téléphones.
- Textes — deux-points à la bonne place en français et en anglais.
- Carrousels, défilements et compteurs — instantanés avec « Réduire les animations ».
- Planificateur et alertes — erreurs résumées par leur type, le détail reste dans les journaux.
- Journaux — un fichier est rangé aussi à 50 Mo, sous ses vraies dates, et le suivant se remplit bien.
- Journaux — le détail d'une erreur passe par le même masquage des clés et mots de passe que son message.
- Paramètres — une espace ou un retour à la ligne collé avec une clé d'API est retiré.
- Statistiques — Outils : supprimer une exclusion retire bien celle affichée.
- Statistiques — un chargement raté est signalé, les cartes de lecture proposent de réessayer.
- Tableau de bord — un chiffre qui ne se charge pas est un tiret, plus un 0 ni une carte grise.
- Outils de debug — « Lancer la vérification » compte aussi les trophées accordés avant une erreur.
- Nombres — écrits dans la langue de l'application, plus dans celle du navigateur.
- Niveaux — niveau 1 partout dès 0 XP, barre qui avance aussitôt.
- Reconnexion — « Reconnexion au serveur… » ne s'affiche plus à tort quand beaucoup de pages sont ouvertes.
- Fuseau horaire — XP du jour, quota du mois et Top 20 le suivent aussi.
- Sécurité — la limite de demandes par visiteur s'applique à tout le serveur.
- Sécurité — chat : la limite de 30 messages par minute se compte par membre, tous salons confondus.
- Connexion — le navigateur remplit le nom et le mot de passe enregistrés.
- Connexion — animations coupées avec « Réduire les animations ».
- Connexion — un double appui n'ouvre plus deux sessions, Entrée relance après un refus.
- Connexion — se connecter quand Emby est lent ne fait plus attendre les membres déjà connectés.
- Emby ou TMDB lents — ouvrir une page qui les interroge ne fait plus attendre les autres.
- TMDB, Discord et notifications — si une adresse du service ne répond pas, la suivante est essayée.
- Statistiques — temps de visionnage : lecture coupée en début de titre plus comptée jusqu'au bout.
- Statistiques — série de jours : un appareil éteint au début d'un titre non vu ne compte plus.
- Statistiques — médiathèques : taille et nombre de titres gardés quand Emby ne répond pas.
- Statistiques — une médiathèque renommée garde ses lectures, même celles de titres disparus.
- Statistiques — une médiathèque nommée en japonais, en russe ou en grec garde ses propres lectures.
- Cloche des notifications — message de chat signalé traduit, pastille comprise.
- Cloche — supprimer un message signalé depuis le chat du portail règle aussi son signalement.
- Cloche — les lecteurs d'écran disent son nom et combien de notifications attendent.
- Utilisateurs — « Envoyer une notification » : message entier dans la cloche, titre sur les appareils du membre.
- À propos — le point suit directement chaque lien.
- Portail — âge conseillé, « Où le voir en streaming » et plateformes du pays choisi, plus ceux de la France ou d'un autre.
- Portail et Discord — titres traduits d'après la langue réelle de chaque bibliothèque d'Emby.
- Assistant d'installation — TMDB : sans cette clé, le portail reste vide, et c'est dit.
- Signalement — compteur de la description sur sa vraie limite (1 500), envoi bloqué avant toute coupure.
- Utilisateurs — historique XP : rangé par date, retraits en « -20 XP », l'XP vraiment retirée, aucune ligne si l'XP ne bouge pas.
- Événements bonus — XP arrondie au plus proche, les moitiés vers le haut.
- Outils de debug — « Réinitialiser pour tous » ne reprend que l'XP donnée par le trophée.
- Outils de debug — un trophée regagné après avoir été retiré est bien enregistré.
- Outils de debug — un trophée secret se trouve par son nom ; menus corrigés sur téléphone.
- Outils de debug — trophées comptés en UTC : sauvegarde impossible et résultat incertain signalés, trophée regagné annoncé.
- Portail — trophées secrets : ils se gagnent quelle que soit la langue des fiches Emby (clé TMDB nécessaire).
- Portail — « Demandé par » affiche le pseudo, plus le nom de connexion (« vous » pour vos demandes).
- Portail — Événements : le pseudo remplace le nom de connexion (invités, créateur, notifications).
- Portail — Événements : plus d'erreur en répondant à l'invitation d'un organisateur supprimé.
- Portail — bandes-annonces, photos et téléchargements lus lentement ne bloquent plus l'application.
- Utilisateurs — renommer un membre avec un pseudo déjà porté est refusé.
- Utilisateurs — un administrateur repassé membre ne montre plus son nom de connexion.
- Utilisateurs — réinitialiser un pseudo n'efface plus le texte en cours de saisie dans la fiche.
- Boutons « Copier » — ils marchent aussi en http, ou disent que la copie a échoué.
- Utilisateurs — un accès prolongé au moment où il se ferme reste ouvert.
- Utilisateurs — un accès terminé se ferme même si Emby ne donne pas la liste des appareils.
- Utilisateurs — « Emby désactivé » suit ce qui est changé dans Emby, où un accès terminé se ferme toujours.
- Utilisateurs — journal : l'expiration d'un compte n'est plus répétée à chaque vérification.
- Administrateurs — pseudo gardé partout, suivi d'une icône « Administrateur » ; s'il n'a jamais été confirmé, le portail le demande.
- Administrateurs — un pseudo réinitialisé avant cette mise à jour est à rechoisir.
- Administrateurs — un nom à majuscule accentuée, comme « Élodie », est accepté.
- Administrateurs — la première entrée sur le portail ne donne plus d'erreur.
- Statistiques — les épisodes retiennent le genre de leur série (genres, trophées, recommandations).
- Utilisateurs — import ou lecture : un nom déjà pris est ignoré, plus de compte en double.
- Utilisateurs — import : un compte Emby resté relié à un compte local est de nouveau proposé.
- Utilisateurs — créer un administrateur signale aussi un utilisateur Emby au même nom accentué.
- Utilisateurs — import : bien plus rapide, et plus personne n'attend pour se connecter pendant ce temps.
- Utilisateurs — un membre créé à la main devient un compte Emby à sa connexion : XP et trophées comptent.
- Utilisateurs — « Synchroniser les ID Emby » corrige les photos, montre les liens à changer ou partagés et attend votre accord.
- Utilisateurs — fenêtres sur téléphone : croix plus grande, ligne touchée qui ne reste plus éclairée.
- Confidentialité — un compte effacé sur demande n'est plus réenregistré.
- Fenêtres superposées — Échap ne ferme que celle du dessus, confirmations comprises.
- Confirmations — la touche Tab y reste, puis le clavier reprend sa place.
- Session expirée — un envoi qui n'est pas parti n'annonce plus une réussite.
- Déconnexion — la page se recharge : la cloche et les compteurs y sont ceux du compte suivant.
- Redémarrage du serveur — les pages ouvertes se rechargent, sans déconnecter personne.
- Portail — s'ouvre même quand l'heure de la visite ne peut pas être enregistrée.
- Connexion — réussie juste après une mise à jour, elle n'affiche plus « Connexion impossible ».
- Mises à jour — à partir de la suivante, la nouvelle version s'affiche au premier chargement de la page.
- Mises à jour — une longue mise à jour de la base ne fait plus dire à Docker que le conteneur est malade.
- Conteneur — si un programme s'arrête sur une erreur, la base de données est fermée proprement.
- Mot de passe — un changement refusé dit quelle règle n'est pas respectée.
- Retour du navigateur — la page d'un compte ne revient plus après sa déconnexion.
- Déconnexion — annoncée seulement une fois confirmée par le serveur, sinon un message invite à réessayer.
- Connexion — réussit aussi quand la mémoire du navigateur est pleine.
- Connexion — un refus dit que le compte est peut-être désactivé, et qui contacter.
- Connexion — un compte s'ouvre avec le compte Emby qui lui est relié.
- Connexion — un nom à majuscule accentuée se tape aussi en minuscules.
- Connexion — deux comptes au même nom, à une majuscule près, peuvent de nouveau se connecter.
- Session — un serveur occupé un instant n'oblige plus à se reconnecter.
- Titre bloqué — quitte aussitôt les tendances et les populaires, sans entraîner la série de même numéro.
- Fenêtre après une mise à jour — toutes les actions à faire s'affichent, plus seulement les cinq premières.
- Fenêtres et menus — le fond redevient flou : la page derrière ne se lit plus à travers.
- Planificateur — l'explication d'une tâche éteinte s'affiche devant les autres lignes, bien lisible.
- Planificateur — la page se met à jour seule quand une tâche démarre ou réessaie.
- À propos — licence de FFmpeg corrigée (GPLv2+).

## [1.0.0-rc.10] - 2026-11-11

### Action
- Fuseau horaire — à choisir dans Paramètres → Général, sinon les heures restent décalées.
- Proxy inverse — réglage des proxys à refaire, voir le guide de déploiement.
- Mode Confidentialité — politique à relire (ce qui reste après une suppression).

### Added
- Paramètres — fuseau horaire de l'instance, prérempli avec celui du navigateur.
- Assistant d'installation — langue et fuseau horaire choisis en premier.
- Outils de debug — retrait des trophées comptés en UTC.

### Changed
- Classement du portail — activité seule : trophées et XP donné par un admin exclus.
- Tableau de bord — widget Classement : niveau et trophées du mois.
- Statistiques — jours, heures et records comptés dans le fuseau horaire de l'instance.
- Statistiques — Streak : plus remis à 0 le matin.
- Utilisateurs — tout compte Emby gagne XP et trophées jusqu'à sa désactivation (case « sans connexion » retirée).
- Utilisateurs — statut « Jamais activé » ou « Désactivé » au lieu de « Inactif ».
- Utilisateurs — « Créer un administrateur » remplace « Créer un utilisateur » (mot de passe provisoire).

### Fixed
- Statistiques — temps de visionnage juste : lecture coupée non comptée, plus de sous-comptage.
- Statistiques — Pic : « — » au lieu d'un « h » seul sans aucune lecture.
- Statistiques — sessions interrogées seulement quand la page est affichée.
- Statistiques — import d'historique : nouvel import et purge bloqués pendant l'envoi.
- Planificateur — un changement qui échoue affiche sa raison.
- Planificateur — intervalle modifié ailleurs repris au retour sur l'onglet.
- RGPD — compte effacé jamais recréé, ses lectures Emby plus enregistrées.
- RGPD — compte effacé : photo supprimée, nom retiré des remontées, blacklist et journal admin.
- Outils de debug — liste des joueurs traduite, échec de chargement signalé.
- Outils de debug — « Lancer la vérification » : comptes locaux ignorés, plus d'arrêt sur erreur.
- Paramètres — menu Langue nommé pour les lecteurs d'écran.
- Notifications — « Ne pas déranger » suit le fuseau horaire choisi.
- Sécurité — IP derrière un proxy : adresse fournie par le visiteur ignorée.
- Sécurité — blocage manuel d'un nom : appliqué quelle que soit la casse.
- Sécurité — listes toujours à jour (bouton Actualiser) et erreurs affichées.
- Sécurité — blocage manuel : adresse vérifiée, confirmation avant « Bloquer IP ».
- Sécurité — un blocage manuel n'est plus écrasé par un blocage automatique.
- Sécurité — « Débloquer » libère vraiment la personne, adresse liée comprise.
- Sécurité — échecs annulés : étiquette « Sans effet », expliquée par une infobulle.
- Connexion — trois vrais essais par nom, remis à zéro après une connexion réussie.
- Connexion — messages clairs : attente affichée, serveur média injoignable, compte inactif.
- Connexion — double appui ou Entrée maintenue : un seul essai compté.
- Sécurité — compte admin bloqué 10 min après 3 erreurs.
- Sécurité — connexion : rien n'est révélé sur un compte avant son mot de passe.
- Connexion — erreur serveur évitée quand l'enregistrement de la connexion échoue.
- Connexion — erreur serveur évitée quand l'expiration d'un compte échoue.
- Sécurité — connexion : une requête trafiquée ne remplit plus le journal.
- Logs (admin) — une ligne avec un caractère invalide n'est plus perdue.
- Sécurité — le navigateur retient le nouveau mot de passe après un changement.
- Sécurité — sur téléphone : fenêtre de blocage en bas, champs à taille tactile.
- Sécurité — règles du mot de passe complètes (12 caractères différents).
- Sécurité — clé de chiffrement de nouveau lisible après un changement de PUID.
- Sécurité — démarrage : lien piégé à la place d'un dossier de /data ignoré.
- Démarrage — message clair si /data refuse les changements de propriétaire.
- Affiches — cache d'images utilisable après un changement de PUID.
- Utilisateurs — « Jamais connectés » ne liste plus les membres déjà venus.
- Planificateur — tâches et cache à jour au retour sur l'onglet.
- Planificateur — bouton « Défaut » : durée traduite dans l'infobulle.
- Utilisateurs — « Synchroniser les ID Emby » ne relie plus un compte local.
- Sécurité — mot de passe provisoire : portail et chat fermés jusqu'à son changement.
- Tableau de bord — classement du portail sans les profils privés.
- Utilisateurs — onglet Audit : actions de debug affichées en clair.
- Sauvegardes — restauration vraiment enregistrée, réglages remis comme à la sauvegarde.
- Sauvegardes — restauration refusée si ses secrets sont illisibles, secrets ignorés signalés.

## [1.0.0-rc.9] - 2026-10-23

### Added
- Mises à jour — nouvelle version signalée dans la barre latérale (désactivable).
- Demandes — refus possible d'une demande déjà approuvée, avec motif.
- Demandes — confirmation avant de marquer disponible un titre introuvable dans Emby.
- Demandes — disponibilité annulable (retour en Approuvée, sans nouvelle notification).
- Demandes — interrupteur pour masquer les disponibles dans « Tous les statuts » (mémorisé).

### Changed
- Demandes — disponibles archivées au lieu d'être supprimées, passages manuels compris (totaux conservés).
- Demandes — page compacte sur téléphone, filtres en listes déroulantes.
- Blacklist — le déblocage conserve les refus dans les totaux.
- Sauvegardes — base de données incluse par défaut dans une sauvegarde manuelle.
- Statistiques — temps de visionnage mesuré en continu, pauses et lecteurs inactifs exclus (historique recalculé).
- Statistiques — la musique ne compte plus dans le temps de visionnage des utilisateurs.
- Statistiques — la réparation des médiathèques s'ouvre en panneau du bas sur téléphone.
- À propos — titre plus grand sur tablette et ordinateur, liens plus lisibles.

### Fixed
- Demandes — passage automatique en Disponible, même sans notifications Discord.
- Demandes — jaquettes manquantes rétablies, sans fausser les compteurs de la semaine.
- Demandes — carte Disponibles : total cumulé corrigé.
- Demandes — file plus sûre : action en cours visible, double clic ignoré, échecs signalés.
- Demandes — un statut renvoyé à l'identique ne notifie plus le demandeur.
- Demandes — filtres et tri nommés pour les lecteurs d'écran, bouton « Marquer disponible ».
- Demandes — plus de zoom à l'ouverture des menus sur téléphone.
- Demandes — copie du titre : visible au clavier, masquée quand le navigateur l'interdit.
- Demandes — file aux couleurs du portail après connexion (pastilles actives avec halo).
- Mise en avant — images conservées quand le cache d'images est activé.
- Sauvegardes — restauration : parties cochées restaurées, même depuis un fichier, puis listées.
- Sauvegardes — sauvegarde incomplète signalée, sans purge des sauvegardes complètes.
- Sauvegardes — sauvegarde interrompue : plus d'archive tronquée, fichiers temporaires effacés après 24 h.
- Sauvegardes — l'application reste réactive pendant une sauvegarde ou une restauration.
- Sauvegardes — un libellé accentué ne rend plus la sauvegarde introuvable.
- Sauvegardes — échecs expliqués, rétention hors limites refusée, plus d'« Erreur réseau » générique.
- Sauvegardes — écran et liste fiables (rechargement après échec, sauvegarde disparue entre-temps).
- Sauvegardes — réglage de rétention à taille tactile et nommé pour les lecteurs d'écran.
- Statistiques — « plus vus » classés au temps de visionnage, « populaires » au nombre de spectateurs.
- Statistiques — « Top visionnage » suit la période choisie.
- Statistiques — Outils : erreurs claires, « Réessayer » pour les exclusions, boutons en bas des cartes.
- Statistiques — Outils et réparation plus accessibles (clavier, lecteurs d'écran, téléphone, animations réduites).
- Statistiques — suppression d'une médiathèque : un échec est désormais signalé.
- Statistiques — flèches de tri en blanc, boutons de période traduits en anglais (7d au lieu de 7j).
- Remontées — vos signalements depuis le portail partent directement, sans validation.
- Remontées — la page concernée suit la page en cours (bouton « Page actuelle »).
- Remontées — fenêtre plus accessible, échecs expliqués, plus de zoom sur téléphone.
- Modération des remontées — erreurs claires, bouton « Réessayer » si la liste échoue.
- Chat — déconnexion forcée, fin de session ou accès retiré : plus aucun message reçu (30 s max).
- Chat — un appareil figé ne bloque plus les messages des autres ni le serveur.
- Utilisateurs — déconnexion forcée et nouveau mot de passe coupent aussi l'accès admin (refusés sur soi).
- Mot de passe — le changer ferme aussi le portail sur vos autres appareils.
- Sécurité — cookies de connexion anormalement longs refusés sans être analysés.
- Sécurité — chat : 10 connexions simultanées max par compte, envois géants refusés.
- Sécurité — sessions révoquées sans faille au changement de mot de passe et à l'expiration.
- Erreurs — messages lisibles et traduits (saisie refusée, démarrage, erreur serveur, trop de tentatives).
- Confirmations — en file d'attente, sans validation involontaire (double clic, touche Entrée).
- Fenêtres — Maj+Tab reste dans la fenêtre ouverte.
- Notifications — menus : flèche dégagée du texte, plus de zoom sur téléphone.
- Barre latérale — effets de survol corrigés sur écran tactile (animations réduites respectées).

## [1.0.0-rc.8] - 2026-10-11

### Changed
- Modération des remontées — accessible depuis la fenêtre de signalement.
- Statistiques — la réparation ouvre un rapport détaillé (résolus, non résolus, erreurs).

### Fixed
- Sauvegardes — la limite de rétention s'applique aussi juste après une sauvegarde manuelle.
- Statistiques — noms de bibliothèque corrigés ; intros vidéo exclues du suivi.
- Dépendances — mises à jour pour corriger des vulnérabilités tierces.
- Interface — contrôles natifs (listes, calendriers, défilement) affichés en thème sombre.
- Fenêtres et menus — fond aligné sur le thème (cloche, compte, statistiques, gestionnaire…).
- À propos — liste des technologies corrigée.

## [1.0.0-rc.7] - 2026-07-07

### Added
- Remontée de bugs — signalez bugs/suggestions vers un salon Discord (réglages admin).
- Modération des remontées — file pour éditer, valider ou refuser les signalements, avec cloche et badge « en attente ».
- Planificateur — purge automatique des remontées refusées (délai configurable).

## [1.0.0-rc.6] - 2026-06-30

### Added
- Média Manager — réordonner les onglets par glisser-déposer.

### Changed
- Utilisateurs (admin) — pseudo aléatoire affiché pour les comptes sans pseudo choisi ; compte administrateur libellé « Administrateur ».

### Fixed
- Média Manager — ouverture toujours sur l'onglet le plus à gauche.

## [1.0.0-rc.5] - 2026-06-30

### Added
- Planificateur — scan d'index Emby (ajouts récents + complet), délai configurable.
- Portail — langue par défaut du portail configurable (réglages admin).
- Portail — réglage pour autoriser les demandes de contenu adulte (désactivé par défaut).
- Demandes — navigation par pages avec choix du nombre affiché (10/25/50/100).
- Problèmes (admin) — file de tickets paginée (10/25/50/100).
- Utilisateurs portail (admin) — liste paginée (10/25/50/100).
- Actualités (admin) — bouton « Charger plus » au-delà des 20 récentes.
- Utilisateurs portail (admin) — audit de la fiche : « Charger plus » au-delà de 100 entrées.
- Utilisateurs portail (admin) — fiche : « Charger plus » sur activité, trophées (XP) et sécurité.
- Utilisateurs portail (admin) — quota de demandes par membre, manuel ou automatique.
- Utilisateurs portail (admin) — quota auto ajusté chaque nuit selon l'activité (réglages d'instance).
- Utilisateurs portail (admin) — édition en masse des permissions et des quotas.
- RGPD (admin) — suppressions en attente : bouton « Charger plus » au-delà de 50.
- Listes (admin) — modération : listes supprimées visibles/restaurables + « Charger plus ».
- Portail — lien de don configurable pour vos utilisateurs (réglages admin).
- Tableau de bord — cœur de soutien MediaKeeper dans le bandeau (Ko-fi, étoile).
- Statistiques — activité : colonne de progression (vu/total) + durée par session.
- Statistiques — activité : filtrer quels utilisateurs sont affichés (temporaire).
- Statistiques — activité : colonnes du tableau redimensionnables, largeurs mémorisées par utilisateur.
- Utilisateurs portail (admin) — email Emby (compte lié) repris automatiquement sur la fiche.
- Chat — durée de conservation des messages configurable (réglages admin).

### Changed
- Interface (admin) — ~10% plus compacte sur les écrans de bureau.
- Demandes & listes (admin) — temps relatif en mois et années pour les entrées anciennes.
- Tableau de bord — 30 prochaines sorties affichées (au lieu de 20), titres dans votre langue.
- Tableau de bord — prochaines sorties : épisodes du même jour regroupés, libellés clarifiés.
- Onboarding — l'étape Dossiers précise qu'elle est optionnelle (configurable plus tard).
- Watchlist — onglet Timeline : barre des mois élargie et plus lisible.
- Statistiques — activité : sessions consécutives d'un même contenu regroupées (dépliables, barre segmentée).
- Formulaires — champs aux coins plus nets, distincts des filtres arrondis.
- Configuration (admin) — écran réorganisé par sections, barre d'enregistrement globale.
- Réglages (admin) — Sécurité épurée (sans violet), changement de mot de passe déplacé dans cet onglet.
- Mode maintenance — message affiché sur la page de connexion ; membres non-admins refusés (admins OK).

### Fixed
- Logs (admin) — le mode Debug applique enfin le niveau DEBUG au fichier de logs.
- Recommandations — filtre genres élargi (OU) pour remplir la page au-delà de 2-3 genres préférés.
- Gestionnaire de médias — renommer un dossier racine ne peut plus le sortir des chemins configurés.
- Tableau de bord — onglets Historique (Notifications, Doublons) : bouton « Charger plus ».
- Tableau de bord — fil d'activité : mises à jour de plugin affichées dans votre langue.
- Tableau de bord — fil d'activité : fiche film/série traduite (saisons, épisodes, durée).
- Tableau de bord — les alertes signalent désormais les événements admin (comptes, plugins).
- Tableau de bord — avatar et anneau de rang corrects dès la connexion (sans actualiser).
- Demandes (admin) — « Au nom de l'utilisateur » préréglé sur votre compte.
- Statistiques — médiathèques : nom Emby réel au lieu d'un sous-dossier (réparation auto).
- Problèmes (admin) — filtre par statut réparé (ne plante plus, n'est plus ignoré).
- Paramètres de sauvegarde — indication claire quand le dossier est verrouillé par la configuration.
- Sauvegardes — rétention « garder les N dernières » appliquée aussi aux sauvegardes planifiées.
- RGPD — réactiver la suppression de compte redonne un délai de grâce aux demandes en attente.
- Notifications — l'enregistrement d'un webhook Discord n'échoue plus.
- Notifications — le message test Discord suit la langue par défaut configurée.
- Stats — Utilisateurs et fusion : photo de profil (perso ou Emby) désormais affichée.
- Stats — survol des utilisateurs actifs : noms affichés au lieu des identifiants.
- Statistiques — activité : tri serveur sur toutes les pages (et non par page).
- Médiathèque — le détail des pistes n'échoue plus sur un fichier corrompu.
- Média Manager — annuler un renommage en lot ne s'interrompt plus à mi-chemin (réessai possible).
- Média Manager — libellés de l'historique de renommage suivent la langue de l'app.
- Média Manager — libellés du score qualité (popup) suivent la langue de l'app.
- Média Manager — infos fichier : langue/canaux des pistes dans votre langue.
- Média Manager — infos fichier : libellés détectés (résolution, source…) dans votre langue.
- Média Manager — infos fichier : images par seconde affichées correctement (NTSC).
- Média Manager — fenêtres accessibles : focus clavier, Échap, annonce lecteur d'écran.
- Média Manager — la tabulation clavier ignore les fenêtres et boutons masqués.
- Média Manager — fichiers alignés avec leurs noms générés à droite.
- Média Manager — fil d'ariane : repli du chemin trop long, séparateurs visibles.
- Média Manager — animations des fenêtres coupées si « réduire les animations » est actif.
- Média Manager — renommage d'un dossier vers un nom vidé refusé (était une perte de données).
- Tableau de bord — « Prochaines sorties » affichées dans votre langue.
- Tableau de bord — fil d'activité (connexions, lectures) affiché dans votre langue.
- Tableau de bord — fil d'activité : animations coupées si « réduire les animations » est actif.
- Médiathèque — fiches détail TMDB affichées dans votre langue (repli anglais).
- Découvrir — personnes, collections, listes et saisons dans votre langue.
- Découvrir — « Pour vous » et « Basé sur vos préférences » dans votre langue.
- Bandes-annonces — carrousel affiché dans votre langue.
- Top 20 du mois — titres affichés dans votre langue.
- Notifications — titres des demandes/tickets dans votre langue.
- Récap du jour — nouveaux ajouts affichés dans votre langue.
- Notifications Discord — titre, synopsis et lien dans la langue du webhook.
- Notifications Discord — aperçu de test dans la langue du webhook.
- Watchlist — séries, épisodes et synopsis affichés dans votre langue.
- Watchlist — films du calendrier affichés dans votre langue.
- Watchlist — mois et jours du calendrier suivent la langue de l'app.
- Watchlist — médias suivis (onglet Suivi) affichés dans votre langue.
- Notifications — toasts (module + lecture en cours) affichés dans votre langue.
- Notifications Discord — langue suit le défaut du portail.
- Liens TMDB — ouvrent la fiche dans la langue de l'app (watchlist, prochaines sorties).
- Dates affichées dans la langue de l'app (au lieu de celle du navigateur).
- Avatars personnalisés affichés dans la barre admin, la liste utilisateurs et les sessions.
- Portail — page Découvrir : bouton retour agrandi, survol collant et défilement latéral corrigés.
- Watchlist — onglet Timeline : la frise remplit la hauteur (plus de bande vide).
- Médiathèque — recherche TMDB : description en anglais affichée quand la traduction manque.
- Utilisateurs portail (admin) — fiche : statuts de tickets « En cours » et « Résolu » traduits.
- Utilisateurs portail (admin) — fiche : titres des demandes et tickets dans votre langue.
- Problèmes (admin) — statuts de tickets traduits dans la liste et le sélecteur.
- Erreurs réseau — message clair affiché au lieu d'une liste vide trompeuse.
- Listes — jaquette conservée à l'ajout d'un film depuis une carte.
- Sécurité (admin) — blocage sans effet ou auto-blocage désormais refusés.
- Sécurité (admin) — longueur réelle des secrets configurés masquée (points fixes).
- Préférences — l'enregistrement simultané depuis deux onglets n'échoue plus.
- Watchlist — suivre/ignorer un titre depuis deux actions simultanées n'échoue plus.
- Recherche (admin) — les caractères spéciaux ne servent plus de jokers.
- Tableau de bord — l'état des services (en ligne/hors ligne) suit la langue de l'app.
- Statistiques (admin) — films comptés par visionnage complet, séries par spectateur (plus par épisode).
- Utilisateurs portail (admin) — l'audit affiche la valeur et l'écart d'un changement de quota.
- Sécurité (admin) — adresses locales affichées « Local » au lieu de « ::1 ».

## [1.0.0-rc.4] - 2026-05-30

### Added
- Onboarding — module Portail ajouté au welcome et au tour.

### Changed
- Tableau de bord — cartes « Demandes » renommées « Portail Utilisateurs ».
- Interface admin — nouveau thème sombre, contraste texte renforcé pour la lisibilité.
- Avatars — anneau coloré par niveau (bronze → légendaire) sur toutes les surfaces, même rendu que le classement.
- Boutons — palette MediaKeeper appliquée (violet, rouge brique, vert forêt) sans toucher aux graphiques.
- Apparence — sélecteur d'accent retiré temporairement (palette MK verrouillée).
- Planificateur — interface réorganisée par catégories, cartes compactes.
- Démarrage — log boot : `COOKIE_SECURE=` renommé `COOKIE_HTTPS_FLAG=` (variable env inchangée).
- Cookie CSRF — validation par allowlist sur les polls (durcissement).
- Tableau de bord — titres des cartes uniformisés sur la nuance de texte atténuée.
- Menu latéral — cliquer un module ouvre son sous-menu sans quitter la page.

### Fixed
- Tableau de bord — carrousel des sorties scrollable à la main en animations réduites (était figé et tronqué).
- Admin — journal d'audit utilisateur : libellés d'action lisibles (certaines actions affichaient la clé brute).
- Admin — historique XP utilisateur : libellés d'action lisibles (octroi admin, surprise, trophée).
- Portail — bandeau événements : respecte les animations réduites (statique au lieu de défiler).
- Portail — pastille « Dispo » stable sur les ajouts Emby récents (plus de clignotement).
- Proxy d'images — les affiches ne renvoient plus de 429 quand une page en charge beaucoup d'un coup.
- Navigation portail — disponibilité et statut des demandes ne renvoient plus de 429 en défilement intense.
- Stats — sessions et actifs 24h : photo + anneau de niveau (parité classement).
- Stats — silhouette d'avatar correctement centrée dans l'anneau de niveau.
- Avatars Emby — photo rafraîchie sous 5 min après changement (au lieu de 7 jours).
- Connexion — la détection brute-force ignore désormais les variations de casse du nom d'utilisateur.
- Les schémas d'authentification rejettent désormais les clés JSON inconnues (défense en profondeur).
- Soirées ciné — accepter une invitation ne déclenche plus de faux avertissement de conflit horaire.
- Planificateur — les noms de tâches sont désormais traduits en français.
- Sécurité — codes d'erreur génériques et stables sur médiathèque, outils et TMDB.
- Sécurité — chemins médias validés et confinés à chaque point d'écriture (gestionnaire, analyses, fournisseurs).
- Sécurité — assainisseurs rendus linéaires (protection ReDoS).
- Proxy d'images et webhooks — durcis contre SSRF et DNS rebinding.
- Cookie CSRF — rotation aux frontières d'authentification (correction fixation de session).

## [1.0.0-rc.3] - 2026-05-22

### Fixed
- Connexion — l'assistant ne masque plus l'écran obligatoire de changement de mot de passe.
- Onboarding — l'étape Dossiers démarre vide (plus de noms anglais en dur).
- Onboarding — les dossiers médias sont optionnels (configurables après via Paramètres).

## [1.0.0-rc.2] - 2026-05-22

### Added
- Récupération mot de passe admin — outil CLI `scripts/reset_admin` + doc opérations.

### Changed
- Démarrage — l'avertissement cookies cite désormais l'option `COOKIE_SECURE=false` pour LAN HTTP.

### Fixed
- Crash de connexion sur installation neuve — migration `user_profiles.selected_title` manquante.
- Connexion — erreur lisible en cas d'échec de validation (plus de `[object Object]`).

## [1.0.0-rc.1] - 2026-05-21

### Added
- Admin Portail — bouton « Reset pseudo » (relance l'overlay de choix).
- Portal : nouveau composant jaquette « PosterCard » conforme i18n/tokens (préparation à l'intégration).
- Paramètres — nouvelle section Réseau avec cache d'images et cache DNS (toggles).
- Paramètres → Planificateur — section Cache (stats hits/manques + bouton Vider).
- Tableau de bord — réorganisation des cartes mobile via liste « Personnaliser ».
- Paramètres → Portail — bornes capacité événements (min/max par tranche de 5).

### Changed
- Doublons — barre d'actions épurée (Détections, Dernière détection)
- Santé — jaquettes 3 par ligne sur mobile, croix d'overlay repositionnée
- Santé — bouton « Remonter » masqué dans Configuration, icône bouton Analyser unifiée
- Demandes — admin : onglet « Paramètres » placé en premier (défaut à l'ouverture).
- Tableau de bord — agencement des cartes par défaut revu (8 widgets).
- Tableau de bord — carte « Lectures » retirée (info maintenue dans le bandeau).
- Tableau de bord — bandeau condensé sur mobile (3 stats + Services pleine ligne).
- Tableau de bord — compteurs lectures/alertes retirés du fil d'activité.
- Notifications — menu déroulant pleine largeur sur mobile.
- Santé — toggles refondus (commutateur slide accent ON, design pill harmonisé).
- Statistiques — pills filtres unifiées (style accent).
- Statistiques — tableaux Utilisateurs et Activité lisibles sur mobile (scroll horizontal).
- Suivi séries — barre d'outils refondue (recherche, filtres, export).
- Notifications — case « Activer » remplacée par toggle slide.
- Notifications — selects et inputs harmonisés (chevron custom).
- Onglets — interface compactée sur mobile.
- Pied de page — crédits TMDB compactés.
- Pied de page — bandeau d'attribution retiré (crédits conservés dans À propos).
- Avatar — sélecteur de couleur d'accent retiré (déplacé dans Paramètres → Apparence).
- Suivi — bouton « Restaurer » réaligné (radius unifié).
- Statistiques — records empilés en colonne sur mobile.
- Watchlist Manquants : nouveau label « Dernier scan », bouton renommé « Analyser ».
- Watchlist : bande TMDB allégée, jaquettes Suivi alignées sur le portail (mobile).
- Tableau de bord — avatars « En direct » alignés sur Utilisateurs (silhouette + tooltip).
- Tableau de bord — stats mobile compactées (icônes 34 px, libellés 3xs, valeurs lg).
- Tableau de bord — bouton « Personnaliser » déplacé dans le bandeau mobile.
- Barre du haut — sous-titre masqué sur mobile, titre centré dans le bandeau.
- Avatar barre du haut — aligné sur les fiches utilisateurs (photo + silhouette).

### Fixed
- Portal : limite débit /availability portée à 120/min, coalescing front, dédupe toasts 429
- Doublons — navigation entre onglets stabilisée (Ignorés → Historique/Règles)
- Doublons — premier accès accéléré, vue gardée en cache
- Doublons — bouton « Restaurer » réaligné sur les films (onglet Ignorés)
- Santé — sauvegarde de la configuration restaurée (toast de confirmation)
- Session admin expirée : reconnexion silencieuse sur Demandes, message clair ailleurs.
- Connexion — identifiant accepté quelle que soit la casse (majuscules/minuscules).
- Paramètres — libellés tâches Nettoyage demandes et Purge RGPD restaurés (planificateur).
- Portal — jaquettes mobile uniformisées sur les listes (3 colonnes, ratio 2/3).
- Tableau de bord — deep-link « Lecture Emby » hero corrigé (HTTPS + serverId).

## [0.9.9] - 2026-05-14

### Added
- Actualités admin — création, édition, suppression et planification (dates de début/fin)
- Mode maintenance Demandes personnalisable
- Demandes — auto-nettoyage configurable des demandes disponibles après N jours
- Demandes — total cumulé sous chaque compteur (attente, approuvées, refusées, disponibles)
- Demandes / Utilisateurs — refonte premium pleine largeur (recherche, filtres, table/cartes, actions groupées)
- Utilisateurs — drawer fiche 7 onglets (identité, accès, sécurité, activité, trophées, notes, audit)
- Utilisateurs — rôles et permissions granulaires (chat, demandes, problèmes, listes, XP hors-ligne)
- Utilisateurs — période d'accès (début/fin) avec prolongation rapide 1/3/6/12 mois
- Utilisateurs — désactivation du compte streaming depuis l'admin (sessions coupées)
- Utilisateurs — import sélectif via overlay et création manuelle de comptes locaux
- Utilisateurs — soft-delete réversible, journal d'audit, notes admin privées, tags
- Utilisateurs — export RGPD individuel (JSON) et notification ciblée admin → utilisateur
- Utilisateurs — indicateur en ligne, badge expiration < 7 j, filtre « jamais connectés »
- Utilisateurs — désactivation automatique à l'expiration (sessions coupées, audit dédié)
- Page À propos (stack, licences) et mentions partenaires sous Paramètres
- Page introuvable — vraie 404 accessible avec retour au tableau de bord
- Accessibilité — lien « Aller au contenu principal » au focus clavier
- Accessibilité — pièges au clavier sur 20 modales/overlays (Échap restaure le focus)
- Accessibilité — alternative clavier à la réorganisation des widgets du tableau de bord
- Accessibilité — toasts annoncés aux lecteurs d'écran (région aria-live)
- Accessibilité — animations décoratives respectent prefers-reduced-motion
- Gestionnaire — sélection au lasso dans les listes (Échap annule)
- Gestionnaire — marges cliquables élargies pour amorcer le lasso hors-ligne
- Gestionnaire — recherche TMDB : champ « Année » optionnel pour départager les remakes
- Suivi — pastilles de langues audio (FR, EN, JP…) sur les épisodes disponibles
- Sauvegardes — dump SQL et clé de chiffrement embarqués par défaut
- Sauvegardes — refus de démarrage si chemin absent en production
- Sauvegardes — guide opérateur de restauration et avertissement côté API
- Sauvegardes — vérification de signature ZIP et liste blanche d'entrées (anti zip-bomb)
- Runbook incidents avec procédures de récupération documentées
- Alertes webhook sur incidents critiques (santé, base, planificateur, dump)
- Confiance proxy stricte, en-têtes de sécurité (CSP/HSTS) et cookies sécurisés
- Sessions révocables, scopes de jetons stricts et WebSocket sécurisé
- Renforcement XSS — schémas d'URL filtrés, sanitisation HTML resserrée
- Renforcement API — limites de débit, contrôle d'origine, vérification d'autorisation
- CSP — endpoint dédié de remontée de violations avec journalisation rythmée
- API — paramètres de configuration : rejet des champs inconnus
- Notifications — signature HMAC sur les webhooks sortants
- Notifications — retry unique sur erreurs de débit (cap 5 s)
- Notifications — log structuré sur échec d'hébergement d'image (statut + extrait, pas de secret)
- Logs — filtre global de rédaction (mots de passe, jetons, JWT, webhooks)
- Connexion — succès journalisés avec identifiant utilisateur
- API — handler global d'erreur masque les paramètres de requête
- Confidentialité (RGPD) — section admin avec interrupteur, éditeurs FR/EN, comptes en attente
- Confidentialité (RGPD) — onglet utilisateur (politique, export ZIP, suppression différée, bandeau de grâce)
- Confidentialité (RGPD) — paramètres préchargés (désactivés par défaut), suppression différée annulable
- Utilisateurs — filtre « en attente de suppression »
- Planificateur — purge quotidienne des comptes en attente (opt-in)
- Base de données — chat anonymisé à la suppression d'un compte (au lieu d'être effacé)
- Démarrage — alerte si l'origine publique manque en mode reverse-proxy
- Bandeau persistant si la clé de chiffrement est éphémère
- Tests — détection automatique des domaines tiers absents de la politique de sécurité
- Déploiement — guides par stack reverse-proxy
- Documentation projet refondue (README, sécurité, architecture, contribution, attributions)
- UX — message clair quand le serveur limite les tentatives
- Paramètres notifications — confirmation obligatoire avant d'effacer toutes les destinations
- CSP — autorise le loader vidéo embarqué tout en conservant la lecture sans cookies

### Changed
- Demandes (admin) — en-tête épuré, interrupteurs glissants, éditeur de confidentialité mono-langue
- Portail admin — sous-onglets Tickets et Listes retirés (actions migrées vers la surface portail)
- Listes admin — modération depuis la page Listes du portail (onglet Admin)
- Dépendances frontend — alignement compile/runtime des locales

### Fixed
- Migrations — commit atomique de la séquence au démarrage (plus de rollback silencieux)
- Migrations — bascule en SQL natif sur les schémas concernés (corrige un no-op silencieux côté async)
- Migrations — colonne version élargie automatiquement pour les longues migrations
- Migrations — chaînage des têtes Alembic résolu
- Démarrage — validation trophées : fichiers locales inaccessibles n'invalident plus le seed
- Statistiques — popup jaquette se ferme après clic vers l'historique d'activité
- Modification utilisateur — vider un champ (prénom, nom, email) persiste comme suppression
- Modification utilisateur — formulaire reste à jour après sauvegarde
- Trophées — historique XP affiche le nom du trophée débloqué
- Trophées — Marathonien Ultime : un problème qui touchait son obtention a été résolu
- Notifications — détection contextuelle « série / saison complète / épisodes », template et synopsis appliqués
- Notifications — titres affichés en liens cliquables (au lieu de texte brut)
- Notifications admin — messages longs s'affichent sur plusieurs lignes
- Reconnexion — logo de l'overlay toujours affiché pendant un redéploiement, déconnexion auto si l'app a été mise à jour
- Tableau de bord — widget Activité : labels sur plusieurs lignes en fenêtre étroite
- Tableau de bord — boutons Reset/Terminé compacts en desktop, taille tactile préservée mobile
- Tableau de bord — widget Activité portail : chiffres centrés, plus de débordement
- Tableau de bord — barre Personnaliser : boutons à droite, Reset rouge, lecture sur une ligne
- Classement — flèche d'évolution séparée du pseudo (troncature propre sur les noms longs)
- Classement — avatar custom respecté dans toutes les listes, fallback initiale si l'image ne charge pas
- Portail — jaquettes plus compactes en mobile, tap ouvre la fiche (boutons retirés sur tactile)
- Portail — pastille de disponibilité unifiée (cache canonique prioritaire)
- Portail — bouton Lecture retiré des bannières héros (héros redevient informatif)
- Portail — vidéo héros collée sous la barre du haut à toutes les largeurs
- Portail — corrige une erreur 500 quand un identifiant TMDB est envoyé en texte
- Planificateur — bouton « Lancer maintenant » sur tâches obsolètes ne renvoie plus d'erreur
- Suivi / Manquants — séries dupliquées affichées une seule fois
- Suppression d'utilisateur — contenus communautaires anonymisés au lieu d'être effacés
- PWA — URLs portail alignées, nom système unifié, icône maskable corrigée
- PWA — icônes Android opaques sur toutes les variantes
- Confidentialité — onglet anglais affichait la clé brute (traduction restaurée)
- Confidentialité — message d'erreur propre quand l'export dépasse la limite
- Base de données — contraintes manquantes ajoutées sur les tables d'événements et d'XP
- Connexion — icône GitHub restaurée avec le bon lien, ligne version texte retirée
- Build — fin de ligne LF forcée sur scripts, auto-fix CRLF au build conteneur
- UX — padding crédits resserré, lien GitHub login dédupliqué, mention conteneur retirée
- Utilisateurs — compte admin local marqué « Local » au lieu d'une source externe
- Utilisateurs — date de dernière connexion admin renseignée à chaque login
- Utilisateurs — bandeau de stats actualisé immédiatement après désactivation
- Utilisateurs — drawer ne se ferme plus au clic en dehors (croix uniquement)
- Utilisateurs — fin d'accès affichée en heures/minutes quand il reste moins de 24 h
- Utilisateurs — colonne Statut en vert/rouge selon l'état du compte
- Utilisateurs — date de début d'accès pré-remplie avec la création du compte
- Utilisateurs — onglet Audit traduit et résumé en clair
- Utilisateurs — onglet Trophées : noms traduits, icônes alignées sans animation, badge rareté + XP
- Utilisateurs — picto calendrier visible sur les champs date
- Utilisateurs — bouton « Forcer la déconnexion » précise qu'il ne touche pas le compte streaming
- XP — comptes inactifs cumulent désormais l'XP si l'admin coche « XP hors-ligne »
- XP — attribution post-session ne crashe plus en cas de session ORM expirée
- XP — durée de visionnage clampée au runtime (longue pause ne dépasse plus 85 % artificiellement)
- XP — bandes-annonces et types non Movie/Episode ne donnent plus d'XP
- XP — table d'actions nettoyée des entrées fantômes (couvertes par les trophées)
- Sessions — durée réelle utilisée (clamp), plus de fausses sessions de 24 h+ après redémarrage
- Sessions — fin marquée à la dernière apparition (au lieu du moment de détection)
- Debug admin — bouton « Re-vérifier tous les trophées » pour rattraper l'historique
- Debug admin — bouton « Réinitialiser un trophée pour tous » (suppression + remboursement XP)
- Profil — classement du mois affiche les 15 lignes sans scroll interne
- Doublons — onglet Ignorés en lignes compactes groupées par série, bouton « Tout restaurer »
- Sécurité — suppression d'`unsafe-eval` dans la CSP (locales précompilées)
- Statistiques — Top 20 et stats par genre comptent selon les mêmes règles

## [0.9.8] - 2026-04-28

### Removed
- Thèmes alternatifs retirés — seul le thème sombre reste, retour à la v1.0

### Added
- Tickets — refonte complète : ancrage à un titre (saison/épisode pour les séries) ou hors médias, conversation premium, filtres statut/source/type
- Tickets — alerte admin à l'ouverture, fermeture auto après 7 j sans activité
- Gestionnaire — déplacement : suggestion d'un dossier homonyme du parent en tête de liste (badges « Suggéré » / « ~Suggéré »)
- Gestionnaire — déplacement : carte « Créer un dossier ici » avec saisie inline (Entrée crée + sélectionne)
- Gestionnaire — bouton « copier » sur chaque nouveau nom généré
- Tableau de bord — nouvelle carte « Demandes — événements à venir » (5 prochains événements du portail)
- Tableau de bord mobile — pile verticale automatique sur smartphone
- Tableau de bord — deux cartes Demandes (actions / activité, bascule 24h/7j)
- Onglet « Listes » dans l'admin Demandes (modération des listes publiques)
- Page de gestion des demandes (admin) : backdrops, stats hebdo, filtres, tri, actions rapides
- Backdrop ajouté aux demandes (TMDB à la création, backfill auto)
- Changement de mot de passe admin dans Paramètres → Général
- Onglet Sécurité (Paramètres) : historique connexions, blocage IP/utilisateur
- Blocage auto après 5 tentatives ratées, alerte après 3
- Clés sensibles (Emby, TMDB, OpenSubtitles…) chiffrées en base
- Barre de navigation mobile style app (bottom bar + encoche iPhone)
- Expérience mobile peaufinée (touch targets, hover désactivé sur tactile)
- Administration mobile : touch targets élargis, drawer + encoche, tableaux en mode carte
- Gestionnaire — onglet « Mots à ignorer » : liste éditable des tags retirés avant recherche TMDB

### Changed
- Sidebar — section « Demandes » renommée « Module Demandes »
- Sidebar — sous-onglets exposés directement sous chaque module (plus de barres internes), auto-expand
- Configuration Module Demandes accessible depuis la sidebar (sous Utilisateurs)
- Demandes — listes scrollables : flèches latérales sur desktop, swipe natif sur tactile
- Gestionnaire — overlay de déplacement refondu (modale 960×640, breadcrumb, suggestion auto, recents en accordéon)
- Gestionnaire — overlay « Organiser les dossiers » refondu (mêmes codes que la modale de déplacement)
- Gestionnaire — overlay « Renommer le dossier » refondu (mêmes codes)
- Sidebar — catégorie « Médias » renommée « Modules »
- Filtres harmonisés sur tous les modules (style pill, halo accent sur l'actif)
- Paramètres → Apparence : curseur « Intensité des néons » (0 % à 200 %)
- Page de connexion : auto-fill du navigateur désactivé
- URLs d'administration standardisées (anciens bookmarks à refaire)
- Notifications : ouvrir la cloche marque tout comme lu (bouton « Tout marquer » retiré)
- Sidebar — pastille chiffrée des notifications retirée
- Sous-titres — Bibliothèque : filtres redécoupés en 3 groupes
- Sous-titres — quota OpenSubtitles remonté en haut, visible depuis tous les onglets
- Erreurs backend traduites côté interface (plus d'anglais brut)
- Suppression d'une demande par l'admin : ligne complètement retirée (resoumission immédiate)
- Pastille de reprise (x2, x3…) passée au rouge pour s'aligner sur « Rejeté »
- Fiche utilisateur (Statistiques) : layout compacté, nom complet au survol
- Notifications Discord : épisodes regroupés par saison dès 2 ajouts

### Fixed
- Notifications Discord — ajouts récents : fiche rafraîchie depuis Emby à l'envoi (différée si résumé/année manquants)
- Gestionnaire — assainissement : « / » et « \ » remplacés par un espace (plus de mots collés)
- Gestionnaire — déplacement : recherche réinitialisée en changeant de dossier ou catégorie
- Gestionnaire — déplacement : structure HTML des cartes corrigée (boutons imbriqués)
- Gestionnaire — recherche TMDB : breadcrumb relance la recherche sur le parent
- Gestionnaire — recherche TMDB : sélection multiple gérée si tous partagent le même titre nettoyé
- Gestionnaire — renommage : liste resynchro auto avec le NAS (plus d'erreur « source not found »)
- Gestionnaire — modale de conflit / erreurs de renommage : libellés localisés
- Gestionnaire — renommage : titres terminant par « … » ou « ... » plus rejetés
- Gestionnaire — lasso : sélection correcte après scroll
- Gestionnaire — Ajouter saison : épisodes liés aux fichiers cochés, extension préservée
- Gestionnaire — fichier renommé reste à sa place dans la liste
- Tableau de bord — Activité récente : titres et libellés ne suivent plus la couleur d'accent
- Tableau de bord mobile — en-tête : titre plus tronqué par les points et avatars
- Suivi mobile — Timeline : titres plus tronqués (2 lignes si besoin)
- Suivi mobile — Calendrier : cases carrées avec numéro + pastille événements
- Suivi mobile — Ignorés : nom, tags et bouton « Restaurer » empilés verticalement
- Suivi — Ignorés : info-bulle au survol du nom de série tronqué
- Statistiques mobile — Utilisateurs & Activité : titre/filtres/recherche empilés
- Statistiques mobile — Fiche utilisateur : popup recadrée et scrollable, en-tête collant
- Statistiques mobile — Graphiques : boutons sur toute la largeur, plus tronqués
- Titres d'onglet du navigateur corrigés sur le module Demandes
- Tableau de bord — carte « Demandes — à traiter » plus tronquée avec bouton Gérer
- Disponibilité d'un titre récemment ajouté reflétée sous 1 minute (plus de reload)
- Classement du mois : plus d'erreur 401 si l'admin n'est pas connecté au viewer
- Statistiques : libellés et durées (Record, Streak, Top, Pic, « il y a … ») en français
- Gestionnaire : mot « Custom » ignoré dans la détection auto du titre TMDB
- Notifications Discord : jaquettes affichées, lien TMDB sur épisodes, textes par défaut FR
- Notifications Discord : délai correctement interprété en secondes (plus ×60)
- Sous-titres mobile — Rechercher : sélecteurs et boutons empilés
- Notifications mobile — Modèles : liste, éditeur, aperçu Discord empilés
- Onboarding mobile : barre d'étapes scrollable, panneaux adaptés, touch targets élargis
- Demandes — accueil mobile : titre « Top 20 du mois » plus grignoté par le hero
- Demandes — accueil mobile : hero raccourci (52 vh) pour remonter les carrousels
- Demandes — nav mobile : logo + icônes sur une seule ligne
- Demandes — top nav mobile : gradient sombre atténué pour laisser voir le hero
- Demandes — hero mobile : son du trailer activé en touchant le hero (bouton son retiré)
- Demandes — hero desktop : titre, synopsis et boutons rapprochés du bas
- Demandes — hero : voile noir de transition désormais plein écran
- Demandes — hero mobile : boutons d'action compactés pour tenir sur 400 px
- Demandes — hero mobile : trailer bord à bord (masque ellipse retiré)
- Demandes — top bar : calendrier et cloche alignés à 100 % sur le style des autres icônes

## [0.9.7] - 2026-04-17

### Added
- Carrousel « Basé sur vos préférences » piloté par un sélecteur de genres dans Modifier mon profil
- Cartes profil enrichies : plus long marathon, répartition films/séries, tranches horaires, mois record
- 11 genres supplémentaires mappés (Histoire, Western, Guerre, etc.)
- 4 trophées Mythiques et 7 méta-trophées « Maîtres » avec effets d'avatar uniques
- 6 niveaux de rareté pour les trophées, avec effets animés pour les plus rares
- Overlay trophées : recherche, filtre « Avec récompense » et épinglage de 5 succès sur le profil
- Sélecteur de titre équipé dans Modifier mon profil
- Navigateur de dossiers intégré à l'onboarding
- Quota mensuel de demandes affiché en toast, comptes admin illimités

### Changed
- Refonte du profil Demandes : nouvel ordre des sections et carrousels de recommandations
- Classement mensuel étendu au top 15 avec flèches de progression
- Dashboard : widget Top utilisateurs remplacé par le classement XP mensuel
- Cartes du Dashboard avec icônes colorées (lectures, durée, stockage, doublons)
- Trophées secrets aussi visibles dans leur catégorie naturelle
- Votes sur les demandes retirés : une œuvre demandée reste unique
- Actions sensibles du backoffice mieux protégées contre les doubles clics
- Tickets : raccourci dans le menu avatar et notification de réponse admin

### Fixed
- Filtrage strict des lectures sans jaquette ou sans correspondance TMDB
- Détection « Déjà vu » basée sur Emby au lieu de la table locale
- Regroupement des épisodes d'une même série dans « Continuer à regarder »
- Recommandations par genre avec opérateur OR pour plus de résultats
- Fenêtre « Faire une demande » redessinée avec prise en compte de la disponibilité partielle
- Compteur « Le plus revu » stabilisé contre les sessions corrompues
- URL publique Emby conservée à l'activation / désactivation de l'outil
- Tag « Demandé » affiché instantanément après envoi
- Noms d'épisodes : fallback anglais si TMDB renvoie un placeholder
- Sauvegarde effective des champs « masquer adulte » et « titre équipé »
- Épisodes ignorés par l'admin respectés dans la fenêtre de demande
- Bouton « Demander » de la fiche détaillée ouvre bien la fenêtre de demande

## [0.9.6] - 2026-04-14

### Added
- Système de trophées : 150+ succès répartis en ~20 familles + 29 trophées secrets à débloquer
- Système de niveaux (max 50) basé sur l'XP
- Badges d'années sur les trophées saisonniers
- Titres de récompense affichés dans la sidebar et le classement
- Overlay plein écran dédié aux trophées, avec catégories et détails par succès
- Statistiques profil enrichies : date d'inscription, rang, genres, jour favori, films et séries les plus revus

### Fixed
- Temps de visionnage total affiché à 0h
- Certains trophées secrets ne se débloquaient pas

## [0.9.5] - 2026-04-13

### Added
- Page profil Demandes refaite avec un nouveau design
- Système de rangs visuels à 7 paliers (Bronze → Légendaire) avec effets visuels progressifs
- Cartes de genres horizontales, mini graphique du jour favori, section « Le plus revu »
- Section trophées avec grille visuelle et progression vers le prochain succès
- Classement mensuel basé sur l'XP avec avatars colorés et titres des joueurs
- Bloc « Membre depuis X mois » dans la sidebar

### Changed
- Le classement utilise désormais l'XP gagné ce mois au lieu du nombre de lectures

## [0.9.4] - 2026-04-05

### Added
- Refonte complète du module Sous-titres avec gestionnaire intégré
- Navigateur de bibliothèque avec grille de jaquettes responsive (compatible 21:9)
- Overlay détaillé pour films et séries : sous-titres, pistes audio, recherche et téléchargement
- Regroupement automatique des épisodes par série
- Suppression de pistes audio et sous-titres directement depuis l'interface
- Recherche et téléchargement via OpenSubtitles avec scoring de qualité
- Profils de langues pour les sous-titres
- Historique des téléchargements persistant
- Vue matricielle saison × épisode pour les séries
- Téléchargement par lot avec suivi de progression
- Téléchargement automatique des sous-titres pour les nouveaux médias
- Mode audit complet (manquants, forcés, image, encodage)
- Détection et correction manuelle de la désynchronisation SRT
- Correction automatique de l'encodage des sous-titres
- Comparateur de sous-titres côté à côté
- Recherche de flux dans la bibliothèque avec suppression de masse
- Support étendu à 28 langues (arabe, chinois, coréen, japonais, hindi, etc.)

### Changed
- Internationalisation complète : tout le texte de l'interface est désormais traduit
- Les dates et heures s'affichent dans la locale du navigateur

### Fixed
- « Top langue audio » affiché à la place de « Langue audio » dans les lectures en cours
- Les sous-titres image (PGS) sont maintenant comptés dans les pills de langues
- L'overlay des films fonctionne à nouveau
- Le filtre « Manquant » est plus rapide
- L'onglet Statistiques ne charge plus en boucle

## [0.9.3] - 2026-04-02

### Added
- Catégories dynamiques dans le Media Manager avec navigateur de dossiers intégré
- Sélection lasso (rectangulaire) dans la liste de fichiers
- Menu contextuel (clic droit) sur les fichiers, dossiers et noms générés
- Navigation au clavier avec la touche Retour arrière pour remonter dans les dossiers
- Filtrage par extension de fichier dans le module Santé avec puces cliquables
- L'extraction de fichiers peut désormais être annulée depuis l'historique

### Changed
- La fenêtre de configuration du Media Manager est plus compacte
- Les onglets du Media Manager occupent toute la largeur avec défilement horizontal
- Le nettoyage automatique des noms de fichiers supprime aussi les balises `[...]`, `(...)` et `10BITS` / `8BITS`
- Les prochaines sorties du Dashboard affichent les épisodes jusqu'à 2 jours passés avec un badge dédié

### Fixed
- Les filtres du module Santé restaient masqués quand aucun résultat ne correspondait
- Le menu déroulant des règles de doublons était illisible en mode clair
- Les films et séries suivis n'apparaissaient pas dans le calendrier
- Décalage horaire de 2h corrigé
- Les tâches planifiées démarrent désormais à minuit pour les intervalles ≥ 1h

## [0.9.2] - 2026-03-31

### Added
- Suppression groupée des activités dans Statistiques / Activité

### Changed
- Le graphique radar « Top par genre » est plus grand pour une meilleure lisibilité
- Les boutons d'export CSV / JSON dans Watchlist / Manquants sont plus grands et plus visibles

### Fixed
- La carte « Doublons » du Dashboard affichait un mauvais compte en incluant les doublons ignorés
- La popup profil utilisateur dans Statistiques s'ouvrait sous la sidebar
- Les exclusions de contenu n'étaient pas appliquées aux statistiques utilisateurs
- Le menu déroulant des exclusions était illisible en mode clair
- Les films et séries suivis n'apparaissaient pas dans le calendrier Watchlist

## [0.9.1] - 2026-03-29

### Added
- Nouveau système de changelog avec popup « Quoi de neuf ? » et page dédiée accessible depuis la sidebar
- Notifications Discord disponibles en français et en anglais, avec adaptation automatique à la langue choisie
- Nouveau module Santé médias avec widget Dashboard (score global, codecs obsolètes, résolution, sous-titres manquants)
- Nouveau module Sous-titres : recherche et téléchargement via OpenSubtitles
- Nombre de jours personnalisé dans les graphiques de statistiques

### Changed
- Les dates et heures s'affichent dans le fuseau horaire de votre navigateur
- Les pages Statistiques et Notifications sont entièrement traduites
- Le numéro de version dans la sidebar est dynamique et cliquable
- Navigation dans les historiques plus fiable (plus de doublons ou d'éléments manquants)

### Fixed
- Les prochaines sorties s'affichent dès le lancement
- Le compteur de la Watchlist apparaît immédiatement au démarrage
- Les tests de notification Discord envoient le bon type de message
- Les jaquettes ne disparaissent plus après le premier test Discord
- L'aperçu des notifications n'affiche plus deux messages superposés
- Le graphique d'activité respecte le nombre de jours sélectionné

## [0.9.0] - 2026-03-15

### Added
- Sauvegarde et restauration complètes de la configuration
- Téléchargement, restauration ou suppression des sauvegardes depuis les Paramètres
- Sauvegarde automatique programmable dans le planificateur

### Changed
- Refonte de l'assistant de première configuration

## [0.8.0] - 2026-03-01

### Added
- Planificateur de tâches : gérez vos tâches automatiques depuis les Paramètres
- Assistant de première configuration pour guider les nouveaux utilisateurs

## [0.7.0] - 2026-02-15

### Added
- 11 thèmes visuels au choix (sombre, AMOLED, Nord, Sakura, Cinema, et plus)
- Personnalisation avancée : arrondis ajustables, fond d'écran avec opacité et flou
- Nouvelle interface des Paramètres organisée en onglets

## [0.6.0] - 2026-02-10

### Added
- Interface disponible en français et en anglais
- Sélecteur de langue dans la barre du haut
- Détection automatique de la langue du navigateur

## [0.5.0] - 2026-02-01

### Added
- Nouvelle interface complète : Dashboard, Statistiques, Doublons, Journaux, Watchlist, Notifications, Paramètres
- Carrousel des lectures en cours sur le Dashboard
- Bandeau de statistiques en temps réel
- 6 widgets personnalisables sur le Dashboard
