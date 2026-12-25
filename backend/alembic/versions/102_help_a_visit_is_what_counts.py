"""Say in the help that a visit is what counts, and that it gives 10 XP a day

Three starter articles still spoke of signing in: « Comment gagner de l'XP ? », with its
former 2 XP, « Le classement mensuel » and « Les quotas de demandes ». The XP of the day is
given at the first visit, and the automatic quota counts the days visited.

As 071, 074, 079, 091 and 095 did, this rewrites the French text of each article that still
holds its last starter title and text, whatever its slug became: same words, tags, links
and pictures, spacing and entity spelling aside. Its English text is rewritten too while
it is still the English starter. An article whose French the admin retouched, or that sits
in the trash, is left alone, its English too. ``sanitize_html`` is imported only when an
article exists, so a fresh install never couples to app code. Offline (``--sql``) it
renders nothing: finding an untouched article needs the rows. Irreversible on purpose:
``downgrade`` is a no-op, the older code reading the new text just as well.

Revision ID: 102_help_a_visit_is_what_counts
Revises: 101_what_each_library_holds
Create Date: 2026-12-25
"""
import html

import sqlalchemy as sa
from alembic import context, op

revision = "102_help_a_visit_is_what_counts"
down_revision = "101_what_each_library_holds"
branch_labels = None
depends_on = None

XP_FR = """
<p>L'<strong>XP</strong> (points d'expérience) fait monter ton <strong>niveau</strong>, jusqu'au niveau 50. Ta barre d'XP et ton niveau sont sur <strong>« Mon profil »</strong>.</p>
<p><strong>Ce qui rapporte de l'XP :</strong></p>
<ul>
  <li><strong>+20 XP par heure</strong> de film ou d'épisode vu en entier : la fin atteinte et au moins les trois quarts de sa durée vraiment regardés. Un film de 2 h rapporte 40 XP, un épisode de 45 min 15 XP.</li>
  <li><strong>+2 XP</strong> quand tu te connectes au portail, une fois par jour.</li>
  <li><strong>+5 XP</strong> par nouvelle demande, jusqu'à 25 XP par jour.</li>
  <li><strong>Les trophées</strong> : chacun rapporte son XP une seule fois, quand tu le débloques. Le montant s'affiche dans <strong>« Voir tous les trophées »</strong>, sur <strong>« Mon profil »</strong>.</li>
</ul>
<p><strong>Ne rapportent rien :</strong> revoir le même titre dans les 24 heures, un titre laissé en pause ou passé en avance rapide, un titre lu en même temps qu'un autre sur ton compte. Un lecteur qui n'indique pas où il en est (certains lecteurs de fichiers) ne rapporte pas d'XP de visionnage. Les autres actions (créer un événement ou une liste publique, écrire dans le chat…) ne donnent pas d'XP, mais font avancer certains trophées.</p>
<p><strong>Périodes bonus :</strong> l'administrateur peut lancer une période pendant laquelle l'XP gagnée est multipliée.</p>
"""

XP_EN = """
<p><strong>XP</strong> (experience points) raises your <strong>level</strong>, up to level 50. Your XP bar and your level are on <strong>“My profile”</strong>.</p>
<p><strong>What earns XP:</strong></p>
<ul>
  <li><strong>+20 XP per hour</strong> of a movie or episode watched to the end: the end reached and at least three quarters of its length really watched. A 2-hour movie gives 40 XP, a 45-minute episode 15 XP.</li>
  <li><strong>+2 XP</strong> when you sign in to the portal, once a day.</li>
  <li><strong>+5 XP</strong> per new request, up to 25 XP a day.</li>
  <li><strong>Trophies</strong>: each one gives its XP only once, when you unlock it. The amount shows in <strong>“See all trophies”</strong>, on <strong>“My profile”</strong>.</li>
</ul>
<p><strong>What gives nothing:</strong> watching the same title again within 24 hours, a title left paused or fast-forwarded, a title played at the same time as another one on your account. A player that does not report where it is (some file players) gives no watch XP. Other actions (creating an event or a public list, writing in the chat…) give no XP, but they move some trophies forward.</p>
<p><strong>Bonus periods:</strong> the administrator can start a period during which the XP you earn is multiplied.</p>
"""

