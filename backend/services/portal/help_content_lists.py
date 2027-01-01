"""Help Center seed — Lists category (lists, followed series, awaited films)."""

HELP_LISTS: list[dict] = [
    {
        "slug": "creer-et-partager-une-liste",
        "category": "lists",
        "icon": "ListChecks",
        "sort_order": 10,
        "fr": {
            "title": "Créer et partager une liste",
            "body_html": """
<p>Une <strong>liste</strong> garde des titres sous la main : ce que tu veux voir, tes films préférés, une idée de marathon. Elles sont dans <strong>« Listes »</strong>, l'icône de la barre du haut ; sur téléphone, dans le menu de ton avatar.</p>
<ol>
  <li>Touche <strong>« Nouvelle liste »</strong> et donne-lui un nom.</li>
  <li>Choisis qui la voit : <strong>« Privée »</strong> (toi seul), <strong>« Publique (lecture) »</strong> (tout le monde la voit, toi seul la modifies) ou <strong>« Collaborative »</strong> (tout le monde la voit et peut y ajouter des titres).</li>
  <li>Ajoute des titres avec le <strong>marque-page</strong> : il est sur la page de chaque titre et, à la souris, sur les affiches.</li>
</ol>
<ul>
  <li>L'onglet <strong>« Publiques »</strong> montre celles des autres membres. <strong>« Copier la liste »</strong> t'en donne une version à toi.</li>
  <li>Dans une liste <strong>« Collaborative »</strong>, chacun peut retirer ses titres, et toi, ceux de tout le monde. Ouvre-la pour voir ses contributeurs : tu peux en retirer un, qui n'y ajoutera plus rien.</li>
  <li>Dans celle d'un autre, ton pseudo s'affiche parmi les contributeurs, sauf avec un profil <strong>« Privé »</strong>. Pour la quitter, ouvre-la et touche <strong>« Quitter la liste »</strong> : tes titres partent avec toi.</li>
  <li>Quand un titre d'une de tes listes arrive dans la bibliothèque, la cloche te prévient.</li>
  <li>Elle te prévient aussi quand un autre membre ajoute un titre à une de tes listes, une seule fois s'il en ajoute plusieurs.</li>
  <li>Partager des listes publiques fait avancer le trophée <strong>« Curateur »</strong>.</li>
</ul>
""".strip(),
        },
    },
    {
        "slug": "suivre-une-serie-et-attendre-un-film",
        "category": "lists",
        "icon": "BellRing",
        "sort_order": 20,
        "fr": {
            "title": "Suivre une série, attendre un film",
            "body_html": """
<p>Le portail peut surveiller pour toi les nouveaux épisodes d'une série et la sortie d'un film.</p>
<p><strong>Une série :</strong> ouvre sa page et touche <strong>« Suivre »</strong>. Quand de nouveaux épisodes arrivent dans la bibliothèque, tu reçois <strong>une seule notification</strong> qui dit combien, même si toute une saison arrive d'un coup. Compte une heure environ après leur arrivée.</p>
<p><strong>Un film pas encore sorti :</strong> ouvre sa page et touche <strong>« Me prévenir à la sortie »</strong>. Tu es prévenu le jour de la sortie, puis quand le film arrive dans la bibliothèque. Le rappel disparaît ensuite tout seul.</p>
<ul>
  <li>Tes séries sont dans <strong>« Listes »</strong>, onglet <strong>« Suivies »</strong>. Tes films sont dans le calendrier, partie <strong>« Mes rappels »</strong>.</li>
  <li>Pour arrêter, touche la croix à côté du titre, ou, sur sa page, le bouton <strong>« Série suivie »</strong> ou <strong>« Rappel activé »</strong>.</li>
  <li>Suivre un titre n'est pas le demander : s'il n'est pas dans la bibliothèque, pense à <strong>« Demander »</strong>.</li>
  <li>Rien n'arrive ? Vérifie <strong>Paramètres → Notifications</strong>, famille <strong>« La bibliothèque »</strong>.</li>
</ul>
""".strip(),
        },
    },
]
