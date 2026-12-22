"""Rewrite two help articles the admin never edited: notifications, events

What notifies a member is now theirs to choose, line by line, and everything goes
out to their devices: « Les notifications — à quoi servent-elles ? » still said that
only the requests that became available did. « Le calendrier et la création
d'événements » listed what an event tells without the reminder, fifteen minutes
before it starts.

As 071, 074 and 079 did, this rewrites the French text of each article that still
holds its last starter title and text, whatever its slug became: same words, tags,
links and pictures, spacing and entity spelling aside. Its English text is rewritten
too while it is still the English starter. An article whose French the admin
retouched, or that sits in the trash, is left alone, its English too.
``sanitize_html`` is imported only when an article exists, so a fresh install never
couples to app code. Offline (``--sql``) it renders nothing: finding an untouched
article needs the rows. Irreversible on purpose: ``downgrade`` is a no-op, the older
code reading the new text just as well.

Revision ID: 091_help_what_notifies_you
Revises: 090_a_title_can_be_marked_adult_by_hand
Create Date: 2026-12-22
"""
import html

import sqlalchemy as sa
from alembic import context, op

revision = "091_help_what_notifies_you"
down_revision = "090_a_title_can_be_marked_adult_by_hand"
branch_labels = None
depends_on = None

NOTIFICATIONS_FR_OLD = """
<p>Les notifications te tiennent au courant de tout ce qui te concerne sur le portail, sans avoir à le rafraîchir.</p>
<p><strong>Ce qui te notifie :</strong></p>
<ul>
  <li>Une de tes demandes change de statut (validée, en cours, disponible, refusée).</li>
  <li>Le contenu que tu as demandé est <strong>maintenant disponible</strong> sur Emby.</li>
  <li>Quelqu'un te <strong>répond</strong> sur un ticket ou un commentaire.</li>
  <li>Tu débloques un <strong>trophée</strong>.</li>
  <li>Tu changes de <strong>palier de niveau</strong>.</li>
  <li>Tu es <strong>invité à un événement</strong> (watch party, événement saisonnier).</li>
  <li>Une de tes <strong>listes collaboratives</strong> est modifiée.</li>
</ul>
<p><strong>Sur ton téléphone ou ton navigateur :</strong> dans <strong>Paramètres → Notifications</strong>, le bouton <strong>« Activer les notifications »</strong> demande l'autorisation à l'appareil que tu utilises, puis l'ajoute à la liste de tes appareils. Le bouton <strong>« Envoyer un essai »</strong> vérifie qu'elles arrivent vraiment, portail fermé.</p>
<ul>
  <li>À refaire sur <strong>chaque appareil</strong> : l'autorisation ne vaut que pour celui que tu utilises.</li>
  <li>Sur <strong>iPhone et iPad</strong>, ajoute d'abord le portail à ton écran d'accueil, puis ouvre-le depuis son icône.</li>
  <li>Si tu as refusé l'autorisation, le navigateur ne la redemande jamais : il faut la rétablir dans ses réglages, puis revenir ici.</li>
  <li>Pour l'instant, seules les <strong>demandes devenues disponibles</strong> partent sur l'appareil ; les autres suivront.</li>
</ul>
<p>Les notifications de la cloche, elles, arrivent dans tous les cas : ce que tu actives sur un appareil ne change rien à ce que tu retrouves en ouvrant le portail.</p>
"""

NOTIFICATIONS_FR_NEW = """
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

NOTIFICATIONS_EN_OLD = """
<p>Notifications keep you up to date with everything that concerns you on the portal, without refreshing it.</p>
<p><strong>What notifies you:</strong></p>
<ul>
  <li>One of your requests changes status (approved, in progress, available, rejected).</li>
  <li>The content you requested is <strong>now available</strong> on Emby.</li>
  <li>Someone <strong>replies</strong> to one of your tickets or comments.</li>
  <li>You unlock a <strong>trophy</strong>.</li>
  <li>You reach a new <strong>level tier</strong>.</li>
  <li>You are <strong>invited to an event</strong> (watch party, seasonal event).</li>
  <li>One of your <strong>collaborative lists</strong> changes.</li>
</ul>
<p><strong>On your phone or your browser:</strong> under <strong>Settings → Notifications</strong>, the <strong>“Turn notifications on”</strong> button asks the device you are using for permission, then adds it to your list of devices. The <strong>“Send a test”</strong> button checks that they really arrive, portal closed.</p>
<ul>
  <li>To do again on <strong>every device</strong>: permission only covers the one you are using.</li>
  <li>On <strong>iPhone and iPad</strong>, add the portal to your home screen first, then open it from its icon.</li>
  <li>If you refused permission, the browser never asks again: you have to restore it in its settings, then come back here.</li>
  <li>For now, only <strong>requests that became available</strong> go out to the device; the others will follow.</li>
