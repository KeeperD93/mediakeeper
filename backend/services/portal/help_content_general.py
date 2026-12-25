"""Help Center seed — General + Issues + Misc categories.

Smaller buckets bundled here so each category file stays close in size to
the others (300-line file-size convention)."""
from __future__ import annotations

HELP_GENERAL: list[dict] = [
    {
        "slug": "les-notifications",
        "category": "general",
        "icon": "Bell",
        "sort_order": 10,
        "fr": {
            "title": "Les notifications — à quoi servent-elles ?",
            "body_html": """
<p>Les notifications te tiennent au courant de tout ce qui te concerne sur le portail. Elles arrivent dans la <strong>cloche</strong>, en haut de l'écran, et aussi sur ton téléphone ou ton navigateur, portail fermé, si tu les y actives.</p>
<p><strong>Choisir ce qui te prévient :</strong> dans <strong>Paramètres → Notifications</strong>, la partie <strong>« Ce qui vous prévient »</strong> range tout par famille : tes demandes, tes problèmes, les soirées ciné, tes listes, le chat, la bibliothèque, ta progression, ton compte, le serveur. Touche une famille pour l'ouvrir, puis décoche ce dont tu ne veux pas être prévenu. C'est enregistré aussitôt, pour la cloche comme pour tous tes appareils.</p>
<ul>
  <li>Ce que tu décoches ne s'affiche <strong>plus du tout</strong>, même dans la cloche. Rien n'est perdu : tes demandes restent sur « Mon profil », tes problèmes dans « Problèmes », les soirées dans le calendrier.</li>
  <li>Les lignes marquées <strong>« Toujours activé »</strong> ne se décochent pas : la sécurité de ton compte et la fin de ton accès, la maintenance, les actualités et les messages de l'administration.</li>
  <li>Deux lignes sont décochées au départ : les nouveaux titres dans tes genres préférés, et ta série de jours qui s'arrête ce soir.</li>
</ul>
<p><strong>Choisir quand :</strong> juste en dessous, la partie <strong>« Quand vous prévenir »</strong> règle ce qui arrive sur tes appareils. La cloche, elle, garde toujours tout.</p>
<ul>
  <li><strong>« Ne pas déranger »</strong> : rien n'arrive entre les deux heures choisies, 23 h et 7 h au départ. Tu retrouves tout dans la cloche.</li>
  <li><strong>« Un seul résumé par jour »</strong> : une seule notification, à l'heure de ton choix, à la place de toutes les autres. S'il n'y a rien de neuf, rien n'est envoyé.</li>
  <li>Une maintenance, la sécurité de ton compte et le rappel d'une soirée ciné à laquelle tu participes arrivent <strong>toujours aussitôt</strong>.</li>
  <li>Quand plusieurs notifications du même genre se suivent, la première arrive tout de suite et les autres sont <strong>réunies en une seule</strong>, cinq minutes plus tard.</li>
</ul>
<p><strong>Sur ton téléphone ou ton navigateur :</strong> toujours dans <strong>Paramètres → Notifications</strong>, le bouton <strong>« Activer les notifications »</strong> demande l'autorisation à l'appareil que tu utilises, puis l'ajoute à la liste de tes appareils. Le bouton <strong>« Envoyer un essai »</strong> vérifie qu'elles arrivent vraiment, portail fermé.</p>
<ul>
  <li>À refaire sur <strong>chaque appareil</strong> : l'autorisation ne vaut que pour celui que tu utilises.</li>
  <li>Sur <strong>iPhone et iPad</strong>, ajoute d'abord le portail à ton écran d'accueil, puis ouvre-le depuis son icône.</li>
  <li>Si tu as refusé l'autorisation, le navigateur ne la redemande jamais : il faut la rétablir dans ses réglages, puis revenir ici.</li>
  <li>Quand tu <strong>te déconnectes</strong>, cet appareil ne reçoit plus rien. Tes notifications y reprennent toutes seules quand tu t'y reconnectes.</li>
  <li>Une seule chose reste dans la cloche : quelqu'un a copié une de tes listes.</li>
</ul>
""".strip(),
        },
    },
    {
        "slug": "regarder-du-contenu-surprise",
        "category": "general",
        "icon": "Shuffle",
        "sort_order": 20,
        "fr": {
            "title": "Regarder du contenu surprise (bouton Surprise)",
            "body_html": """
<p>Tu ne sais pas quoi regarder ? Touche le bouton rond <strong>« + »</strong>, en bas à droite, puis les dés <strong>« Surprise ! »</strong> : le portail tire au sort un titre de la bibliothèque.</p>
<ol>
  <li>Choisis ce qui te tente : <strong>« Film »</strong>, <strong>« Film d'animation »</strong>, <strong>« Série »</strong>, <strong>« Manga »</strong> ou <strong>« Documentaire »</strong>.</li>
  <li>Touche <strong>« Lancer »</strong>. Le tirage s'arrête sur un titre, avec son affiche, son résumé et sa note.</li>
  <li>Regarde la <strong>bande annonce</strong>, ouvre le titre dans <strong>Emby</strong>, ou touche <strong>« Je retente ma chance »</strong>.</li>
</ol>
<p>Tous les titres disponibles participent, ceux que tu as déjà vus compris. Le petit haut-parleur coupe le son du tirage.</p>
<p>Utiliser ce bouton fait avancer le trophée <strong>« Chanceux »</strong>.</p>
""".strip(),
        },
    },
]


