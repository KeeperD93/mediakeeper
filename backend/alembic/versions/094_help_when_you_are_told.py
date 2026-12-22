"""Add to the notifications help article what a member may pick: quiet hours, one summary

« Les notifications — à quoi servent-elles ? » said what notifies and not when. It gains
one part: the quiet hours, the daily summary, what goes past both, and the notifications
brought together as one.

As 071, 074, 079 and 091 did, this rewrites the French text of the article where it still
holds its last starter title and text, whatever its slug became: same words, tags, links
and pictures, spacing and entity spelling aside. Its English text is rewritten too while
it is still the English starter. An article whose French the admin retouched, or that sits
in the trash, is left alone, its English too. ``sanitize_html`` is imported only when an
article exists, so a fresh install never couples to app code. Offline (``--sql``) it
renders nothing: finding an untouched article needs the rows. Irreversible on purpose:
``downgrade`` is a no-op, the older code reading the new text just as well.

Revision ID: 094_help_when_you_are_told
Revises: 093_a_member_picks_when_they_are_told
Create Date: 2026-12-22
"""
import html

import sqlalchemy as sa
from alembic import context, op

revision = "094_help_when_you_are_told"
down_revision = "093_a_member_picks_when_they_are_told"
branch_labels = None
depends_on = None

FR_OLD = """
<p>Les notifications te tiennent au courant de tout ce qui te concerne sur le portail. Elles arrivent dans la <strong>cloche</strong>, en haut de l'écran, et aussi sur ton téléphone ou ton navigateur, portail fermé, si tu les y actives.</p>
<p><strong>Choisir ce qui te prévient :</strong> dans <strong>Paramètres → Notifications</strong>, la partie <strong>« Ce qui vous prévient »</strong> range tout par famille : tes demandes, tes problèmes, les soirées ciné, tes listes, le chat, la bibliothèque, ta progression, ton compte, le serveur. Touche une famille pour l'ouvrir, puis décoche ce dont tu ne veux pas être prévenu. C'est enregistré aussitôt, pour la cloche comme pour tous tes appareils.</p>
<ul>
  <li>Ce que tu décoches ne s'affiche <strong>plus du tout</strong>, même dans la cloche. Rien n'est perdu : tes demandes restent sur « Mon profil », tes problèmes dans « Problèmes », les soirées dans le calendrier.</li>
  <li>Les lignes marquées <strong>« Toujours activé »</strong> ne se décochent pas : la sécurité de ton compte et la fin de ton accès, la maintenance, les actualités et les messages de l'administration.</li>
  <li>Deux lignes sont décochées au départ : les nouveaux titres dans tes genres préférés, et ta série de jours qui s'arrête ce soir.</li>
</ul>
<p><strong>Sur ton téléphone ou ton navigateur :</strong> toujours dans <strong>Paramètres → Notifications</strong>, le bouton <strong>« Activer les notifications »</strong> demande l'autorisation à l'appareil que tu utilises, puis l'ajoute à la liste de tes appareils. Le bouton <strong>« Envoyer un essai »</strong> vérifie qu'elles arrivent vraiment, portail fermé.</p>
<ul>
  <li>À refaire sur <strong>chaque appareil</strong> : l'autorisation ne vaut que pour celui que tu utilises.</li>
  <li>Sur <strong>iPhone et iPad</strong>, ajoute d'abord le portail à ton écran d'accueil, puis ouvre-le depuis son icône.</li>
  <li>Si tu as refusé l'autorisation, le navigateur ne la redemande jamais : il faut la rétablir dans ses réglages, puis revenir ici.</li>
  <li>Quand tu <strong>te déconnectes</strong>, cet appareil ne reçoit plus rien. Tes notifications y reprennent toutes seules quand tu t'y reconnectes.</li>
  <li>Une seule chose reste dans la cloche : quelqu'un a copié une de tes listes.</li>
</ul>
"""
# What is added comes right after this line, the rest staying word for word.
FR_AFTER = """  <li>Deux lignes sont décochées au départ : les nouveaux titres dans tes genres préférés, et ta série de jours qui s'arrête ce soir.</li>
</ul>
"""
FR_ADDED = """<p><strong>Choisir quand :</strong> juste en dessous, la partie <strong>« Quand vous prévenir »</strong> règle ce qui arrive sur tes appareils. La cloche, elle, garde toujours tout.</p>
<ul>
  <li><strong>« Ne pas déranger »</strong> : rien n'arrive entre les deux heures choisies, 23 h et 7 h au départ. Tu retrouves tout dans la cloche.</li>
  <li><strong>« Un seul résumé par jour »</strong> : une seule notification, à l'heure de ton choix, à la place de toutes les autres. S'il n'y a rien de neuf, rien n'est envoyé.</li>
  <li>Une maintenance, la sécurité de ton compte et le rappel d'une soirée ciné à laquelle tu participes arrivent <strong>toujours aussitôt</strong>.</li>
  <li>Quand plusieurs notifications du même genre se suivent, la première arrive tout de suite et les autres sont <strong>réunies en une seule</strong>, cinq minutes plus tard.</li>
</ul>
"""