</ul>
<p>The bell's notifications arrive either way: what you turn on for a device changes nothing to what you find when you open the portal.</p>
"""

NOTIFICATIONS_EN_NEW = """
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

EVENTS_FR_OLD = """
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
<p><strong>Notifications</strong> (la cloche) : tu es prévenu quand on t'invite, quand un invité répond à ton événement, quand un événement auquel tu es inscrit est annulé, ou si l'organisateur te retire. Un événement public est annoncé à tous les membres.</p>
<p>Participer ne rapporte pas d'XP en plus (le film regardé compte comme d'habitude). Créer des événements fait avancer les trophées <strong>« Organisateur »</strong>.</p>
"""

EVENTS_EN_OLD = """
<p><strong>Events</strong> are viewing sessions between members: a movie, a series or several titles in a row (a marathon), at a set date and time.</p>
<p><strong>Finding the calendar:</strong> tap the calendar icon in the top bar. On a phone, open your avatar menu, then <strong>“Calendar”</strong>. The <strong>“Upcoming events”</strong> list shows the ones you are invited to, the ones you created and every public event.</p>
<p><strong>Replying:</strong> tap an event to open it, then <strong>“Accept”</strong> or <strong>“Decline”</strong>. Once you are in, you can <strong>“Unsubscribe”</strong>. A public event with no seats left shows <em>“Full”</em>.</p>
<p><strong>Creating an event:</strong></p>
<ol>
  <li>Tap the round <strong>“+”</strong> button at the bottom right, then the <strong>“Create event”</strong> icon.</li>
  <li>Choose <strong>Private</strong> (by invitation) or <strong>Public</strong> (open to everyone).</li>
  <li>Give it a <strong>title</strong>, search for one or more <strong>movies or series</strong> already available, then pick the <strong>date</strong> and <strong>time</strong>.</li>
  <li>For a private event, add your <strong>guests</strong>: only members with a public profile can be invited. For a public event, choose the <strong>number of seats</strong>. You can add a <strong>comment</strong>.</li>
  <li>Tap <strong>“Create”</strong>.</li>
</ol>
<p><strong>When the time comes:</strong> 15 minutes before the start, the <strong>“Enter the room”</strong> button shows for the people taking part. The room opens in a new tab: you find the other participants there, the button to start the movie and the <strong>“Room chat”</strong>.</p>
<p><strong>Cancelling:</strong> if you created the event, open it and tap <strong>“Cancel event”</strong>.</p>
<p><strong>Notifications</strong> (the bell): you are told when someone invites you, when a guest replies to your event, when an event you joined is cancelled, or if the organizer removes you. A public event is announced to every member.</p>
<p>Taking part gives no extra XP (the movie you watch counts as usual). Creating events moves the <strong>“Organizer”</strong> trophies forward.</p>
"""

# One paragraph of the events article changes, the others stay word for word.
EVENTS_FR_NEW = EVENTS_FR_OLD.replace(
    """<p><strong>Notifications</strong> (la cloche) : tu es prévenu quand on t'invite, quand un invité répond à ton événement, quand un événement auquel tu es inscrit est annulé, ou si l'organisateur te retire. Un événement public est annoncé à tous les membres.</p>""",
    """<p><strong>Notifications</strong> (la cloche, et tes appareils si tu les y as activées) : tu es prévenu quand on t'invite, quand un invité répond à ton événement, quand un événement auquel tu es inscrit est annulé, si l'organisateur te retire, et <strong>15 minutes avant le début</strong>, quand la salle ouvre. Un événement public est annoncé à tous les membres.</p>""",
)
EVENTS_EN_NEW = EVENTS_EN_OLD.replace(
    """<p><strong>Notifications</strong> (the bell): you are told when someone invites you, when a guest replies to your event, when an event you joined is cancelled, or if the organizer removes you. A public event is announced to every member.</p>""",
    """<p><strong>Notifications</strong> (the bell, and your devices if you turned them on there): you are told when someone invites you, when a guest replies to your event, when an event you joined is cancelled, if the organizer removes you, and <strong>15 minutes before the start</strong>, when the room opens. A public event is announced to every member.</p>""",
)

# (French title, old, new), then the English ones.
ARTICLES = (
    (
        ("Les notifications — à quoi servent-elles ?", NOTIFICATIONS_FR_OLD, NOTIFICATIONS_FR_NEW),
        ("Notifications — what are they for?", NOTIFICATIONS_EN_OLD, NOTIFICATIONS_EN_NEW),
    ),
    (
        ("Le calendrier et la création d'événements", EVENTS_FR_OLD, EVENTS_FR_NEW),
        ("The calendar and creating events", EVENTS_EN_OLD, EVENTS_EN_NEW),
    ),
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
    bind = op.get_bind()
    for french, english in ARTICLES:
        _rewrite_article(bind, french, english)


def downgrade() -> None:
    # Irreversible on purpose: the older code reads the new text just as well.
    pass