RANKING_FR = """
<p>Le <strong>classement</strong> compare l'activité des membres. Sur <strong>« Mon profil »</strong>, le bloc <strong>« Classement ce mois »</strong> montre ta place, et la carte <strong>« Classement »</strong> les premiers du moment. Touche le titre de la carte pour voir le classement complet.</p>
<p><strong>Quatre périodes :</strong> <em>Aujourd'hui</em>, <em>Semaine</em>, <em>Mois</em> et <em>Tout temps</em>. La semaine commence le lundi et le mois le 1er : à chaque nouvelle période, tout le monde repart de zéro.</p>
<p><strong>Ce qui compte :</strong> seulement l'XP gagnée par ton activité sur la période, c'est-à-dire les films et épisodes regardés, les connexions et les demandes. L'XP des trophées fait monter ton niveau, pas ton classement.</p>
<ul>
  <li>Ta <strong>place</strong> (#1, #2…) et ton <strong>« Top x% »</strong> te situent parmi les membres classés ce mois-ci.</li>
  <li>Dans ce bloc, l'écart (par exemple « +2 places ») compare ta place à celle de la fin du mois dernier. Dans la carte et le classement complet, la petite flèche compare avec la veille, la semaine dernière ou le mois dernier, selon la période choisie.</li>
  <li>Tant que tu n'as rien gagné sur la période, tu n'apparais pas.</li>
</ul>
<p><strong>Qui y figure :</strong> les membres au profil <em>public</em>. Si tu passes ton profil en <em>Privé</em> (<strong>Paramètres → Visibilité</strong>), tu disparais du classement, mais tu continues à gagner de l'XP.</p>
<p>Finir un mois dans le top 10, le top 5, le top 3 ou à la première place débloque les trophées <strong>« Compétiteur »</strong>.</p>
"""

RANKING_EN = """
<p>The <strong>leaderboard</strong> compares the members' activity. On <strong>“My profile”</strong>, the <strong>“This month's ranking”</strong> block shows your place, and the <strong>“Ranking”</strong> card shows the current leaders. Tap the card's title to see the full leaderboard.</p>
<p><strong>Four periods:</strong> <em>Today</em>, <em>Week</em>, <em>Month</em> and <em>All time</em>. The week starts on Monday and the month on the 1st: with each new period, everyone starts again from zero.</p>
<p><strong>What counts:</strong> only the XP your activity earns during the period, that is movies and episodes watched, sign-ins and requests. Trophy XP raises your level, not your place on the leaderboard.</p>
<ul>
  <li>Your <strong>place</strong> (#1, #2…) and your <strong>“Top x%”</strong> show where you stand among the members ranked this month.</li>
  <li>In that block, the gap (for example “+2 places”) compares your place with the one you had at the end of last month. In the card and the full leaderboard, the small arrow compares with the day before, last week or last month, depending on the period chosen.</li>
  <li>As long as you have earned nothing during the period, you do not appear.</li>
</ul>
<p><strong>Who is on it:</strong> members with a <em>public</em> profile. If you switch your profile to <em>Private</em> (<strong>Settings → Visibility</strong>), you disappear from the leaderboard, but you keep earning XP.</p>
<p>Ending a month in the top 10, the top 5, the top 3 or in first place unlocks the <strong>“Competitor”</strong> trophies.</p>
"""

QUOTA_FR = """
<p>Le nombre de demandes que tu peux envoyer est limité <strong>par mois</strong>. C'est l'administrateur qui fixe cette limite, pour chaque membre.</p>
<ul>
  <li><strong>Chaque demande envoyée compte</strong>, quelle que soit la suite : approuvée, disponible ou refusée, elle reste comptée jusqu'à la fin du mois. Une demande renvoyée après un refus compte aussi.</li>
  <li>Une série compte pour <strong>une seule demande</strong>, même si tu coches plusieurs saisons.</li>
  <li>Le compteur repart à zéro <strong>le 1er de chaque mois</strong>.</li>
</ul>
<p><strong>Pour suivre ton compteur :</strong></p>
<ul>
  <li>Dans la fenêtre <strong>« Quoi de neuf aujourd'hui ? »</strong> (menu de ton avatar), case <strong>« Demandes restantes »</strong>.</li>
  <li>Après chaque demande, un message t'indique combien tu en as utilisé ce mois-ci.</li>
  <li>Tes demandes et leur état sont dans <strong>« Mes demandes »</strong>, sur <strong>« Mon profil »</strong>.</li>
</ul>
<p>Quand la limite est atteinte, le portail affiche <em>« Vous avez atteint votre quota de demandes pour ce mois. »</em> Attends le mois suivant, ou parles-en à l'administrateur.</p>
<p>L'administrateur peut aussi te laisser des demandes <strong>illimitées</strong>, ou choisir un quota <strong>automatique</strong> : il monte peu à peu quand tu es actif (visionnages, connexions, demandes, listes, tickets) et ne baisse qu'après une longue absence.</p>
"""

