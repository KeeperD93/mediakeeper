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
<p>En bas à droite de l'écran, le <strong>bouton Surprise</strong> (icône de dés) te propose au hasard <strong>un film ou un épisode</strong> à regarder, sélectionné parmi les contenus :</p>
<ul>
  <li>Disponibles sur Emby.</li>
  <li>Que tu n'as <strong>pas encore vus</strong>.</li>
  <li>Compatibles avec tes <strong>genres préférés</strong>.</li>
  <li>Notés positivement par la communauté.</li>
</ul>
<p>Tu peux relancer la roulette autant de fois que tu veux ; chaque clic propose un nouveau titre. Si rien ne te tente, ferme simplement la fenêtre.</p>
<p>C'est l'outil parfait quand tu hésites devant la bibliothèque pendant 20 minutes sans rien lancer.</p>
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
            "title": "Comment créer un ticket de problème ?",
            "body_html": """
<p>Si quelque chose ne fonctionne pas (lecture qui plante, sous-titres absents, demande bloquée, fonctionnalité étrange), tu peux ouvrir un <strong>ticket</strong> que les administrateurs traiteront.</p>
<ol>
  <li>Ouvre le menu avatar (en haut à droite) → <strong>Mes tickets</strong>.</li>
  <li>Clique sur <strong>« Nouveau ticket »</strong>.</li>
  <li>Choisis une <strong>catégorie</strong> : lecture, demande, compte, autre.</li>
  <li>Donne un <strong>titre court</strong> (ex. « Pas de son sur l'épisode 3 de XYZ »).</li>
  <li>Décris le problème avec un <strong>maximum de détails</strong> : quel appareil, quel navigateur ou app Emby, à quel moment, message d'erreur visible.</li>
  <li>Tu peux joindre une capture d'écran si elle aide.</li>
  <li>Valide. L'administrateur reçoit une notification immédiate.</li>
</ol>
<p>Tu peux suivre l'état de tes tickets et y ajouter des messages depuis <strong>Mes tickets</strong>. Une réponse de l'admin déclenche une notification.</p>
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
