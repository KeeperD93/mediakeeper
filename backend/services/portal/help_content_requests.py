"""Help Center seed — Portal / Requests category."""
from __future__ import annotations

HELP_REQUESTS: list[dict] = [
    {
        "slug": "comment-faire-une-demande",
        "category": "requests",
        "icon": "Send",
        "sort_order": 10,
        "fr": {
            "title": "Comment faire une demande ?",
            "body_html": """
<p>MediaKeeper te permet de demander un film ou une série qui n'est pas encore dans la bibliothèque. Tout se fait depuis la page d'accueil ou la recherche :</p>
<ol>
  <li>Sur la <strong>page d'accueil</strong>, un titre mis en avant se demande directement avec le bouton <strong>« Demander »</strong>.</li>
  <li>Sinon, tape son nom dans <strong>« Rechercher »</strong>, en haut (la loupe sur téléphone), puis choisis une suggestion ou parcours les résultats.</li>
  <li>Ouvre la fiche du titre et touche <strong>« Demander »</strong>. À la souris, le bouton apparaît aussi sur l'affiche, dans les résultats.</li>
  <li>Dans la fenêtre <strong>« Faire une demande »</strong>, valide. Pour une série, coche d'abord les saisons voulues.</li>
</ol>
<p>Le titre passe à <em>« Demandé »</em>. Une fois la demande approuvée et le titre ajouté, la cloche des notifications te prévient qu'il est disponible.</p>
""".strip(),
        },
    },
    {
        "slug": "les-differents-tags",
        "category": "requests",
        "icon": "Tags",
        "sort_order": 20,
        "fr": {
            "title": "Où en est ta demande ?",
            "body_html": """
<p>L'affiche d'un titre demandé porte une étiquette, partout sur le portail et dans <strong>« Mes demandes »</strong>, sur <strong>« Mon profil »</strong>. Elle dit où en est la demande :</p>
<ul>
  <li><strong>« Demandé »</strong> : l'administrateur ne l'a pas encore traitée.</li>
  <li><strong>« Approuvé »</strong> : elle est acceptée, le titre n'est pas encore dans la bibliothèque.</li>
  <li><strong>« Disponible »</strong> : le titre est arrivé, tu peux le lancer. Pour une série, <strong>« Partiellement disponible »</strong> veut dire qu'il manque encore des épisodes.</li>
  <li><strong>« Rejeté »</strong> : elle n'a pas été retenue. Tu peux redemander le titre plus tard ; cela compte comme une nouvelle demande.</li>
</ul>
<p><strong>La cloche te prévient</strong> quand ta demande est acceptée, quand le titre arrive, et si elle est refusée, avec le motif quand l'administrateur en a écrit un.</p>
<p>Si quelqu'un d'autre a déjà demandé un titre, son étiquette est déjà là : inutile de le demander une seconde fois.</p>
""".strip(),
        },
    },
    {
        "slug": "les-quotas-de-demandes",
        "category": "requests",
        "icon": "Gauge",
        "sort_order": 30,
        "fr": {
            "title": "Les quotas de demandes",
            "body_html": """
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
<p>L'administrateur peut aussi te laisser des demandes <strong>illimitées</strong>, ou choisir un quota <strong>automatique</strong> : il monte peu à peu quand tu es actif (visionnages, visites, demandes, listes, problèmes signalés) et ne baisse qu'après une longue absence.</p>
""".strip(),
        },
    },
]