QUOTA_EN = """
<p>The number of requests you can send is limited <strong>per month</strong>. The administrator sets this limit, for each member.</p>
<ul>
  <li><strong>Every request you send counts</strong>, whatever happens next: approved, available or rejected, it stays counted until the end of the month. A request sent again after a rejection counts too.</li>
  <li>A series counts as <strong>a single request</strong>, even if you tick several seasons.</li>
  <li>The counter goes back to zero <strong>on the 1st of each month</strong>.</li>
</ul>
<p><strong>To follow your counter:</strong></p>
<ul>
  <li>In the <strong>“Today's digest”</strong> window (your avatar menu), the <strong>“Requests left”</strong> box.</li>
  <li>After each request, a message tells you how many you have used this month.</li>
  <li>Your requests and their status are in <strong>“My requests”</strong>, on <strong>“My profile”</strong>.</li>
</ul>
<p>When the limit is reached, the portal shows <em>“You've reached your monthly request quota.”</em> Wait for the next month, or talk to the administrator.</p>
<p>The administrator can also give you <strong>unlimited</strong> requests, or choose an <strong>automatic</strong> quota: it rises little by little while you are active (viewing, sign-ins, requests, lists, tickets) and only drops after a long absence.</p>
"""

# slug -> lang -> the title and the body it is found by, what changes in it, and into what.
ARTICLES = {
    "comment-gagner-de-l-xp": {
        "fr": (
            "Comment gagner de l'XP ?", XP_FR,
            "<li><strong>+2 XP</strong> quand tu te connectes au portail, une fois par jour.</li>",
            "<li><strong>+10 XP</strong> à ta première visite du portail, une fois par jour.</li>",
        ),
        "en": (
            "How do I earn XP?", XP_EN,
            "<li><strong>+2 XP</strong> when you sign in to the portal, once a day.</li>",
            "<li><strong>+10 XP</strong> for your first visit to the portal, once a day.</li>",
        ),
    },
    "le-classement-mensuel": {
        "fr": (
            "Le classement mensuel", RANKING_FR,
            "les films et épisodes regardés, les connexions et les demandes",
            "les films et épisodes regardés, les visites et les demandes",
        ),
        "en": (
            "The monthly leaderboard", RANKING_EN,
            "movies and episodes watched, sign-ins and requests",
            "movies and episodes watched, visits and requests",
        ),
    },
    "les-quotas-de-demandes": {
        "fr": (
            "Les quotas de demandes", QUOTA_FR,
            "(visionnages, connexions, demandes, listes, tickets)",
            "(visionnages, visites, demandes, listes, tickets)",
        ),
        "en": (
            "Request quotas", QUOTA_EN,
            "(viewing, sign-ins, requests, lists, tickets)",
            "(viewing, visits, requests, lists, tickets)",
        ),
    },
}


def shape(body: str | None) -> str:
    """Tags, links and words of a body, its spacing and entity spelling aside."""
    spaced = html.unescape(body or "").replace("<", " <").replace(">", "> ")
    return " ".join(spaced.split())


def _rewrite(bind, row_id: int, body: str) -> None:
    bind.execute(
        sa.text(
            "UPDATE help_article_translations "
            "SET body_html = :body, updated_at = CURRENT_TIMESTAMP WHERE id = :id"
        ),
        {"body": body, "id": row_id},
    )


def _rewrite_article(bind, french: tuple[str, ...], english: tuple[str, ...]) -> None:
    fr_title, fr_body, *fr_change = french
    en_title, en_body, *en_change = english
    # Found by its starter title, not its slug: an older editor save could move a
    # starter article's slug without touching a word of it.
    rows = bind.execute(
        sa.text(
            "SELECT t.id, t.article_id, t.body_html FROM help_article_translations t "
            "JOIN help_articles a ON a.id = t.article_id "
            "WHERE t.lang = 'fr' AND a.deleted_at IS NULL AND t.title = :title"
        ),
        {"title": fr_title},
    ).fetchall()
    if not rows:
        return

    from services.portal.help_sanitize import sanitize_html

    for row_id, article_id, body in rows:
        if shape(body) != shape(sanitize_html(fr_body.strip())):
            continue
        _rewrite(bind, row_id, sanitize_html(fr_body.replace(*fr_change).strip()))
        translated = bind.execute(
            sa.text(
                "SELECT id, title, body_html FROM help_article_translations "
                "WHERE article_id = :article AND lang = 'en'"
            ),
            {"article": article_id},
        ).first()
        if (
            translated is not None
            and translated.title == en_title
            and shape(translated.body_html) == shape(sanitize_html(en_body.strip()))
        ):
            _rewrite(bind, translated.id, sanitize_html(en_body.replace(*en_change).strip()))


def upgrade() -> None:
    if context.is_offline_mode():
        return
    for texts in ARTICLES.values():
        _rewrite_article(op.get_bind(), texts["fr"], texts["en"])


def downgrade() -> None:
    # Irreversible on purpose: the older code reads the new text just as well.
    pass