HELP_ISSUES: list[dict] = [
    {
        "slug": "comment-creer-un-ticket-de-probleme",
        "category": "issues",
        "icon": "LifeBuoy",
        "sort_order": 10,
        "fr": {
            "title": "Signaler un problème",
            "body_html": """
<p>Un film sans son, des sous-titres absents, une lecture qui s'arrête ? Signale-le sur la page <strong>« Problèmes »</strong> : les administrateurs te répondent au même endroit.</p>
<ol>
  <li>Ouvre <strong>« Problèmes »</strong>, puis touche <strong>« Signaler un problème »</strong>.</li>
  <li>Choisis <strong>« Sur ma bibliothèque »</strong> et cherche le film ou la série. Pour une série, tu peux préciser les saisons ou les épisodes. Pour tout le reste, choisis <strong>« Hors bibliothèque »</strong> et écris le sujet.</li>
  <li>Choisis le <strong>type de problème</strong> : audio, sous-titres, vidéo, métadonnées, lecture, fichier ou autre.</li>
  <li>Décris ce qui se passe : sur <strong>quel appareil</strong>, avec quelle application, à <strong>quel moment</strong> du film, et le message affiché s'il y en a un.</li>
  <li>Touche <strong>« Enregistrer »</strong>. Les administrateurs sont prévenus.</li>
</ol>
<p><strong>Suivre un problème :</strong> ouvre-le dans la liste pour lire les réponses et en écrire une. Son état change au fil du temps : <em>« Ouvert »</em>, <em>« En cours »</em>, <em>« Résolu »</em>, puis <em>« Fermé »</em>, où on ne peut plus répondre. La cloche te prévient de chaque réponse, et quand il est résolu.</p>
""".strip(),
        },
    },
]


HELP_MISC: list[dict] = [
    {
        "slug": "le-calendrier-et-les-evenements",
        "category": "misc",
        "icon": "CalendarDays",
        "sort_order": 10,
        "fr": {
            "title": "Le calendrier et la création d'événements",
            "body_html": """
<p>Les <strong>événements</strong> sont des séances de visionnage entre membres : un film, une série ou plusieurs titres à la suite (un marathon), à une date et une heure fixées.</p>
<p><strong>Trouver le calendrier :</strong> touche l'icône de calendrier dans la barre du haut. Sur téléphone, ouvre le menu de ton avatar puis <strong>« Calendrier »</strong>. La liste <strong>« Prochains événements »</strong> montre ceux où tu es invité, ceux que tu as créés et tous les événements publics.</p>
<p><strong>Répondre :</strong> touche un événement pour l'ouvrir, puis <strong>« Accepter »</strong> ou <strong>« Refuser »</strong>. Une fois inscrit, tu peux <strong>« Se désinscrire »</strong>. Un événement public plein affiche <em>« Complet »</em>.</p>
<p><strong>Créer un événement :</strong></p>
<ol>
  <li>Touche le bouton rond <strong>« + »</strong> en bas à droite, puis l'icône <strong>« Créer un événement »</strong>.</li>
  <li>Choisis <strong>Privé</strong> (sur invitation) ou <strong>Public</strong> (ouvert à tous).</li>
  <li>Donne un <strong>titre</strong>, cherche un ou plusieurs <strong>films ou séries</strong> déjà disponibles, puis choisis la <strong>date</strong> et l'<strong>heure</strong>.</li>
  <li>Pour un événement privé, ajoute tes <strong>invités</strong> : seuls les membres au profil public peuvent l'être. Pour un événement public, choisis le <strong>nombre de places</strong>. Tu peux ajouter un <strong>commentaire</strong>.</li>
  <li>Touche <strong>« Créer »</strong>.</li>
</ol>
<p><strong>Le moment venu :</strong> 15 minutes avant le début, le bouton <strong>« Entrer dans la salle »</strong> apparaît pour les inscrits. La salle s'ouvre dans un nouvel onglet : tu y retrouves les autres participants, le bouton pour lancer le film et le <strong>« Chat de la salle »</strong>.</p>
<p><strong>Annuler :</strong> si tu as créé l'événement, ouvre-le et touche <strong>« Annuler l'événement »</strong>.</p>
<p><strong>Notifications</strong> (la cloche, et tes appareils si tu les y as activées) : tu es prévenu quand on t'invite, quand un invité répond à ton événement, quand un événement auquel tu es inscrit est annulé, si l'organisateur te retire, et <strong>15 minutes avant le début</strong>, quand la salle ouvre. Un événement public est annoncé à tous les membres.</p>
<p>Participer ne rapporte pas d'XP en plus (le film regardé compte comme d'habitude). Créer des événements fait avancer les trophées <strong>« Organisateur »</strong>.</p>
""".strip(),
        },
    },
]
