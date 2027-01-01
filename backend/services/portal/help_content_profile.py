"""Help Center seed — Mon profil / Profile category (XP, paliers,
classement, recommandations, pseudo, avatar, visibilité, paramètres)."""
from __future__ import annotations

HELP_PROFILE: list[dict] = [
    {
        "slug": "comment-gagner-de-l-xp",
        "category": "profile",
        "icon": "Sparkles",
        "sort_order": 10,
        "fr": {
            "title": "Comment gagner de l'XP ?",
            "body_html": """
<p>L'<strong>XP</strong> (points d'expérience) fait monter ton <strong>niveau</strong>, jusqu'au niveau 50. Ta barre d'XP et ton niveau sont sur <strong>« Mon profil »</strong>.</p>
<p><strong>Ce qui rapporte de l'XP :</strong></p>
<ul>
  <li><strong>+20 XP par heure</strong> de film ou d'épisode vu en entier : la fin atteinte et au moins les trois quarts de sa durée vraiment regardés. Un film de 2 h rapporte 40 XP, un épisode de 45 min 15 XP.</li>
  <li><strong>+10 XP</strong> à ta première visite du portail, une fois par jour.</li>
  <li><strong>+5 XP</strong> par nouvelle demande, jusqu'à 25 XP par jour.</li>
  <li><strong>+100 XP</strong> par sondage ouvert à tout le monde, une seule fois : aussitôt si chacun peut voir qui a répondu quoi, sinon à la fin du sondage.</li>
  <li><strong>Les trophées</strong> : chacun rapporte son XP une seule fois, quand tu le débloques. Le montant s'affiche dans <strong>« Voir tous les trophées »</strong>, sur <strong>« Mon profil »</strong>. Un clic sur un trophée comme <strong>« Globe-Trotter »</strong> y montre les langues déjà comptées, et combien il en manque.</li>
</ul>
<p><strong>Ne rapportent rien :</strong> revoir le même titre dans les 24 heures, un titre laissé en pause ou passé en avance rapide, un titre lu en même temps qu'un autre sur ton compte. Un lecteur qui n'indique pas où il en est (certains lecteurs de fichiers) ne rapporte pas d'XP de visionnage. Les autres actions (créer un événement ou une liste publique, écrire dans le chat…) ne donnent pas d'XP, mais font avancer certains trophées.</p>
<p><strong>Périodes bonus :</strong> l'administrateur peut lancer une période pendant laquelle l'XP gagnée est multipliée.</p>
""".strip(),
        },
    },
    {
        "slug": "les-paliers-et-grades",
        "category": "profile",
        "icon": "Trophy",
        "sort_order": 20,
        "fr": {
            "title": "Les paliers et les grades",
            "body_html": """
<p>Chaque niveau t'attribue un <strong>grade</strong> et un <strong>titre</strong>. Le grade change le style de ta carte : couleur de bordure, halo, particules autour de l'avatar. Le titre s'affiche à côté de ton pseudo.</p>
<table>
  <thead>
    <tr><th>Niveaux</th><th>Grade</th><th>Titre</th></tr>
  </thead>
  <tbody>
    <tr><td>1 → 2</td><td>Bronze</td><td>Spectateur</td></tr>
    <tr><td>3 → 5</td><td>Bronze</td><td>Amateur</td></tr>
    <tr><td>6 → 10</td><td>Argent</td><td>Habitué</td></tr>
    <tr><td>11</td><td>Or</td><td>Habitué</td></tr>
    <tr><td>12 → 19</td><td>Or</td><td>Passionné</td></tr>
    <tr><td>20 → 29</td><td>Platine</td><td>Expert</td></tr>
    <tr><td>30 → 39</td><td>Diamant</td><td>Maître</td></tr>
    <tr><td>40 → 49</td><td>Maître</td><td>Maître</td></tr>
    <tr><td>50</td><td>Légendaire</td><td>Légende</td></tr>
  </tbody>
</table>
<p>Chaque niveau demande plus d'XP que le précédent. Le niveau 50, la <em>Légende</em>, demande 127 500 XP : plus d'un an, même pour un très gros spectateur.</p>
<p>Ton niveau suit ton XP : il peut baisser si de l'XP t'est retirée, par exemple quand un trophée gagné par erreur est retiré.</p>
""".strip(),
        },
    },
    {
        "slug": "le-classement-mensuel",
        "category": "profile",
        "icon": "Medal",
        "sort_order": 30,
        "fr": {
            "title": "Le classement mensuel",
            "body_html": """
<p>Le <strong>classement</strong> compare l'activité des membres. Sur <strong>« Mon profil »</strong>, le bloc <strong>« Classement ce mois »</strong> montre ta place, et la carte <strong>« Classement »</strong> les premiers du moment. Touche le titre de la carte pour voir le classement complet.</p>
<p><strong>Quatre périodes :</strong> <em>Aujourd'hui</em>, <em>Semaine</em>, <em>Mois</em> et <em>Tout temps</em>. La semaine commence le lundi et le mois le 1er : à chaque nouvelle période, tout le monde repart de zéro.</p>
<p><strong>Ce qui compte :</strong> seulement l'XP gagnée par ton activité sur la période, c'est-à-dire les films et épisodes regardés, les visites et les demandes. L'XP des trophées et des sondages fait monter ton niveau, pas ton classement.</p>
<ul>
  <li>Ta <strong>place</strong> (#1, #2…) et ton <strong>« Top x% »</strong> te situent parmi les membres classés ce mois-ci.</li>
  <li>Dans ce bloc, l'écart (par exemple « +2 places ») compare ta place à celle de la fin du mois dernier. Dans la carte et le classement complet, la petite flèche compare avec la veille, la semaine dernière ou le mois dernier, selon la période choisie.</li>
  <li>Tant que tu n'as rien gagné sur la période, tu n'apparais pas.</li>
</ul>
<p><strong>Qui y figure :</strong> les membres au profil <em>public</em>. Si tu passes ton profil en <em>Privé</em> (<strong>Paramètres → Visibilité</strong>), tu disparais du classement, mais tu continues à gagner de l'XP.</p>
<p>Finir un mois dans le top 10, le top 5, le top 3 ou à la première place débloque les trophées <strong>« Compétiteur »</strong>.</p>
""".strip(),
        },
    },
    {
        "slug": "comment-fonctionnent-les-recommandations",
        "category": "profile",
        "icon": "Wand2",
        "sort_order": 40,
        "fr": {
            "title": "Comment fonctionnent les recommandations ?",
            "body_html": """
<p>L'accueil et <strong>« Mon profil »</strong> te proposent des titres choisis pour toi. Chaque rangée a sa façon de faire :</p>
<ul>
  <li><strong>« Reprendre la lecture »</strong> : ce que tu as commencé sur Emby sans le finir.</li>
  <li><strong>« Recommandés pour vous »</strong> : des films et des séries dans tes trois premiers genres préférés. S'il y en a moins de trois, ceux que tu regardes le plus en ce moment complètent. Les titres déjà dans la bibliothèque n'y sont pas : c'est là que tu trouves des idées de demandes.</li>
  <li><strong>« Parce que vous avez regardé… »</strong> : des titres proches du dernier film, ou de la dernière série, que tu as regardé.</li>
  <li><strong>« Basé sur vos préférences »</strong> : les titres les plus populaires de tes genres préférés.</li>
  <li><strong>« Les séries non terminées »</strong> : celles que tu as commencées, la plus proche de la fin d'abord.</li>
</ul>
<p><strong>Pour de meilleures idées :</strong> coche tes genres dans <strong>Paramètres → Préférences</strong>, partie <strong>« Mes genres préférés »</strong>. Le reste vient tout seul, de ce que tu regardes sur Emby. Une rangée vide ne s'affiche pas : avec un compte neuf, elles apparaissent au fil de tes visionnages.</p>
""".strip(),
        },
    },
    {
        "slug": "choisir-son-pseudo",
        "category": "profile",
        "icon": "AtSign",
        "sort_order": 50,
        "fr": {
            "title": "Choisir son pseudo",
            "body_html": """
<p>À ta première connexion sur le portail, MediaKeeper te demande de <strong>choisir un pseudo</strong>. En attendant, les autres membres voient un pseudo provisoire tiré au hasard (« Renard-Bleu-42 ») : il ne peut pas être gardé. Quelques règles à connaître :</p>
<ul>
  <li>Le pseudo doit être <strong>unique</strong> sur la plateforme (insensible à la casse : « Lola » et « lola » sont identiques).</li>
  <li>Longueur entre 3 et 50 caractères (2 suffisent en chinois ou en coréen). Pour le minimum, seuls comptent les lettres, les chiffres et les symboles.</li>
  <li>Certains noms sont <strong>réservés</strong> et refusés, ainsi que leurs imitations et les pseudos où on les lit comme un mot (<em>SuperAdmin</em>, <em>Joe Root</em>) : <em>admin, administrator, administrateur, root</em>.</li>
  <li>Si le pseudo est déjà pris, MediaKeeper te propose <strong>jusqu'à 5 suggestions</strong> libres (avec un suffixe numérique).</li>
  <li>Si un administrateur réinitialise ton pseudo, choisis-en un nouveau : l'ancien n'est plus accepté.</li>
</ul>
<p><strong>Un changement tous les six mois :</strong> une fois ton pseudo choisi ou modifié, il est bloqué pendant <strong>180 jours</strong>. Les autres membres savent ainsi toujours à qui ils ont affaire.</p>
<p>Une faute de frappe, une bonne raison ? L'administrateur peut le changer avant.</p>
""".strip(),
        },
    },
    {
        "slug": "ajouter-un-avatar-perso",
        "category": "profile",
        "icon": "ImagePlus",
        "sort_order": 60,
        "fr": {
            "title": "Ajouter un avatar personnalisé",
            "body_html": """
<p>Au départ, ton avatar est celui d'Emby. Pour mettre l'image de ton choix, ouvre <strong>Paramètres → Identité</strong> et touche <strong>« Choisir une image »</strong>.</p>
<ul>
  <li><strong>Formats acceptés</strong> : JPG, PNG, WebP ou GIF, <strong>5 Mo</strong> au plus.</li>
  <li>Choisis de préférence une image <strong>carrée</strong>, d'au moins 256 pixels de côté.</li>
  <li>Elle est enregistrée <strong>dès que tu la choisis</strong>, sans passer par « Enregistrer ».</li>
</ul>
<p>Ton image remplace celle d'Emby partout sur le portail. Pour revenir à celle d'Emby, touche <strong>« Retirer »</strong>.</p>
""".strip(),
        },
    },
    {
        "slug": "visibilite-du-profil",
        "category": "profile",
        "icon": "Eye",
        "sort_order": 70,
        "fr": {
            "title": "Visibilité du profil",
            "body_html": """
<p>Dans <strong>Paramètres → Visibilité</strong>, tu choisis qui peut ouvrir ton profil :</p>
<ul>
  <li><strong>« Public »</strong> : tu es dans le classement, et les autres membres peuvent ouvrir ta page. Ils y voient ton niveau, ton XP, ta place, tes trophées, tes genres et ta bio. On peut t'inviter à une soirée ciné privée.</li>
  <li><strong>« Privé »</strong> : tu disparais du classement, et ta page affiche <em>« Ce profil est privé »</em>. On ne peut plus t'inviter à une soirée privée. Tu gagnes toujours de l'XP et des trophées.</li>
</ul>
<p>Le changement prend effet dès que tu touches <strong>« Enregistrer »</strong>, et tu peux revenir en arrière quand tu veux. Pour voir ta page comme les autres la voient, touche <strong>« Voir mon profil public »</strong>, en haut des Paramètres.</p>
<p>Si l'administrateur a fixé ta visibilité, le choix est grisé. Tes <strong>listes</strong> ont leur propre réglage, liste par liste.</p>
<p>Ta <strong>« Rétrospective »</strong> raconte ton année, depuis le menu de ton avatar. Toi seul la vois, même avec un profil public. Un membre qui finit souvent à une place de toi au classement du mois peut seulement te découvrir dans la sienne, sous <strong>« Votre plus grand rival »</strong>, avec ce que ton profil public et le classement montrent déjà. Avec un profil privé, tu n'y apparais jamais.</p>
""".strip(),
        },
    },
    {
        "slug": "parametrer-son-compte",
        "category": "profile",
        "icon": "Settings",
        "sort_order": 80,
        "fr": {
            "title": "Paramétrer son compte",
            "body_html": """
<p>Ouvre le menu de ton avatar, en haut à droite, puis <strong>« Paramètres »</strong>. Les réglages sont rangés par onglet :</p>
<ul>
  <li><strong>« Identité »</strong> : ton image, ton pseudo et ta bio.</li>
  <li><strong>« Apparence »</strong> : le titre affiché sur ta carte et l'effet animé autour de ton avatar, gagnés avec les trophées.</li>
  <li><strong>« Préférences »</strong> : la langue, tes genres préférés, et l'option pour masquer les contenus adultes.</li>
  <li><strong>« Notifications »</strong> : ce qui te prévient, quand, et sur quels appareils.</li>
  <li><strong>« Visibilité »</strong> : profil public ou privé.</li>
  <li><strong>« Compte »</strong> : ton identifiant Emby et la date de fin de ton accès, s'il en a une.</li>
  <li><strong>« Confidentialité »</strong>, si l'administrateur l'a activée : exporter tes données ou supprimer ton compte.</li>
</ul>
<p><strong>Enregistrer :</strong> touche <strong>« Enregistrer »</strong>, en bas de la page, après tes changements. Deux choses s'enregistrent toutes seules : ton image et tes notifications.</p>
<p><strong>Mot de passe :</strong> c'est celui d'Emby, il se change dans Emby. Le changer ne déconnecte pas les appareils où le portail est déjà ouvert : pour les déconnecter, demande à l'administrateur.</p>
""".strip(),
        },
    },
]