EN_OLD = """
<p>Notifications keep you up to date with everything that concerns you on the portal. They arrive in the <strong>bell</strong>, at the top of the screen, and on your phone or your browser too, portal closed, if you turn them on there.</p>
<p><strong>Choosing what notifies you:</strong> under <strong>Settings → Notifications</strong>, the <strong>“What notifies you”</strong> part sorts everything by family: your requests, your issues, movie nights, your lists, the chat, the library, your progress, your account, the server. Tap a family to open it, then uncheck what you do not want to hear about. It is saved at once, for the bell and for all your devices.</p>
<ul>
  <li>What you uncheck no longer shows <strong>at all</strong>, not even in the bell. Nothing is lost: your requests stay on “My profile”, your issues under “Issues”, movie nights in the calendar.</li>
  <li>The lines marked <strong>“Always on”</strong> cannot be unchecked: the security of your account and the end of your access, maintenance, the news and the messages from the administration.</li>
  <li>Two lines start unchecked: new titles in your favorite genres, and your run of days ending tonight.</li>
</ul>
<p><strong>On your phone or your browser:</strong> still under <strong>Settings → Notifications</strong>, the <strong>“Turn notifications on”</strong> button asks the device you are using for permission, then adds it to your list of devices. The <strong>“Send a test”</strong> button checks that they really arrive, portal closed.</p>
<ul>
  <li>To do again on <strong>every device</strong>: permission only covers the one you are using.</li>
  <li>On <strong>iPhone and iPad</strong>, add the portal to your home screen first, then open it from its icon.</li>
  <li>If you refused permission, the browser never asks again: you have to restore it in its settings, then come back here.</li>
  <li>When you <strong>sign out</strong>, this device gets nothing any more. Your notifications start again on it by themselves when you sign back in there.</li>
  <li>One thing only stays in the bell: somebody copied one of your lists.</li>
</ul>
"""
EN_AFTER = """  <li>Two lines start unchecked: new titles in your favorite genres, and your run of days ending tonight.</li>
</ul>
"""
EN_ADDED = """<p><strong>Choosing when:</strong> right below, the <strong>“When to notify you”</strong> part settles what reaches your devices. The bell always keeps everything.</p>
<ul>
  <li><strong>“Do not disturb”</strong>: nothing arrives between the two hours you pick, 23:00 and 07:00 at first. You find it all in the bell.</li>
  <li><strong>“One summary a day”</strong>: a single notification, at the hour of your choice, in place of all the others. When there is nothing new, nothing is sent.</li>
  <li>A maintenance, the security of your account and the reminder of a movie night you are going to <strong>always arrive at once</strong>.</li>
  <li>When several notifications of the same kind follow each other, the first one arrives right away and the others are <strong>brought together as one</strong>, five minutes later.</li>
</ul>
"""

# The title of each, the body it is found by, and the one it gets.
FRENCH = (
    "Les notifications — à quoi servent-elles ?", FR_OLD,
    FR_OLD.replace(FR_AFTER, FR_AFTER + FR_ADDED),
)
ENGLISH = (
    "Notifications — what are they for?", EN_OLD, EN_OLD.replace(EN_AFTER, EN_AFTER + EN_ADDED),
)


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


def _rewrite_article(bind, french: tuple[str, str, str], english: tuple[str, str, str]) -> None:
    fr_title, fr_old, fr_new = french
    en_title, en_old, en_new = english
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
        if shape(body) != shape(sanitize_html(fr_old.strip())):
            continue
        _rewrite(bind, row_id, sanitize_html(fr_new.strip()))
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
            and shape(translated.body_html) == shape(sanitize_html(en_old.strip()))
        ):
            _rewrite(bind, translated.id, sanitize_html(en_new.strip()))


def upgrade() -> None:
    if context.is_offline_mode():
        return
    _rewrite_article(op.get_bind(), FRENCH, ENGLISH)


def downgrade() -> None:
    # Irreversible on purpose: the older code reads the new text just as well.
    pass
