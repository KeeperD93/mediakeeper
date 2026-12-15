"""Rewrite the notifications help article the admin never edited

« Les notifications — à quoi servent-elles ? » sent the reader to « Paramètres →
Préférences → Notifications » to pick what notifies them, a screen that does not
exist: what the Notifications tab now holds is the permission of each device, a
test and the list of devices. As 071 and 074 did, this rewrites the French text
of the article that still holds its starter title and text, whatever its slug
became: same words, tags, links and pictures, spacing and entity spelling aside.
Its English text is rewritten too while it is still the English starter. An
article whose French the admin retouched, or that sits in the trash, is left
alone, its English too. ``sanitize_html`` is imported only when the article
exists, so a fresh install never couples to app code. Offline (``--sql``) it
renders nothing: finding an untouched article needs the rows. Irreversible on
purpose: ``downgrade`` is a no-op, the new text being right for the older code
too.

Revision ID: 079_help_notifications_rewrite
Revises: 078_a_device_holds_its_push_box
Create Date: 2026-12-14
"""
import html

import sqlalchemy as sa
from alembic import context, op

revision = "079_help_notifications_rewrite"
down_revision = "078_a_device_holds_its_push_box"
branch_labels = None
depends_on = None

FR_TITLE = "Les notifications — à quoi servent-elles ?"
EN_TITLE = "Notifications — what are they for?"

FR_OLD = """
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
<p>Tu peux désactiver chaque catégorie individuellement dans <strong>Paramètres → Préférences → Notifications</strong>. Les notifications critiques (sécurité du compte) restent toujours actives.</p>
"""

FR_NEW = """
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

EN_OLD = """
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
<p>You can turn off each category on its own in <strong>Settings → Preferences → Notifications</strong>. Critical notifications (account security) always stay on.</p>
"""

EN_NEW = """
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


def upgrade() -> None:
    if context.is_offline_mode():
        return
    bind = op.get_bind()
    # Found by its starter title, not its slug: an older editor save could move a
    # starter article's slug without touching a word of it.
    rows = bind.execute(
        sa.text(
            "SELECT t.id, t.article_id, t.body_html FROM help_article_translations t "
            "JOIN help_articles a ON a.id = t.article_id "
            "WHERE t.lang = 'fr' AND a.deleted_at IS NULL AND t.title = :title"
        ),
        {"title": FR_TITLE},
    ).fetchall()
    if not rows:
        return

    from services.portal.help_sanitize import sanitize_html

    for row_id, article_id, body in rows:
        if shape(body) != shape(sanitize_html(FR_OLD.strip())):
            continue
        _rewrite(bind, row_id, sanitize_html(FR_NEW.strip()))
        english = bind.execute(
            sa.text(
                "SELECT id, title, body_html FROM help_article_translations "
                "WHERE article_id = :article AND lang = 'en'"
            ),
            {"article": article_id},
        ).first()
        if (
            english is not None
            and english.title == EN_TITLE
            and shape(english.body_html) == shape(sanitize_html(EN_OLD.strip()))
        ):
            _rewrite(bind, english.id, sanitize_html(EN_NEW.strip()))


def downgrade() -> None:
    # Irreversible on purpose: the new text is right for the older code too.
    pass
