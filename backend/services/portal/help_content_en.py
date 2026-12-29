"""Help Center seed — English translation of every starter article, by slug.

``help_content`` attaches each one to its French entry as ``"en"``; a test
keeps both sets of slugs identical."""

HELP_EN: dict[str, dict[str, str]] = {
    "les-notifications": {
        "title": "Notifications — what are they for?",
        "body_html": """
<p>Notifications keep you up to date with everything that concerns you on the portal. They arrive in the <strong>bell</strong>, at the top of the screen, and on your phone or your browser too, portal closed, if you turn them on there.</p>
<p><strong>Choosing what notifies you:</strong> under <strong>Settings → Notifications</strong>, the <strong>“What notifies you”</strong> part sorts everything by family: your requests, your issues, movie nights, your lists, the chat, the library, your progress, your account, the server. Tap a family to open it, then uncheck what you do not want to hear about. It is saved at once, for the bell and for all your devices.</p>
<ul>
  <li>What you uncheck no longer shows <strong>at all</strong>, not even in the bell. Nothing is lost: your requests stay on “My profile”, your issues under “Issues”, movie nights in the calendar.</li>
  <li>The lines marked <strong>“Always on”</strong> cannot be unchecked: the security of your account and the end of your access, maintenance, the news, the new polls and the messages from the administration.</li>
  <li>A poll open for 7 days or more is recalled to you <strong>once a day</strong> as long as you have not answered. That reminder can be unchecked, in the server family: the poll is still announced when it opens.</li>
  <li>Two lines start unchecked: new titles in your favorite genres, and your run of days ending tonight.</li>
</ul>
<p><strong>Choosing when:</strong> right below, the <strong>“When to notify you”</strong> part settles what reaches your devices. The bell always keeps everything.</p>
<ul>
  <li><strong>“Do not disturb”</strong>: nothing arrives between the two hours you pick, 23:00 and 07:00 at first. You find it all in the bell.</li>
  <li><strong>“One summary a day”</strong>: a single notification, at the hour of your choice, in place of all the others. When there is nothing new, nothing is sent.</li>
  <li>A maintenance, the security of your account and the reminder of a movie night you are going to <strong>always arrive at once</strong>.</li>
  <li>When several notifications of the same kind follow each other, the first one arrives right away and the others are <strong>brought together as one</strong>, five minutes later.</li>
</ul>
<p><strong>On your phone or your browser:</strong> still under <strong>Settings → Notifications</strong>, the <strong>“Turn notifications on”</strong> button asks the device you are using for permission, then adds it to your list of devices. The <strong>“Send a test”</strong> button checks that they really arrive, portal closed.</p>
<ul>
  <li>To do again on <strong>every device</strong>: permission only covers the one you are using.</li>
  <li>On <strong>iPhone and iPad</strong>, add the portal to your home screen first, then open it from its icon.</li>
  <li>If you refused permission, the browser never asks again: you have to restore it in its settings, then come back here.</li>
  <li>When you <strong>sign out</strong>, this device gets nothing any more. Your notifications start again on it by themselves when you sign back in there.</li>
  <li>One thing only stays in the bell: somebody copied one of your lists.</li>
</ul>
""".strip(),
    },
    "repondre-a-un-sondage": {
        "title": "Answering a poll",
        "body_html": """
<p>The administrator can ask you a question. It shows in <strong>“Today's digest”</strong> for as long as the poll is open. That window opens by itself once a day, and opens again from the menu of your avatar.</p>
<p><strong>Answering:</strong> choose an answer, or several when that is allowed, or write your own in 500 characters at most. You can change your mind until the end.</p>
<p><strong>“See the votes”</strong> shows where each answer stands, even before you vote. Tap a bar to read the names of those who chose it, if the poll shows them. The administrator can also hide the answers: nobody else reads them then.</p>
<p><strong>Who will see your answer?</strong> It is written under each poll, before you answer. If the votes show without the names, somebody watching the poll as you answer can guess your answer. And when it is <strong>anonymous</strong>:</p>
<ul>
  <li>Nobody sees who answered what, not even the administrator, and it is written nowhere.</li>
  <li>Whoever runs the server could find out by modifying it, or by copying its files during the poll: no online vote can prevent that.</li>
  <li>What you write is read as is: avoid a detail only you would know.</li>
  <li>Your answer can only be changed where you gave it: same device, same browser. If that browser is cleared in the meantime, it still counts, but it can no longer be changed.</li>
  <li>The portal does not know which one is yours: it is not in the export of your data, and cannot be erased when you ask.</li>
</ul>
<p><strong>What you get:</strong> a poll open to everyone gives <strong>100 XP</strong>, only once, and counts for the <strong>“Model Citizen”</strong> trophy. The XP comes right away if everybody can see who answered what, at the end of the poll otherwise, for everyone at the same time.</p>
""".strip(),
    },
    "regarder-du-contenu-surprise": {
        "title": "Watch something at random (Surprise button)",
        "body_html": """
<p>Not sure what to watch? Tap the MediaKeeper logo, at the bottom right, then <strong>“Surprise me!”</strong>: the portal draws a title of the library at random.</p>
<ol>
  <li>Choose what you fancy: <strong>“Movie”</strong>, <strong>“Animated movie”</strong>, <strong>“TV show”</strong>, <strong>“Anime”</strong> or <strong>“Documentary”</strong>.</li>
  <li>Tap <strong>“Roll”</strong>. The draw stops on a title, with its poster, its synopsis and its rating.</li>
  <li>Watch the <strong>trailer</strong>, open the title in <strong>Emby</strong>, or tap <strong>“Try again”</strong>.</li>
</ol>
<p>Every available title takes part, those you have already watched included. The small speaker mutes the draw.</p>
<p>Using this button moves the <strong>“Lucky”</strong> trophy forward.</p>
""".strip(),
    },
    "comment-creer-un-ticket-de-probleme": {
        "title": "Reporting an issue",
        "body_html": """
<p>A movie with no sound, missing subtitles, playback that stops? Report it on the <strong>“Issues”</strong> page: the administrators reply to you in the same place.</p>
<ol>
  <li>Open <strong>“Issues”</strong>, then tap <strong>“Report an issue”</strong>.</li>
  <li>Choose <strong>“From my library”</strong> and search for the movie or the series. For a series, you can narrow it down to seasons or episodes. For anything else, choose <strong>“Off-library”</strong> and write what it is about.</li>
  <li>Choose the <strong>issue type</strong>: audio, subtitles, video, metadata, playback, file or other.</li>
  <li>Describe what happens: on <strong>which device</strong>, with which app, at <strong>what point</strong> of the movie, and the message shown if there is one.</li>
  <li>Tap <strong>“Save”</strong>. The administrators are told.</li>
</ol>
<p><strong>Following an issue:</strong> open it in the list to read the replies and write one. Its status changes over time: <em>“Open”</em>, <em>“In progress”</em>, <em>“Resolved”</em>, then <em>“Closed”</em>, where nobody can reply any more. The bell tells you of each reply, and when it is resolved.</p>
""".strip(),
    },
    "le-calendrier-et-les-evenements": {
        "title": "The calendar and creating events",
        "body_html": """
<p><strong>Events</strong> are viewing sessions between members: a movie, a series or several titles in a row (a marathon), at a set date and time.</p>
<p><strong>Finding the calendar:</strong> tap the calendar icon in the top bar. On a phone, open your avatar menu, then <strong>“Calendar”</strong>. The <strong>“Upcoming events”</strong> list shows the ones you are invited to, the ones you created and every public event.</p>
<p><strong>Replying:</strong> tap an event to open it, then <strong>“Accept”</strong> or <strong>“Decline”</strong>. Once you are in, you can <strong>“Unsubscribe”</strong>. A public event with no seats left shows <em>“Full”</em>.</p>
<p><strong>Creating an event:</strong></p>
<ol>
  <li>Tap the MediaKeeper logo, at the bottom right, then <strong>“Movie night”</strong>.</li>
  <li>Choose <strong>Private</strong> (by invitation) or <strong>Public</strong> (open to everyone).</li>
  <li>Give it a <strong>title</strong>, search for one or more <strong>movies or series</strong> already available, then pick the <strong>date</strong> and <strong>time</strong>.</li>
  <li>For a private event, add your <strong>guests</strong>: only members with a public profile can be invited. For a public event, choose the <strong>number of seats</strong>. You can add a <strong>comment</strong>.</li>
  <li>Tap <strong>“Create”</strong>.</li>
</ol>
<p><strong>When the time comes:</strong> 15 minutes before the start, the <strong>“Enter the room”</strong> button shows for the people taking part. The room opens in a new tab: you find the other participants there, the button to start the movie and the <strong>“Room chat”</strong>.</p>
<p><strong>Cancelling:</strong> if you created the event, open it and tap <strong>“Cancel event”</strong>.</p>
<p><strong>Notifications</strong> (the bell, and your devices if you turned them on there): you are told when someone invites you, when a guest replies to your event, when an event you joined is cancelled, if the organizer removes you, and <strong>15 minutes before the start</strong>, when the room opens. A public event is announced to every member.</p>
<p>Taking part gives no extra XP (the movie you watch counts as usual). Creating events moves the <strong>“Organizer”</strong> trophies forward.</p>
""".strip(),
    },
    "comment-gagner-de-l-xp": {
        "title": "How do I earn XP?",
        "body_html": """
<p><strong>XP</strong> (experience points) raises your <strong>level</strong>, up to level 50. Your XP bar and your level are on <strong>“My profile”</strong>.</p>
<p><strong>What earns XP:</strong></p>
<ul>
  <li><strong>+20 XP per hour</strong> of a movie or episode watched to the end: the end reached and at least three quarters of its length really watched. A 2-hour movie gives 40 XP, a 45-minute episode 15 XP.</li>
  <li><strong>+10 XP</strong> for your first visit to the portal, once a day.</li>
  <li><strong>+5 XP</strong> per new request, up to 25 XP a day.</li>
  <li><strong>+100 XP</strong> per poll open to everyone, only once: right away if everybody can see who answered what, at the end of the poll otherwise.</li>
  <li><strong>Trophies</strong>: each one gives its XP only once, when you unlock it. The amount shows in <strong>“See all trophies”</strong>, on <strong>“My profile”</strong>. There, a click on a trophy such as <strong>“Globe-Trotter”</strong> shows the languages counted so far, and how many are left.</li>
</ul>
<p><strong>What gives nothing:</strong> watching the same title again within 24 hours, a title left paused or fast-forwarded, a title played at the same time as another one on your account. A player that does not report where it is (some file players) gives no watch XP. Other actions (creating an event or a public list, writing in the chat…) give no XP, but they move some trophies forward.</p>
<p><strong>Bonus periods:</strong> the administrator can start a period during which the XP you earn is multiplied.</p>
""".strip(),
    },
    "les-paliers-et-grades": {
        "title": "Tiers and ranks",
        "body_html": """
<p>Each level gives you a <strong>rank</strong> and a <strong>title</strong>. The rank changes the style of your card: border color, glow, particles around the avatar. The title shows next to your username.</p>
<table>
  <thead>
    <tr><th>Levels</th><th>Rank</th><th>Title</th></tr>
  </thead>
  <tbody>
    <tr><td>1 → 2</td><td>Bronze</td><td>Spectator</td></tr>
    <tr><td>3 → 5</td><td>Bronze</td><td>Amateur</td></tr>
    <tr><td>6 → 10</td><td>Silver</td><td>Regular</td></tr>
    <tr><td>11</td><td>Gold</td><td>Regular</td></tr>
    <tr><td>12 → 19</td><td>Gold</td><td>Passionate</td></tr>
    <tr><td>20 → 29</td><td>Platinum</td><td>Expert</td></tr>
    <tr><td>30 → 39</td><td>Diamond</td><td>Master</td></tr>
    <tr><td>40 → 49</td><td>Master</td><td>Master</td></tr>
    <tr><td>50</td><td>Legendary</td><td>Legend</td></tr>
  </tbody>
</table>
<p>Each level takes more XP than the one before. Level 50, the <em>Legend</em>, takes 127,500 XP: more than a year, even for a very heavy viewer.</p>
<p>Your level follows your XP: it can go down if XP is taken from you, for instance when a trophy earned by mistake is removed.</p>
""".strip(),
    },
    "le-classement-mensuel": {
        "title": "The monthly leaderboard",
        "body_html": """
<p>The <strong>leaderboard</strong> compares the members' activity. On <strong>“My profile”</strong>, the <strong>“This month's ranking”</strong> block shows your place, and the <strong>“Ranking”</strong> card shows the current leaders. Tap the card's title to see the full leaderboard.</p>
<p><strong>Four periods:</strong> <em>Today</em>, <em>Week</em>, <em>Month</em> and <em>All time</em>. The week starts on Monday and the month on the 1st: with each new period, everyone starts again from zero.</p>
<p><strong>What counts:</strong> only the XP your activity earns during the period, that is movies and episodes watched, visits and requests. The XP of trophies and polls raises your level, not your place on the leaderboard.</p>
<ul>
  <li>Your <strong>place</strong> (#1, #2…) and your <strong>“Top x%”</strong> show where you stand among the members ranked this month.</li>
  <li>In that block, the gap (for example “+2 places”) compares your place with the one you had at the end of last month. In the card and the full leaderboard, the small arrow compares with the day before, last week or last month, depending on the period chosen.</li>
  <li>As long as you have earned nothing during the period, you do not appear.</li>
</ul>
<p><strong>Who is on it:</strong> members with a <em>public</em> profile. If you switch your profile to <em>Private</em> (<strong>Settings → Visibility</strong>), you disappear from the leaderboard, but you keep earning XP.</p>
<p>Ending a month in the top 10, the top 5, the top 3 or in first place unlocks the <strong>“Competitor”</strong> trophies.</p>
""".strip(),
    },
    "comment-fonctionnent-les-recommandations": {
        "title": "How do recommendations work?",
        "body_html": """
<p>The home page and <strong>“My profile”</strong> suggest titles picked for you. Each row has its own way:</p>
<ul>
  <li><strong>“Continue watching”</strong>: what you started on Emby without finishing it.</li>
  <li><strong>“Recommended for you”</strong>: movies and series in your first three favorite genres. With fewer than three, those you watch most at the moment complete them. Titles already in the library are not in it: this is where you find ideas for requests.</li>
  <li><strong>“Because you watched…”</strong>: titles close to the last movie, or the last series, you watched.</li>
  <li><strong>“Based on your preferences”</strong>: the most popular titles of your favorite genres.</li>
  <li><strong>“Unfinished series”</strong>: those you started, the one closest to its end first.</li>
</ul>
<p><strong>For better ideas:</strong> tick your genres in <strong>Settings → Preferences</strong>, under <strong>“My favorite genres”</strong>. The rest comes by itself, from what you watch on Emby. An empty row is not shown: with a new account, they appear as you watch.</p>
""".strip(),
    },
    "choisir-son-pseudo": {
        "title": "Choosing your username",
        "body_html": """
<p>The first time you sign in to the portal, MediaKeeper asks you to <strong>choose a username</strong>. Until then, other members see a temporary username drawn at random (“Blue-Fox-42”): it cannot be kept. A few rules to know:</p>
<ul>
  <li>The username must be <strong>unique</strong> on the platform (case does not count: “Lola” and “lola” are the same).</li>
  <li>Between 3 and 50 characters long (2 are enough in Chinese or Korean). For the minimum, only letters, digits and symbols count.</li>
  <li>Some names are <strong>reserved</strong> and refused, as are their look-alikes and usernames where they read as a word (<em>SuperAdmin</em>, <em>Joe Root</em>): <em>admin, administrator, administrateur, root</em>.</li>
  <li>If the username is already taken, MediaKeeper suggests <strong>up to 5</strong> free alternatives (with a number at the end).</li>
  <li>If an administrator resets your username, choose a new one: the old one is no longer accepted.</li>
</ul>
<p><strong>6-month lock</strong>: once you have chosen or changed your username, you cannot change it again for <strong>180 days</strong>. This is on purpose, to prevent impersonation and to assure other users that one name means one stable person.</p>
<p>Administrators can lift the lock if you have a real reason to change (typo, incident).</p>
""".strip(),
    },
    "ajouter-un-avatar-perso": {
        "title": "Add a custom avatar",
        "body_html": """
<p>At first, your avatar is the one from Emby. To use a picture of your choice, open <strong>Settings → Identity</strong> and tap <strong>“Choose an image”</strong>.</p>
<ul>
  <li><strong>Accepted formats</strong>: JPG, PNG, WebP or GIF, <strong>5 MB</strong> at most.</li>
  <li>Prefer a <strong>square</strong> picture, at least 256 pixels wide.</li>
  <li>It is saved <strong>as soon as you choose it</strong>, without going through “Save”.</li>
</ul>
<p>Your picture replaces the Emby one everywhere on the portal. To go back to the Emby one, tap <strong>“Remove”</strong>.</p>
""".strip(),
    },
    "visibilite-du-profil": {
        "title": "Profile visibility",
        "body_html": """
<p>In <strong>Settings → Visibility</strong>, you choose who can open your profile:</p>
<ul>
  <li><strong>“Public”</strong>: you are on the leaderboard, and the other members can open your page. They see your level, your XP, your rank, your trophies, your genres and your bio there. You can be invited to a private movie night.</li>
  <li><strong>“Private”</strong>: you disappear from the leaderboard, and your page shows <em>“This profile is private”</em>. You can no longer be invited to a private movie night. You still earn XP and trophies.</li>
</ul>
<p>The change takes effect as soon as you tap <strong>“Save”</strong>, and you can go back whenever you like. To see your page as the others do, tap <strong>“View my public profile”</strong>, at the top of the Settings.</p>
<p>If the administrator set your visibility, the choice is greyed out. Your <strong>lists</strong> have a setting of their own, list by list.</p>
<p>Your <strong>“Year in review”</strong> tells your year, from your avatar menu. You alone can see it, even with a public profile. A member who often ends one place away from you on the monthly leaderboard may only discover you in theirs, under <strong>“Your greatest rival”</strong>, with what your public profile and the leaderboard already show. With a private profile, you never appear there.</p>
""".strip(),
    },
    "parametrer-son-compte": {
        "title": "Setting up your account",
        "body_html": """
<p>Open the menu of your avatar, at the top right, then <strong>“Settings”</strong>. They are sorted by tab:</p>
<ul>
  <li><strong>“Identity”</strong>: your picture, your username and your bio.</li>
  <li><strong>“Appearance”</strong>: the title shown on your card and the animated effect around your avatar, earned with trophies.</li>
  <li><strong>“Preferences”</strong>: the language, your favorite genres, and the option to hide adult content.</li>
  <li><strong>“Notifications”</strong>: what notifies you, when, and on which devices.</li>
  <li><strong>“Visibility”</strong>: public or private profile.</li>
  <li><strong>“Account”</strong>: your Emby username and the date your access ends, if there is one.</li>
  <li><strong>“Privacy”</strong>, if the administrator turned it on: export your data or delete your account.</li>
</ul>
<p><strong>Saving:</strong> tap <strong>“Save”</strong>, at the bottom of the page, after your changes. Two things are saved by themselves: your picture and your notifications.</p>
<p><strong>Password:</strong> it is the one of Emby, and is changed in Emby. Changing it does not sign out the devices where the portal is already open: to sign them out, ask the administrator.</p>
""".strip(),
    },
    "comment-faire-une-demande": {
        "title": "How do I make a request?",
        "body_html": """
<p>MediaKeeper lets you request a movie or a series that is not in the library yet. Everything happens from the home page or the search:</p>
<ol>
  <li>On the <strong>home page</strong>, a featured title can be requested directly with the <strong>“Request”</strong> button.</li>
  <li>Otherwise, type its name in <strong>“Search”</strong>, at the top (the magnifier on a phone), then pick a suggestion or browse the results.</li>
  <li>Open the title's page and tap <strong>“Request”</strong>. With a mouse, the button also shows on the poster, in the results.</li>
  <li>In the <strong>“Make a request”</strong> window, confirm. For a series, first tick the seasons you want.</li>
</ol>
<p>The title switches to <em>“Requested”</em>. Once the request is approved and the title added, the notification bell tells you it is available.</p>
""".strip(),
    },
    "les-differents-tags": {
        "title": "Where is your request?",
        "body_html": """
<p>The poster of a requested title has a label, everywhere on the portal and in <strong>“My requests”</strong>, on <strong>“My profile”</strong>. It tells where the request is:</p>
<ul>
  <li><strong>“Requested”</strong>: the administrator has not dealt with it yet.</li>
  <li><strong>“Approved”</strong>: it is accepted, the title is not in the library yet.</li>
  <li><strong>“Available”</strong>: the title is here, you can play it. For a series, <strong>“Partially available”</strong> means that some episodes are still missing.</li>
  <li><strong>“Rejected”</strong>: it was not accepted. You can ask for the title again later; that counts as a new request.</li>
</ul>
<p><strong>The bell tells you</strong> when your request is accepted, when the title lands, and if it is rejected, with the reason when the administrator wrote one.</p>
<p>If somebody else already asked for a title, its label is already there: no need to ask a second time.</p>
""".strip(),
    },
    "les-quotas-de-demandes": {
        "title": "Request quotas",
        "body_html": """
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
<p>The administrator can also give you <strong>unlimited</strong> requests, or choose an <strong>automatic</strong> quota: it rises little by little while you are active (viewing, visits, requests, lists, issues reported) and only drops after a long absence.</p>
""".strip(),
    },
    "creer-et-partager-une-liste": {
        "title": "Create and share a list",
        "body_html": """
<p>A <strong>list</strong> keeps titles at hand: what you want to watch, your favorite movies, an idea for a marathon. They are in <strong>“Lists”</strong>, the icon in the top bar; on a phone, in the menu of your avatar.</p>
<ol>
  <li>Tap <strong>“New list”</strong> and give it a name.</li>
  <li>Choose who sees it: <strong>“Private”</strong> (only you), <strong>“Public (read-only)”</strong> (everyone sees it, only you change it) or <strong>“Collaborative”</strong> (everyone sees it and can add titles to it).</li>
  <li>Add titles with the <strong>bookmark</strong>: it is on the page of each title and, with a mouse, on the posters.</li>
</ol>
<ul>
  <li>The <strong>“Public”</strong> tab shows those of the other members. <strong>“Copy list”</strong> gives you a version of your own.</li>
  <li>In a <strong>“Collaborative”</strong> list, members can remove their own titles, and you can remove any. Open it to see its contributors: you can take one off, who will add nothing more.</li>
  <li>In the list of somebody else, your username shows among the contributors, unless your profile is <strong>“Private”</strong>. To leave it, open it and tap <strong>“Leave the list”</strong>: your titles go with you.</li>
  <li>When a title of one of your lists lands in the library, the bell tells you.</li>
  <li>It also tells you when another member adds a title to one of your lists, only once if they add several.</li>
  <li>Sharing public lists moves the <strong>“Curator”</strong> trophy forward.</li>
</ul>
""".strip(),
    },
    "suivre-une-serie-et-attendre-un-film": {
        "title": "Follow a series, wait for a movie",
        "body_html": """
<p>The portal can watch out for you for the new episodes of a series and the release of a movie.</p>
<p><strong>A series:</strong> open its page and tap <strong>“Follow”</strong>. When new episodes land in the library, you get <strong>a single notification</strong> that says how many, even if a whole season comes at once. Allow about an hour after they land.</p>
<p><strong>A movie not out yet:</strong> open its page and tap <strong>“Tell me when it's out”</strong>. You are told on the day it comes out, then when the movie lands in the library. The reminder then goes away by itself.</p>
<ul>
  <li>Your series are in <strong>“Lists”</strong>, under the <strong>“Followed”</strong> tab. Your movies are in the calendar, under <strong>“My reminders”</strong>.</li>
  <li>To stop, tap the cross beside the title or, on its page, the <strong>“Following”</strong> or <strong>“Reminder on”</strong> button.</li>
  <li>Following a title is not asking for it: if it is not in the library, remember <strong>“Request”</strong>.</li>
  <li>Nothing comes? Check <strong>Settings → Notifications</strong>, under <strong>“Library”</strong>.</li>
</ul>
""".strip(),
    },
}
