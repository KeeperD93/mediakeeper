# Changelog

<!--
[Unreleased] section: accumulate small changes here over time.
When ready to ship, rename `[Unreleased]` to `[x.y.z] - YYYY-MM-DD`
and update APP_VERSION in backend/api/changelog.py and the version in
frontend/package.json (a test checks that they match).
This section intentionally has no date so it is not shown to users.
-->

## [Unreleased]

### Changed
- Sidebar — a new version shows as an animated card, until its notes are opened.

## [1.0.0-rc.11] - 2026-12-28

### Action
- Before updating — make a full backup: the database changes a lot.
- Users — run "Sync Emby IDs" once more, then settle "Emby links to check" if it opens.
- Portal — an administrator enters with their MediaKeeper password.
- Sign-in — everyone signs in once more after this update.
- Sign-in — `JWT_EXPIRE_MINUTES` now only sets the unticked box: put 60 back if you had raised it.
- Portal — country to pick in its settings, unless its language is French (France by default).
- Trophies and XP — to launch once, with the portal in maintenance: Configuration › Debug › Maintenance › Full recalculation.
- Privacy — your text says nothing of the polls: add the members' answers to it.

### Added
- News — pin a news item, flagged in the list.
- News — give a news item an image by pasting its address, with a preview.
- News — polls: answers to choose or to write, anonymous or not, audience, duration, results, history.
- Scheduler — "XP of the polls" task: pays at the end the XP of the polls that hide the names.
- Statistics — the history of a title recreated after a rename is relinked, on its own or on demand.
- Debug tools — full recalculation of trophies and XP: preview, backup, undo for 30 days.
- Statistics — after importing a history, the full recalculation gives the trophies it proves.
- Debug tools — trophy catalogue: how to earn each, who has it, a member's progress.
- XP events — a bonus can be limited to the titles of chosen libraries, even renamed since.
- Maintenance — pause days: declare an outage, which no longer breaks the streaks.
- Pushed notifications — new tab: instance switch, contact address, state of the chain.
- Statistics — Tools: repair the genres of the episodes already recorded.
- Portal settings — switch, on by default: hide titles with no genre at all.
- Country of the installation — picked in the setup wizard, which guesses yours, or in the portal settings.
- Portal — missing TMDB key or country to choose: shown in the bell and on its home.
- Security — a notice warns when the instance answers without encryption.
- Security — "Purge" button: clear the sign-in attempts older than 90 days.
- Scheduler — "Portal announcements" task: a news item out, a new version, an access ending soon.
- Scheduler — "Daily notification summary" task, sent at the hour each member picked.
- Scheduler — "Check Emby accounts" task: signs a member blocked or removed on Emby out of the portal.
- Scheduler — "Progression notifications", "Library arrival notifications" and "Movie night reminders" tasks.
- Maintenance — turning it on tells the members; editing its text tells nobody.
- Moderation — handling a member's report (feedback, chat message, adult title) tells them.
- Portal bell — administrators are told: a request to settle; a duplicate or a Health problem a scan found, an expired account.
- Issues — a member's reply on their issue lets the administrators know, bell and phone.
- Phone — the team is told: a request to settle, a new issue, a reported chat message, the Health page.
- Adult content — new tab: confirm or reject the reported titles, announced in the bell.
- Test instance — declared as such (`MK_INSTANCE_ROLE`), it no longer acts on its own on Emby or members, and keeps its own sign-in.
- Users — "Link to an Emby account" from a member's panel, even taken back from another, noted in the audit trail.
- Portal — title page: see who watched it, how far and how often (administrators).
- Sign-in — "Remember me", ticked by default: 90 days after the last visit; unticked, 1 hour.

### Changed
- Branding — new logo and banner, app icons redone.
- Branding — the "MediaKeeper" wordmark takes the banner's two colours.
- Dashboard — leaderboard widget matches the Leaderboard page.
- Statistics — day streak from 5 min watched; music, audiobooks and live TV left out.
- Live TV — does not count toward watch time, XP or day streaks.
- Watch XP — 20 XP per hour of a title watched to the end, instead of 10 a movie and 3 an episode.
- XP of the day — 10 XP instead of 2, at the first visit to the portal ("First visit of the day" in the XP history).
- Help — XP, leaderboard and quota articles, if nobody edited them: "visit" replaces "sign-in".
- Issues — the word "ticket" gives way to "issue", dashboard included.
- Automatic request quota — counts the days visited, even without signing in again.
- Portal — secret trophies: name and icon shown, description and progress hidden until unlocked.
- Scheduler — "Watchlist scan": without it, or without a TMDB key, the trophies for whole seasons and series can no longer be earned.
- Portal — trophies: rules and texts reviewed, each is earned when its text says so; only the full recalculation takes some back.
- Portal — trophies: without any series, or without TMDB, 100 % no longer asks for those that need them.
- Debug tools — taking back or resetting a season or series trophy also forgets the series already finished.
- Debug tools — three tabs; giving or taking a trophy or XP says its effect before you confirm.
- Portal — "Today's digest" redesigned: news first, compact view, expiry notice, "For you".
- Portal settings — adult content, when allowed: requestable only by members who do not hide it.
- Sign-out — the server closes the session of this device; the others stay signed in.
- Security — a blocked name or address also loses the pages already open, within about a minute.
- Security — a name blocked on the portal shuts it to an administrator too, who keeps the dashboard.
- Users — an end of access applies on time, without waiting for the scheduled task.
- Maintenance — members move to the waiting page within about a minute, then come back to the portal by themselves.
- Duplicates — the search takes far less memory on a large library.
- Network — the image cache keeps 2 GB at most, until it is emptied.
- Changelog — new layout: what to do first, topics, search, one version at a time.

### Fixed
- Statistics — importing a history only adds the days MediaKeeper did not record.
- Statistics — the import also takes backups in the .jsonl format.
- Statistics — import: plays filed at the time they began, music no longer taken for a film.
- Statistics — the import no longer makes up a library ("Films", "Séries", "Musique").
- Statistics — imported films have their genres, taken from the server or from TMDB.
- Statistics — a genre named in two languages no longer counts as two.
- Statistics — the language noted is the one heard, and the subtitles those on screen.
- Statistics — an overlong device, title or genre name is shortened.
- Backups — the guide restores an older backup on an installation already updated.
- Backups — "By count" keeps N complete ones with the database and N without; the last with it always stays.
- Discord — announcements follow the default language of the instance until one is picked.
- Setup wizard — the language picked is also the one of the portal and of the announcements.
- Language — a browser neither in French nor in English opens MediaKeeper in English.
- Discord — an announcement in English says "Season 3", no longer "Saison 3".
- Media Manager — moving, extracting or merging never overwrites a file unasked.
- Media Manager — an interrupted replacement or move no longer loses a file.
- Media Manager — an item being moved can no longer be renamed, replaced or deleted.
- Media Manager — deleting, moving or renaming a shortcut no longer touches the original.
- Media Manager — a whole tab or the folder of the backups can no longer be deleted, moved or renamed.
- Media Manager — deleting, moving, extracting or renaming only touches what was chosen, even if the list changes.
- Media Manager — while names are proposed, Delete deletes no file and Backspace keeps the folder.
- Media Manager — names proposed for files go away with their folder, and those shown are those sent.
- Media manager — "Generate names" follows the number of each file; a guessed name bears a "?".
- Media Manager — "Organize folders" refuses two identical names; merging two folders asks for your consent.
- Media Manager — a full or unreadable folder is no longer called empty.
- Media Manager — a tab can be named in any alphabet.
- Media Manager — titles and season folders in the language of the interface, until one is chosen.
- Administration in English — sizes, free space, play counts and "7j" are no longer left in French.
- Media Manager — the deletion question names what goes away and counts the files of the folders.
- Media Manager — undoing a move or a rename no longer touches a file that took its place since.
- Media Manager — a failed move, rename or deletion now says why.
- Media manager — "Information" recognises Dolby Vision.
- Appearance — saving it no longer clears your portal choices (digest already seen) or your language.
- Appearance — the description no longer speaks of an accent color.
- Scheduler — a task cut short by a stop no longer stays "running": it can be launched again.
- Duplicates — the rules list the files before deleting and first check the version kept.
- Duplicates — different episodes, parts or lengths are pointed out, the rules leave them alone.
- Duplicates — the last version of a title always stays; a refusal says why, and what to set.
- Subtitles — removing several tracks only takes the chosen ones; the backup copy is named.
- Subtitles — a question warns when a removal shortens the language of a track you keep, such as "French (France)".
- Duplicates and track removal — a file being moved or renamed is no longer touched.
- Subtitles — replacing or deleting a subtitle file asks first.
- Subtitles — a film no longer lists the subtitle files of another title.
- Subtitles — a download out of step shows its warning and correction again.
- Subtitles — automatic download: a Dutch, Czech, Romanian or Greek subtitle already there is no longer fetched.
- Subtitles — downloaded even when Emby sees the folders at another path, beside the right file only.
- Subtitles — a track is no longer removed from another version of the film kept under the same name.
- Subtitles — automatic download: everything that arrives is looked at for a week, the latest first.
- Subtitles — no download lost when the folder cannot be written in; each failure says why.
- Subtitles — the history filters by every language it holds.
- Subtitles — the library no longer takes subtitles made of pictures for text, as the search does.
- Subtitles — filtered library and track search: the number of results and pages is the true one.
- Subtitles — the library also shows on a very large screen, a 4K one for example.
- Subtitles — an episode kept in two files counts once on the card of its series.
- Health — a scan cut halfway says so, and no longer forgets the problems of the titles it did not read.
- Health — the results of an older version all open, and the list goes to its end.
- Health — the scan you start is followed to its end, and its failure is told.
- Scheduler — a failed task retries after a few minutes, even when the database was away; its row says so.
- Alerts — a lasting outage sends only one per task, and no longer hides another.
- Scheduler — the progress bar of a long task is displayed, from "Run now" on.
- Scheduler — nothing sticks out on a small phone any more.
- Scheduler — a task can no longer stop halfway without saying so.
- Scheduler — Emby index scan: beyond 10,000 movies or series, all of them are read.
- XP bonus — only the actions that pay are offered.
- XP bonus, Featured, Configuration — a failed save is announced, the screen goes back as it was.
- News and XP bonuses — the windows work entirely from the keyboard, and scroll on a phone.
- Player sheet — the XP history can no longer show a negative total.
- Watchlist — a scan run during an Emby or a TMDB outage no longer empties the list.
- Watchlist — the release calendar no longer loses series in silence when Emby is not answering.
- Watchlist — release dates are no longer shown a day early in America.
- Watchlist — searching for a title answers in your language.
- Dashboard — the activity feed names the titles, whatever the language of Emby.
- Searches, exclusions and sorting — a capital with an accent, in Greek or Cyrillic no longer gets in the way.
- Users — filtering by a tag with an accent finds its members.
- Users, news and XP events — the "Administrator" role, the chosen tab and the tags can be read again.
- Watchlist — an episode Emby announces without its file no longer counts as present.
- Watchlist — a series Emby does not link to TMDB is followed too, if its title is recognised.
- Portal — a title with accents that comes from a Mac is recognised, and no longer missing from the catalog.
- Watchlist — the page shows the latest automatic scan, and keeps it when a file is replaced.
- Watchlist — an episode announced without a date is upcoming, no longer missing.
- Watchlist — a long scan no longer ends in an error: the page follows it, then updates itself.
- Watchlist — the page no longer says "No scan available" while it opens.
- Sidebar — the badges no longer keep a stale number when the server does not answer.
- News — each row type translated in the list.
- Help — an edited starter article is no longer made again; a double nobody edited goes to the trash.
- Help — a starter article nobody edited is brought up to date at each version, even once opened in the editor.
- Help — a starter article deleted for good no longer comes back at the next start.
- Help — deleting an article is confirmed in the application, no longer in a browser window.
- Portal — opens right away for an admin, without the third-of-a-second pause.
- News — a refused save says why, and the window stays open to fix it.
- News — a failed deletion says so instead of announcing success.
- XP bar — same percentage in today's digest and the profile.
- Notifications — header names the page, bar lasts as long as the message, full message on small phones.
- Labels — colons placed right in English and French.
- Carousels, scrolling and counters — instant with "Reduce motion".
- Scheduler and alerts — errors summed up by their type, details stay in the logs.
- Logs — a file is also put away at 50 MB, under its true dates, and the next one does fill up.
- Logs — the detail of an error goes through the same masking of keys and passwords as its message.
- Settings — a space or a line break pasted with an API key is taken off.
- Statistics — Tools: removing an exclusion removes the one shown.
- Statistics — a failed load is reported, the playback cards offer to try again.
- Dashboard — a figure that fails to load is a dash, no longer a 0 or a grey card.
- Debug tools — "Run recheck" also counts trophies granted before an error.
- Numbers — written in the app's language, no longer the browser's.
- Levels — level 1 everywhere from 0 XP, the bar moves right away.
- Reconnection — "Reconnecting to server…" no longer shows by mistake when many pages are open.
- Time zone — XP of the day, monthly quota and Top 20 follow it too.
- Security — the limit on requests per visitor applies to the whole server.
- Security — chat: the limit of 30 messages a minute is counted per member, all rooms together.
- Sign-in — the browser fills in the saved username and password.
- Sign-in — animations stop with "Reduce motion".
- Sign-in — a double press no longer opens two sessions, Enter retries after a refusal.
- Sign-in — signing in while Emby is slow no longer keeps members already signed in waiting.
- Slow Emby or TMDB — opening a page that asks them no longer holds up the others.
- TMDB, Discord and notifications — when one address of the service does not answer, the next one is tried.
- Statistics — watch time: playback cut off early in a title no longer counted to the end.
- Statistics — day streak: a device switched off at the start of an unwatched title no longer counts.
- Statistics — libraries: size and number of titles kept when Emby does not answer.
- Statistics — a renamed library keeps its plays, even those of titles gone since.
- Statistics — a library named in Japanese, Russian or Greek keeps its own plays.
- Notification bell — reported chat messages translated, tag included.
- Bell — deleting a reported message from the portal chat settles its report too.
- Bell — screen readers say its name and how many notifications are waiting.
- Users — "Send a notification": the whole message in the bell, its title on the member's devices.
- About — the full stop follows each link directly.
- Portal — age rating, "where to watch" and platforms of the country picked, no longer those of France or another.
- Portal and Discord — titles translated by the actual language of each Emby library.
- Setup wizard — TMDB: without this key the portal stays empty, and it says so.
- Report form — description counter shows its real limit (1,500), sending stops before any cut.
- Users — XP history: in date order, removals shown as "-20 XP", the XP actually taken, no line when XP stays the same.
- Bonus events — XP rounded to the nearest, halves up.
- Debug tools — "Reset for everyone" takes back only the XP the trophy gave.
- Debug tools — a trophy earned again after being taken back is properly recorded.
- Debug tools — a secret trophy can be found by its name; menus fixed on phones.
- Debug tools — trophies counted in UTC: failed backup and uncertain result reported, trophy earned again announced.
- Portal — secret trophies: earned whatever the language of the Emby metadata (needs a TMDB key).
- Portal — "Requested by" shows the display name, no longer the sign-in name ("you" for your own requests).
- Portal — Events: the display name replaces the sign-in name (guests, host, notifications).
- Portal — Events: replying to an invitation from a deleted host no longer fails.
- Portal — trailers, pictures and downloads read slowly no longer block the app.
- Users — renaming a member to a display name already in use is refused.
- Users — an administrator turned member no longer shows their sign-in name.
- Users — resetting a display name no longer erases text being typed in the panel.
- "Copy" buttons — they work over http too, or say that the copy failed.
- Users — an access extended as it closes stays open.
- Users — an ended access closes even when Emby does not give the list of devices.
- Users — "Emby disabled" follows what is changed in Emby, where an ended access always closes.
- Users — audit trail: the expiry of an account is no longer repeated at each check.
- Administrators — display name kept everywhere, followed by an "Administrator" icon; if never confirmed, the portal asks for it.
- Administrators — a display name reset before this update has to be picked again.
- Administrators — a name with an accented capital, such as "Élodie", is accepted.
- Administrators — the first entry on the portal no longer shows an error.
- Statistics — episodes now carry their series' genre (genres, trophies, recommendations).
- Users — import or play: a name already taken is skipped, no more duplicate account.
- Users — import: an Emby account still linked to a local account is offered again.
- Users — creating an administrator also points out an Emby user with the same accented name.
- Users — import: much faster, and nobody waits to sign in meanwhile.
- Users — a member created by hand becomes an Emby account when they sign in: XP and trophies count.
- Users — "Sync Emby IDs" corrects the pictures, shows the links to change or shared and waits for your go-ahead.
- Users — windows on a phone: larger close button, a tapped row no longer stays lit.
- Privacy — an account erased on request is no longer re-created.
- Stacked windows — Escape only closes the top one, confirmations included.
- Confirmations — Tab stays inside, then the keyboard returns to its place.
- Expired session — something that was not sent is no longer announced as done.
- Sign-out — the page reloads: its bell and counters are those of the next account.
- Server restart — the open pages reload, and nobody is signed out.
- Portal — opens even when the time of the visit cannot be saved.
- Sign-in — when it worked right after an update, it no longer says "Couldn't sign in".
- Updates — from the next one on, the new version shows on the first page load.
- Updates — a long update of the database no longer makes Docker call the container unhealthy.
- Container — if a program stops on an error, the database is closed cleanly.
- Password — a refused change says which rule is not met.
- Browser's Back — an account's page no longer returns once it is signed out.
- Sign-out — announced only once the server has confirmed it, otherwise a message says to try again.
- Sign-in — also works when the browser's storage is full.
- Sign-in — a refusal says that the account may be disabled, and whom to contact.
- Sign-in — an account opens with the Emby account linked to it.
- Sign-in — a name with an accented capital can also be typed in small letters.
- Sign-in — two accounts whose names differ only by a capital can sign in again.
- Session — a server busy for a moment no longer makes you sign in again.
- Blocked title — leaves trending and popular at once, without the series carrying the same number.
- Window after an update — everything there is to do is shown, no longer the first five points only.
- Windows and menus — the background is blurred again: the page behind no longer shows through.
- Scheduler — the explanation of a switched-off task shows in front of the other rows, easy to read.
- Scheduler — the page updates by itself when a task starts or tries again.
- About — license of FFmpeg corrected (GPLv2+).

## [1.0.0-rc.10] - 2026-11-11

### Action
- Time zone — choose it in Settings → General, or hours stay off.
- Reverse proxy — proxy setting to redo, see the deployment guide.
- Privacy mode — review your privacy policy (what is kept after a deletion).

### Added
- Settings — time zone of the instance, pre-filled from the browser.
- Setup wizard — language and time zone chosen first.
- Debug tools — take back trophies counted in UTC.

### Changed
- Portal leaderboard — activity only: trophies and admin-granted XP left out.
- Dashboard — Leaderboard widget: level and trophies of the month.
- Statistics — days, hours and records counted in the time zone of the instance.
- Statistics — Streak: no longer back to 0 in the morning.
- Users — every Emby account earns XP and trophies until deactivated ("without logging in" box removed).
- Users — "Never activated" or "Deactivated" status instead of "Inactive".
- Users — "Create an administrator" replaces "Create user" (temporary password).

### Fixed
- Statistics — accurate watch time: cut-off playback not counted, no more undercounting.
- Statistics — Peak: "—" instead of a lone "h" when nothing was played.
- Statistics — sessions polled only while the page is on screen.
- Statistics — history import: another import and the purge locked during the upload.
- Scheduler — a change that fails now says why.
- Scheduler — an interval changed elsewhere shows up when back on the tab.
- GDPR — erased account never recreated, its Emby plays no longer recorded.
- GDPR — erased account: photo deleted, name removed from reports, blacklist and admin log.
- Debug tools — player list translated, a failed load is reported.
- Debug tools — "Run recheck": local accounts skipped, no stop on an error.
- Settings — language menu named for screen readers.
- Notifications — Do Not Disturb follows the chosen time zone.
- Security — IP behind a proxy: visitor-supplied address ignored.
- Security — manual username block: applied whatever the letter case.
- Security — lists always up to date (Refresh button) and errors shown.
- Security — manual block: address checked, confirmation before "Block IP".
- Security — a manual block is no longer overwritten by an automatic one.
- Security — "Unblock" now really frees the person, linked address included.
- Security — cancelled failures: "No effect" label, explained by a tooltip.
- Sign-in — three real tries per name, reset after a successful sign-in.
- Sign-in — clear messages: wait shown, media server unreachable, inactive account.
- Sign-in — double press or held Enter: only one try counted.
- Security — admin account blocked 10 min after 3 wrong passwords.
- Security — sign-in: nothing about an account shown before its password is checked.
- Sign-in — no more server error when recording the sign-in fails.
- Sign-in — no more server error when an account's expiry fails.
- Security — sign-in: a tampered request no longer fills the log.
- Logs (admin) — a line with an invalid character is no longer lost.
- Security — the browser keeps the new password after a change.
- Security — on phones: block window at the bottom, touch-sized fields.
- Security — full password rules shown (12 different characters).
- Security — encryption key readable again after a PUID change.
- Security — startup: links planted in place of /data folders ignored.
- Startup — clear message if /data refuses ownership changes.
- Posters — image cache usable after a PUID change.
- Users — "Never logged in" no longer lists members who have visited.
- Scheduler — tasks and cache up to date when returning to the tab.
- Scheduler — "Default" button: duration translated in its tooltip.
- Users — "Sync Emby IDs" no longer links a local account.
- Security — temporary password: portal and chat stay closed until it is changed.
- Dashboard — portal leaderboard without private profiles.
- Users — Audit tab: debug actions shown in plain words.
- Backups — restore really saved, settings put back as they were in the backup.
- Backups — restore refused when its secrets are unreadable, skipped secrets reported.

## [1.0.0-rc.9] - 2026-10-23

### Added
- Updates — new version flagged in the sidebar (can be turned off).
- Requests — an approved request can be rejected too, with a reason.
- Requests — confirmation before marking a title missing from Emby as available.
- Requests — availability can be undone (back to Approved, no new notification).
- Requests — switch to hide available requests under All statuses (remembered).

### Changed
- Requests — available requests archived instead of deleted, manual ones included (totals kept).
- Requests — compact phone layout with drop-down filters.
- Blacklist — unblocking keeps rejections in the totals.
- Backups — database included by default in a manual backup.
- Statistics — watch time measured continuously, pauses and idle players excluded (history recalculated).
- Statistics — music no longer counts toward users' watch time.
- Statistics — library repair opens as a bottom panel on phones.
- About — larger title on tablets and computers, easier-to-read links.

### Fixed
- Requests — automatically marked Available, even without Discord notifications.
- Requests — missing posters restored without skewing the weekly counters.
- Requests — Available card: all-time total fixed.
- Requests — safer queue: action in progress shown, double clicks ignored, failures reported.
- Requests — resending an unchanged status no longer notifies the requester.
- Requests — filters and sort named for screen readers; "Mark available" button.
- Requests — no more zoom when opening the menus on phones.
- Requests — title copying: shown to keyboard users, hidden when the browser forbids it.
- Requests — queue keeps the portal colours after login (glowing active pills).
- Featured — images kept when the image cache is on.
- Backups — restore: ticked parts restored, from a file too, then listed.
- Backups — incomplete backup flagged, without purging complete backups.
- Backups — interrupted backup: no truncated archive, temporary files removed after 24 h.
- Backups — the app stays responsive during a backup or a restore.
- Backups — an accented label no longer makes a backup unreachable.
- Backups — failures explained, out-of-range retention refused, no more generic "Network error".
- Backups — reliable screen and list (reload after a failure, backup gone meanwhile).
- Backups — retention setting touch-sized and named for screen readers.
- Statistics — most watched ranked by watch time, popular by number of viewers.
- Statistics — "Top watchers" follows the selected period.
- Statistics — Tools: clear errors, "Try again" for exclusions, buttons at the bottom of cards.
- Statistics — Tools and repair more accessible (keyboard, screen readers, phones, reduced motion).
- Statistics — library removal: a failure is now reported.
- Statistics — sort arrows in white, period buttons translated (7d instead of 7j).
- Feedback — your reports from the portal go straight out, without review.
- Feedback — the affected page follows the current page ("Current page" button).
- Feedback — more accessible window, failures explained, no more zoom on phones.
- Feedback moderation — clear errors, and a "Try again" button when the list fails.
- Chat — forced logout, session end or removed access: no more messages received (30 s max).
- Chat — a frozen device no longer holds up others' messages or the server.
- Users — forced logout and new password now also end admin access (refused on your own account).
- Password — changing it also signs out the portal on your other devices.
- Security — abnormally long sign-in cookies rejected without being parsed.
- Security — chat: 10 simultaneous connections max per account, oversized sends refused.
- Security — sessions reliably revoked on password change and access expiry.
- Errors — readable, translated messages (refused input, startup, server error, too many requests).
- Confirmations — queued, no accidental acceptance (double click, Enter key).
- Dialogs — Shift+Tab stays inside the open dialog.
- Notifications — menus: arrow clear of the text, no more zoom on phones.
- Sidebar — hover effects fixed on touch screens (reduced motion respected).

## [1.0.0-rc.8] - 2026-10-11

### Changed
- Feedback moderation — opened from the report dialog.
- Stats — library repair opens a detailed report (resolved, unresolved, errors).

### Fixed
- Backups — retention limit now also applies right after a manual backup.
- Stats — library names now resolved correctly; video intros excluded from tracking.
- Dependencies — updated to patch third-party security advisories.
- Interface — native controls (dropdowns, date pickers, scrollbars) now use the dark theme.
- Dialogs and menus — background matches the theme (bell, account, stats, media manager…).
- About — technology list corrected.

## [1.0.0-rc.7] - 2026-07-07

### Added
- Bug reporting — send bugs/suggestions to a Discord channel (admin settings).
- Feedback moderation — a queue to edit, validate or reject reports, with a pending bell and badge.
- Scheduler — automatic purge of rejected feedback reports (configurable delay).

## [1.0.0-rc.6] - 2026-06-30

### Added
- Media Manager — reorder tabs by drag and drop.

### Changed
- Users (admin) — random pseudo shown for accounts without a chosen pseudo; admin account labelled "Administrator".

### Fixed
- Media Manager — always opens on the leftmost tab.

## [1.0.0-rc.5] - 2026-06-30

### Added
- Scheduler — Emby index scan (recently-added + full), interval configurable.
- Portal — configurable default portal language (admin settings).
- Portal — setting to authorise adult-content requests (off by default).
- Requests — paged navigation with a per-page count selector (10/25/50/100).
- Issues (admin) — ticket queue now paginated (10/25/50/100).
- Portal users (admin) — paginated list (10/25/50/100).
- News (admin) — "Load more" button beyond the 20 most recent.
- Portal users (admin) — user audit log: "Load more" beyond 100 entries.
- Portal users (admin) — user drawer: "Load more" on activity, trophies (XP) and security.
- Portal users (admin) — per-member request quota, manual or automatic.
- Portal users (admin) — automatic quota retuned nightly from activity (instance settings).
- Portal users (admin) — bulk-edit permissions and quotas.
- GDPR (admin) — pending deletions: "Load more" button beyond the first 50.
- Lists (admin) — moderation: soft-deleted lists visible/restorable + "Load more".
- Portal — configurable donation link for your users (admin settings).
- Dashboard — MediaKeeper support heart in the top bar (Ko-fi, star).
- Statistics — activity history: watch-progress column (position/total) + per-session duration.
- Statistics — activity: filter which users' activity is shown (temporary).
- Statistics — activity: resizable table columns, widths remembered per user.
- Portal users (admin) — linked Emby account email auto-filled on the member profile.
- Chat — configurable message retention window (admin settings).

### Changed
- Interface (admin) — ~10% more compact on desktop displays.
- Requests & lists (admin) — relative times show months and years for old entries.
- Dashboard — 30 upcoming releases shown (was 20), titles in your language.
- Dashboard — upcoming releases: same-day episodes grouped, labels clarified.
- Onboarding — Folders step now notes it's optional (configurable later).
- Watchlist — Timeline tab: months bar widened and more readable.
- Statistics — activity: consecutive sessions of the same content grouped (expandable, segmented bar).
- Forms — fields with sharper corners, distinct from rounded filters.
- Configuration (admin) — screen reorganised into sections, global save bar.
- Settings (admin) — Security tab cleaned up (no purple), password change moved into it.
- Maintenance mode — message on the login page; non-admin members refused (admins still allowed).

### Fixed
- Logs (admin) — Debug mode now actually applies the DEBUG level to the log file.
- Recommendations — genre filter widened (OR) to fill the page past 2-3 favorite genres.
- Media manager — renaming a root folder can no longer move it outside the configured paths.
- Dashboard — History tabs (Notifications, Duplicates): "Load more" button.
- Dashboard — activity feed: plugin updates now shown in your language.
- Dashboard — activity feed: film/series card localized (seasons, episodes, runtime).
- Dashboard — alerts now flag account and plugin admin events.
- Dashboard — avatar and rank ring correct right after login (no refresh needed).
- Requests (admin) — "On behalf of" now defaults to your account.
- Statistics — libraries: real Emby name instead of a sub-folder (auto-repair).
- Issues (admin) — status filter fixed (no longer crashes or is ignored).
- Backup settings — clear notice when the directory is locked by configuration.
- Backups — keep-N-most-recent retention now also applied to scheduled auto-backups.
- GDPR — re-enabling account deletion grants pending requests a fresh grace period.
- Notifications — saving a Discord webhook no longer fails.
- Notifications — Discord test message follows the configured default language.
- Stats — Users and merge: profile photo (custom or Emby) now shown.
- Stats — active-users hover: names shown instead of raw identifiers.
- Statistics — activity: sorting now spans all pages (was per-page).
- Media library — track details no longer fail on a corrupted file.
- Media Manager — undoing a batch rename no longer stops halfway (retry kept).
- Media Manager — rename history labels follow the app language.
- Media Manager — quality-score labels (popup) now follow the app language.
- Media Manager — file info: track language/channels shown in your language.
- Media Manager — file info: detected labels (resolution, source…) shown in your language.
- Media Manager — file info: frame rate now displays correctly (NTSC).
- Media Manager — accessible dialogs: keyboard focus, Esc, screen-reader announcement.
- Media Manager — keyboard tabbing skips hidden dialogs and buttons.
- Media Manager — files now line up with their generated names.
- Media Manager — breadcrumb collapses an overflowing path, clearer separators.
- Media Manager — dialog animations disabled when reduced motion is on.
- Media Manager — folder rename to an emptied name is refused (was silent data loss).
- Dashboard — "Upcoming releases" now shown in your language.
- Dashboard — activity feed (logins, playback) now shown in your language.
- Dashboard — activity feed: animations disabled when reduced motion is on.
- Media library — TMDB detail pages now shown in your language (English fallback).
- Discover — people, collections, lists and seasons in your language.
- Discover — "For you" and "Based on your preferences" in your language.
- Trailers — carousel shown in your language.
- Top 20 of the month — titles shown in your language.
- Notifications — request/ticket titles shown in your language.
- Daily digest — new additions shown in your language.
- Discord notifications — title, synopsis and link in the webhook's language.
- Discord notifications — test preview in the webhook's language.
- Watchlist — series, episodes and synopsis now shown in your language.
- Watchlist — calendar movies now shown in your language.
- Watchlist — calendar month and day names follow the app language.
- Watchlist — followed media (Suivi tab) shown in your language.
- Notifications — toasts (module + now playing) now shown in your language.
- Discord notifications — language follows the portal default.
- TMDB links — open the page in the app language (watchlist, upcoming).
- Dates now follow the app language (instead of the browser).
- Custom avatars now shown in admin topbar, user list and sessions.
- Portal — Discover page: bigger back button, no sticky hover or sideways scroll.
- Watchlist — Timeline tab: now fills the available height (no empty band).
- Media library — TMDB search: English description shown when the translation is missing.
- Portal users (admin) — drawer: ticket statuses "In progress" and "Resolved" now translated.
- Portal users (admin) — drawer: request and ticket titles in your language.
- Issues (admin) — ticket statuses translated in the list and the status selector.
- Network errors — clear message shown instead of a misleading empty list.
- Lists — poster kept when adding a title from a card.
- Security (admin) — ineffective blocks and self-blocks now refused.
- Security (admin) — configured secret length hidden (fixed-width mask).
- Preferences — simultaneous save from two tabs no longer fails.
- Watchlist — tracking/ignoring a title from two simultaneous actions no longer fails.
- Search (admin) — special characters no longer used as search wildcards.
- Dashboard — service status (online/offline) now follows the app language.
- Statistics (admin) — films counted per full view, series per viewer (not per episode).
- Portal users (admin) — quota audit now shows the value and delta of each change.
- Security (admin) — local addresses shown as "Local" instead of "::1".

## [1.0.0-rc.4] - 2026-05-30

### Added
- Onboarding wizard — Portal module added to welcome and tour steps.

### Changed
- Dashboard — "Requests" cards renamed to "User Portal".
- Admin UI — refreshed dark theme with stronger text contrast for legibility.
- Avatars — level-colored ring (bronze → legendary) on every surface, matching the leaderboard.
- Buttons — MediaKeeper palette applied (violet, brick red, forest green) without affecting charts.
- Appearance — accent picker temporarily removed (MK palette locked).
- Scheduler — UI reorganised by category with compact single-line rows.
- Startup — boot log: `COOKIE_SECURE=` renamed `COOKIE_HTTPS_FLAG=` (env var unchanged).
- CSRF cookie — allowlist validation on polls (hardening).
- Dashboard — card titles unified on the muted text shade.
- Sidebar — clicking a module opens its sub-menu without leaving the current page.

### Fixed
- Dashboard — upcoming-episodes strip is scrollable by hand under reduced-motion (was frozen and clipped).
- Admin — user audit log shows readable action labels (some actions showed the raw key).
- Admin — user XP history shows readable action labels (admin grant, surprise, trophy).
- Portal — events ticker honours reduced-motion (static instead of scrolling).
- Portal — "Available" badge no longer flickers on freshly added Emby items.
- Image proxy — poster tiles no longer hit 429 when a page renders many at once.
- Portal browsing — availability and request-status checks no longer 429 under heavy scrolling.
- Stats — sessions and 24h actives now show photo + tier ring (leaderboard parity).
- Stats — avatar silhouette now correctly centred inside the tier ring.
- Emby avatars — photo updates reflect within ~5 min (was a 7-day browser cache).
- Login — brute-force tracking now ignores username casing variants.
- Auth schemas now reject unknown JSON keys (defence in depth).
- Events — accepting an invitation no longer triggers a self-collision conflict warning.
- Scheduler — task labels are now translated (FR/EN parity).
- Security — generic, stable error codes across media manager, tools and TMDB.
- Security — media paths validated and contained at every sink (manager, library scans, providers).
- Security — sanitisers made linear-time (ReDoS hardening).
- Image proxy and webhooks — hardened against SSRF and DNS rebinding.
- CSRF cookie — rotation at auth boundaries (session fixation fix).

## [1.0.0-rc.3] - 2026-05-22

### Fixed
- Login flow — onboarding wizard no longer hides the forced password change.
- Onboarding — folders step starts empty (no hard-coded English labels).
- Onboarding — media folders are now optional (configurable later via Settings).

## [1.0.0-rc.2] - 2026-05-22

### Added
- Admin password recovery — `scripts/reset_admin` CLI helper + operations doc.

### Changed
- Startup — cookie security warning now points at the `COOKIE_SECURE=false` LAN escape hatch.

### Fixed
- Login crash on fresh installs — missing `user_profiles.selected_title` migration.
- Login — readable error on validation failure (no more `[object Object]`).

## [1.0.0-rc.1] - 2026-05-21

### Added
- Portal admin — "Reset display name" button (re-arms picker overlay).
- Portal: new "PosterCard" cover component, i18n/tokens compliant (integration prep).
- Settings — new Network section with image cache and DNS cache toggles
- Settings → Scheduler — Cache section (hit/miss stats + Clear button)
- Dashboard — reorder cards on mobile via "Customize" title list
- Settings → Portal — event capacity bounds (admin min/max, step of 5).

### Changed
- Duplicates — streamlined action bar (Detections, Last detection)
- Health — 3 posters per row on mobile, close button repositioned
- Health — back-to-top hidden on Config tab, Analyze button icon unified
- Requests — admin: "Settings" tab moved to first position (default on open)
- Dashboard — default widget layout revised (8 widgets)
- Dashboard — "Streams" card removed (info kept in the top ribbon)
- Dashboard — top ribbon condensed on mobile (3 stats + Services full-width)
- Dashboard — plays/alerts counters removed from activity feed
- Notifications — dropdown full-width on mobile
- Health — toggles redesigned (accent ON slide, harmonized pill)
- Statistics — filter pills unified (accent style)
- Stats: Users and Activity tables readable on mobile (horizontal scroll)
- Series tracking — toolbar redesigned (search, filters, export)
- Notifications — "Enable" checkbox replaced with slide toggle
- Notifications — selects and inputs harmonized (custom chevron)
- Tabs — compacted interface on mobile
- Footer — TMDB credits compacted
- Footer — attribution banner removed (credits kept on About page).
- Avatar menu — accent color picker removed (moved to Settings → Appearance).
- Watchlist — "Restore" button realigned (unified radius)
- Statistics — records stacked vertically on mobile
- Watchlist Missing tab: new "Last scan" label, button renamed "Analyze"
- Watchlist: lighter TMDB attribution, Suivi posters aligned with portal (mobile)
- Dashboard — "Live now" avatars aligned with Users (unified silhouette, hover tooltip)
- Dashboard — mobile stats compacted (34 px icons, 3xs labels, lg values)
- Dashboard — mobile "Customize" trigger moved to the topbar (near bell)
- Topbar — subtitle hidden on mobile, title vertically centred in the band
- Topbar avatar — aligned with user-list cards (photo + silhouette fallback)

### Fixed
- Portal: /availability rate limit raised to 120/min, frontend coalescing, 429 toast dedupe
- Duplicates — tab navigation stabilized (Ignored → History/Rules)
- Duplicates — faster first access, view kept in cache
- Duplicates — "Restore" button realigned on movie rows (Ignored tab)
- Health — config save restored (confirmation toast)
- Expired admin session: silent re-login on Requests, clear notice elsewhere
- Login — username accepted regardless of letter case
- Settings — Cleanup requests and GDPR purge task labels restored (scheduler)
- Portal — mobile poster grids unified across lists (3 cols, 2:3 ratio)
- Dashboard — hero "Play on Emby" deep-link fixed (HTTPS + serverId)

## [0.9.9] - 2026-05-14

### Added
- Admin news — create, edit, delete and schedule entries (start/end dates)
- Customizable Requests maintenance mode
- Requests — configurable auto-cleanup of available requests after N days
- Requests — all-time total under each counter (pending, approved, rejected, available)
- Requests / Users — premium full-width revamp (search, filters, table/card view, bulk actions)
- Users — 7-tab drawer (identity, access, security, activity, trophies, notes, audit)
- Users — roles and granular permissions (chat, requests, problems, lists, offline XP)
- Users — access window (start/end) with 1/3/6/12-month extend shortcuts
- Users — disable the streaming account from the admin (active sessions logged out)
- Users — selective import overlay and manual creation of local-only accounts
- Users — reversible soft-delete, audit log, private admin notes, tags
- Users — per-user GDPR export (JSON) and targeted admin → user notification
- Users — online indicator, < 7 d expiry badge, "never logged in" filter
- Users — automatic deactivation on expiry (sessions killed, dedicated audit)
- About page (stack, licenses) and partner credits under Settings
- Page not found — proper accessible 404 with back-to-dashboard link
- Accessibility — keyboard "Skip to main content" link
- Accessibility — focus traps on 20 modals/overlays (Escape restores focus)
- Accessibility — keyboard alternative for rearranging dashboard widgets
- Accessibility — toasts announced to screen readers (aria-live region)
- Accessibility — decorative animations respect prefers-reduced-motion
- Media Manager — lasso selection in lists (Escape cancels)
- Media Manager — wider clickable gutters so the lasso starts off-row
- Media Manager — TMDB search: optional "Year" field to disambiguate remakes
- Watchlist — audio language tags (FR, EN, JP…) on available episodes
- Backups — SQL dump and encryption key embedded by default
- Backups — refuse to start when the path is missing in production
- Backups — operator restore runbook and API-side warning
- Backups — ZIP signature check and entry whitelist (zip-bomb guard)
- Incident runbook with documented recovery procedures
- Automatic webhook alerts on critical incidents (health, DB, scheduler, dump)
- Strict proxy trust, security headers (CSP/HSTS) and secure cookies
- Revocable sessions, strict token scopes and secured WebSocket
- XSS hardening — URL scheme filtering, tighter HTML sanitization
- API hardening — rate limiting, origin checks, authorization enforcement
- CSP — dedicated violation report endpoint with rate-limited logging
- API — configuration payloads reject unknown fields
- Notifications — HMAC signature header on outbound webhooks
- Notifications — single retry on rate-limit errors (capped at 5 s)
- Notifications — structured log on image-host failure (status + snippet, no secrets)
- Logs — global redaction filter (passwords, tokens, JWTs, webhooks)
- Login — success entries log the user identifier
- API — global error handler strips query strings
- Privacy (GDPR) — admin section (toggle, FR/EN editors, pending accounts list)
- Privacy (GDPR) — user tab (policy, ZIP export, delayed deletion, grace-period banner)
- Privacy (GDPR) — preset settings shipped (off by default), delayed deletion cancellable
- Users — "pending deletion" filter
- Scheduler — daily purge of pending accounts (opt-in)
- Database — chat anonymised when an account is removed (instead of erased)
- Startup — warn when the public origin is unset in reverse-proxy mode
- Persistent banner when the at-rest encryption key is ephemeral
- Tests — automatic detection of third-party hosts missing from the security policy
- Deployment — per-stack reverse-proxy guides
- Project documentation refreshed (README, security, architecture, contributing, attributions)
- UX — clear message when the server throttles requests
- Notification settings — explicit confirmation required before clearing every destination
- CSP — allow embedded video loader while keeping cookie-less playback

### Changed
- Requests (admin) — cleaner header, slide toggles, single-locale privacy editor
- Portal admin — Tickets and Lists sub-tabs retired (actions moved to the portal surface)
- Admin lists — moderation moved to the portal Lists page (Admin tab)
- Frontend deps — compile/runtime alignment of locales

### Fixed
- Migrations — atomic commit of the startup sequence (no more silent rollback)
- Migrations — switched the affected schemas to native SQL (fixes a silent async no-op)
- Migrations — version column auto-widened for long migrations
- Migrations — Alembic head chaining resolved
- Startup — achievement validation: unreachable locale files no longer fail the seed
- Statistics — poster hover popup closes after clicking through to activity history
- Edit user — clearing a field (first/last name, email) now persists as a removal
- Edit user — form stays in sync after save
- Trophies — XP history shows the unlocked trophy name
- Trophies — Ultimate Marathoner: a problem that affected earning it has been fixed
- Notifications — context-aware "series / full season / episodes" detection, template and synopsis applied
- Notifications — titles rendered as clickable links (instead of raw text)
- Admin notifications — long messages wrap onto multiple lines
- Reconnect overlay — logo always visible during a redeploy, automatic sign-out if the app was updated
- Dashboard — Activity widget: labels wrap on narrow widths
- Dashboard — Reset/Done buttons compact on desktop, touch target preserved on mobile
- Dashboard — Portal Activity widget: numbers centered, no more overflow
- Dashboard — Customize toolbar: buttons aligned right, Reset turned red, single-line label
- Leaderboard — rank movement arrow no longer overlaps the username (clean truncation on long names)
- Leaderboard — custom avatars honoured across all lists, initial fallback if the image fails to load
- Portal — smaller poster thumbnails on mobile, tap anywhere opens details (action buttons hidden on touch)
- Portal — availability dot unified (canonical cache wins)
- Portal — "Play" CTA removed from hero banners (hero stays informational)
- Portal — hero video sticks to the topbar at every width
- Portal — fix 500 when the portal sends a TMDB id as text
- Scheduler — "Run now" on obsolete tasks no longer errors
- Follow-up / Missing — duplicate series appear only once
- User deletion — community content anonymised instead of cascade-deleted
- PWA — portal URLs aligned, system name unified, maskable icon fixed
- PWA — Android icons opaque on every variant
- Privacy — English tab label was rendered as a raw key (translation restored)
- Privacy — clean error message when the export exceeds the size cap
- Database — missing foreign-key constraints added on event and XP tables
- Login — GitHub icon restored with the correct link, text version line dropped
- Build — LF line endings enforced on scripts, CRLF auto-fixed at container build
- UX — credits padding tightened, deduplicated login GitHub link, container mention dropped
- Users — local admin account flagged as "Local" instead of an external source
- Users — admin last-login stamped on every sign-in
- Users — stats banner refreshed immediately after deactivation
- Users — drawer no longer closes on outside click (close button only)
- Users — access end shown in hours/minutes when less than 24 h remain
- Users — Status column coloured green/red depending on account state
- Users — access start defaults to the account creation date
- Users — Audit tab translated and summarised in plain text
- Users — Trophies tab: translated names, aligned icons without animation, rarity badge + XP
- Users — calendar picker icon visible on date fields
- Users — "Force logout" button clarified as not affecting the streaming account
- XP — inactive accounts earn XP when the admin enables "offline XP"
- XP — post-session grant no longer crashes when an ORM session expires
- XP — watched duration clamped to item runtime (long pauses no longer push past 85 %)
- XP — trailers and non-Movie/Episode types no longer grant XP
- XP — action table cleaned of zombie entries (covered by the achievement system)
- Sessions — real watched duration used (clamped), no more fake 24 h+ sessions after a restart
- Sessions — end stamped at the last sighting (not at the moment of detection)
- Admin debug — "Recheck all achievements" button to backfill history
- Admin debug — "Reset a trophy for everyone" button (drops UA + refunds XP)
- Profile — monthly ranking shows the 15 rows without inner scroll
- Duplicates — Ignored tab now compact rows grouped by series with a "Restore all" header button
- Security — dropped `unsafe-eval` from CSP (precompiled locales)
- Stats — Top 20 and genre stats count sessions with the same rules

## [0.9.8] - 2026-04-28

### Removed
- Alternate themes removed — only the dark theme remains, return in v1.0

### Added
- Tickets — full overhaul: anchor to a library title (season/episode for shows) or off-library, premium conversation, status/source/issue filters
- Tickets — admin alert on creation, auto-close after 7 days of inactivity
- Media Manager — move: suggested folder matching the source parent at top of list ("Suggested" / "~Suggested" badges)
- Media Manager — move: "Create a folder here" card with inline input (Enter creates + selects)
- Media Manager — "copy" button on each generated new name
- Dashboard — new "Requests — upcoming events" card (next 5 scheduled portal events)
- Mobile dashboard — automatic vertical stack on phones
- Dashboard — two Requests cards (actions / activity, 24h/7d toggle)
- "Lists" tab in the Demandes admin (moderate public lists)
- Admin-only Requests management page: backdrops, weekly stats, filters, sort, quick actions
- Backdrop added to requests (TMDB at create time, auto-backfill)
- Admin password change from Settings → General
- Security tab (Settings): login history, manual IP/user block
- Auto-block after 5 failed attempts, alert after 3
- Sensitive keys (Emby, TMDB, OpenSubtitles…) encrypted at rest
- App-style mobile navigation bar (bottom bar + iPhone notch)
- Polished mobile experience (touch targets, hover gated on touch)
- Admin on mobile: larger touch targets, drawer + notch, tables in card mode
- Media Manager — "Words to ignore" tab: editable list of tags stripped before TMDB search

### Changed
- Sidebar — "Requests" section renamed to "Requests module"
- Sidebar — sub-tabs exposed directly under each module (no more in-page tab bars), auto-expand
- Requests module configuration accessible from the sidebar (below Users)
- Demandes — horizontal scrollers: left/right arrows on desktop, native swipe on touch
- Media Manager — move overlay redesigned (960×640 modal, breadcrumb, auto-suggestion, recents accordion)
- Media Manager — "Organize folders" overlay redesigned (matches the move modal style)
- Media Manager — "Rename folder" overlay redesigned (same style)
- Sidebar — "Media" category renamed to "Modules"
- Filters unified across every module (pill style, accent glow on active)
- Settings → Appearance: "Neon glow intensity" slider (0 % to 200 %)
- Login page: browser auto-fill disabled
- Admin URLs standardized (old bookmarks must be re-created)
- Notifications: opening the bell marks all as read ("Mark all" button removed)
- Sidebar — numeric pill next to Notifications removed
- Subtitles — Library: filter bar split into 3 groups
- Subtitles — OpenSubtitles quota moved to the page header, visible from every tab
- Backend error messages now translated client-side (no more raw English)
- Admin "delete request" fully removes the row (immediate resubmission)
- Retry badge (x2, x3…) switched to red to match the "Rejected" tag
- User profile popup (Statistics): compact layout, full name on hover
- Discord notifications: episodes grouped by season as soon as 2+ are added

### Fixed
- Discord notifications — recent additions: item refreshed from Emby just before sending (held back while overview/year missing)
- Media Manager — sanitisation: "/" and "\" replaced by a space (no more glued words)
- Media Manager — move: search field cleared on folder/category change
- Media Manager — move: folder cards' HTML structure fixed (nested buttons)
- Media Manager — TMDB search: breadcrumb re-runs search on the parent folder
- Media Manager — TMDB search: multi-selection runs only when all share the same cleaned title
- Media Manager — rename: list resyncs with the NAS automatically (no more "source not found")
- Media Manager — move conflict / rename errors modal: labels localized
- Media Manager — rename: titles ending with "…" or "..." no longer rejected
- Media Manager — lasso: correct selection after scrolling
- Media Manager — Add season: episodes linked to checked files, source extension preserved
- Media Manager — renamed file keeps its row in the list
- Dashboard — Recent activity: titles and labels no longer follow the accent colour
- Mobile dashboard — header: title no longer truncated by dots and avatars
- Watchlist mobile — Timeline: titles no longer truncated (2-line wrap if needed)
- Watchlist mobile — Calendar: square cells with number + event-count pill
- Watchlist mobile — Ignored: name, tags and "Restore" button stacked vertically
- Watchlist — Ignored: tooltip on hover over truncated series name
- Statistics mobile — Users & Activity: title/filters/search stacked
- Statistics mobile — User profile: popup fits viewport and scrolls, sticky header
- Statistics mobile — Charts: toggles full-width, no longer truncated
- Browser tab titles fixed across the Demandes module
- Dashboard — "Requests — action" card no longer truncated with the Manage button
- Newly-added title availability reflected within 1 minute (no reload)
- Monthly ranking: no more 401 error when the admin isn't signed into the viewer
- Statistics: labels and durations (Record, Streak, Top, Peak, "X ago") follow the active language
- Media Manager: "Custom" word stripped from TMDB auto-detection
- Discord notifications: cover art displayed, TMDB link on episode notifications, default texts in French
- Discord notifications: configured delay interpreted in seconds (no more ×60)
- Subtitles mobile — Search: dropdowns and buttons stacked
- Notifications mobile — Templates: list, editor, Discord preview stacked
- Onboarding mobile: steps rail scrollable, panels resized, touch targets widened
- Demandes — mobile home: "Top 20 of the month" title no longer nibbled by the hero
- Demandes — mobile home: hero shortened (52 vh) to lift carousels higher
- Demandes — mobile top nav: logo + icons on a single row
- Demandes — mobile top nav: top gradient softened to let the hero show through
- Demandes — mobile hero: trailer sound toggled by tapping the hero (mute button removed)
- Demandes — desktop hero: title, synopsis and buttons pulled closer to the bottom
- Demandes — hero: trailer crossfade veil now full-screen
- Demandes — mobile hero: action buttons shrunk to fit a 400 px row
- Demandes — mobile hero: trailer edge-to-edge (ellipse mask removed)
- Demandes — top bar: calendar and bell aligned 100 % on the style of the other icons

## [0.9.7] - 2026-04-17

### Added
- New "Based on your preferences" carousel driven by a genre picker in Edit my profile
- Enriched profile cards: longest marathon, movies vs series, time of day, record month
- 11 extra genres mapped (History, Western, War, etc.)
- 4 Mythic trophies and 7 "Masters" meta-trophies with unique avatar effects
- 6 trophy rarity levels, with animated effects on the rarest ones
- Trophies overlay: search, "With reward" filter and pin up to 5 achievements on your profile
- Equipped title selector in Edit my profile
- Built-in folder browser in the onboarding wizard
- Monthly request quota shown as toast, admin accounts unlimited

### Changed
- Demandes profile revamped: new section order and recommendation carousels
- Monthly leaderboard extended to the top 15 with rank-change arrows
- Dashboard: Top users widget replaced by the monthly XP leaderboard
- Dashboard cards with colored icons (plays, duration, storage, duplicates)
- Secret trophies now also shown in their natural category
- Voting on requests removed: a requested title stays unique
- Sensitive backoffice actions better guarded against double-clicks
- Tickets: shortcut in the avatar menu and notification when an admin replies

### Fixed
- Strict filtering of plays without poster or TMDB match
- "Watched" detection now sourced from Emby instead of the local table
- Episodes grouped under their parent series in "Continue watching"
- Genre recommendations use OR operator for more results
- "Make a request" dialog redesigned with partial availability handling
- "Most rewatched" counter stabilized against corrupt sessions
- Emby public URL kept when the tool is toggled on or off
- "Requested" tag shown instantly after submission
- Episode names: English fallback when TMDB returns a placeholder
- "Hide adult content" and "equipped title" fields now actually saved
- Episodes ignored by admin honored in the request dialog
- "Request" button on detail page opens the request dialog

## [0.9.6] - 2026-04-14

### Added
- Achievement system: 150+ trophies across ~20 families + 29 secret trophies to unlock
- Level system (max 50) based on XP
- Year badges on seasonal trophies
- Reward titles displayed in the sidebar and leaderboard
- Full-screen overlay dedicated to trophies, with categories and per-achievement details
- Enriched profile statistics: member-since date, rank, genres, favorite day, most rewatched movies and series

### Fixed
- Total watch time displayed as 0h
- Some secret trophies did not unlock

## [0.9.5] - 2026-04-13

### Added
- Redesigned Demandes profile page with a new layout
- 7-tier visual rank system (Bronze → Legendary) with progressive visual effects
- Horizontal genre cards, favorite-day mini chart, "Most rewatched" section
- Trophy section with visual grid and progress bar toward the next achievement
- Monthly leaderboard based on XP with tier-colored avatars and player titles
- "Member since X months" block in the sidebar

### Changed
- Leaderboard now ranks by XP earned this month instead of play count

## [0.9.4] - 2026-04-05

### Added
- Complete Subtitles module redesign with integrated manager
- Library browser with responsive poster grid (supports 21:9 ultrawide)
- Detailed overlay for movies and series: subtitles, audio tracks, search and download
- Automatic episode grouping by series
- Delete audio and subtitle tracks directly from the interface
- Search and download via OpenSubtitles with quality scoring
- Language profiles for subtitles
- Persistent download history
- Season × Episode matrix view for series
- Batch download with progress tracking
- Automatic subtitle download for new media
- Full audit mode (missing, forced, image-only, encoding)
- SRT desync detection and manual shift correction
- Automatic subtitle encoding fix
- Side-by-side subtitle comparator
- Library stream search with mass deletion
- Extended support to 28 languages (Arabic, Chinese, Korean, Japanese, Hindi, etc.)

### Changed
- Full internationalization: all interface text is now translated
- Dates and times now display in the browser's locale

### Fixed
- "Top audio languages" shown instead of "Audio language" in now playing
- Image (PGS) subtitles are now counted in language pills
- Movie overlay works again
- "Missing" filter is faster
- Statistics tab no longer loads in an infinite loop

## [0.9.3] - 2026-04-02

### Added
- Dynamic categories in Media Manager with built-in folder browser
- Lasso (rectangular) selection in the file list
- Context menu (right-click) on files, folders and generated names
- Keyboard navigation with Backspace to go up in the folder hierarchy
- File extension filtering in the Media Health module with clickable chips
- File extraction can now be undone from the history

### Changed
- Media Manager configuration window is more compact
- Media Manager tabs use the full available width with horizontal scrolling
- Automatic file name cleaning now also strips `[...]`, `(...)` tags and `10BITS` / `8BITS`
- Dashboard upcoming releases show episodes up to 2 days old with a dedicated badge

### Fixed
- Media Health filters stayed hidden when no results matched
- Duplicate-rules dropdown was unreadable in light mode
- Tracked movies and series did not appear in the calendar
- 2-hour timezone offset corrected
- Scheduled tasks now start at midnight for intervals ≥ 1h

## [0.9.2] - 2026-03-31

### Added
- Bulk delete for activities in Statistics / Activity

### Changed
- "Top by genre" radar chart is larger for better readability
- CSV / JSON export buttons in Watchlist / Missing are larger and more visible

### Fixed
- Dashboard "Duplicates" card showed wrong count by including ignored duplicates
- User profile popup in Statistics opened behind the sidebar
- Content exclusions were not applied to user statistics
- Exclusions dropdown was unreadable in light mode
- Tracked movies and series did not appear in the Watchlist calendar

## [0.9.1] - 2026-03-29

### Added
- New changelog system with "What's new?" popup and dedicated page accessible from the sidebar
- Discord notifications available in French and English, with automatic adaptation to the selected language
- New Media Health module with Dashboard widget (overall score, obsolete codecs, resolution, missing subtitles)
- New Subtitles module: search and download via OpenSubtitles
- Custom day count in statistics charts

### Changed
- Dates and times now display in your browser's local timezone
- Statistics and Notifications pages are fully translated
- Version number in the sidebar is dynamic and clickable
- History browsing is more reliable (no more duplicates or missing items)

### Fixed
- Upcoming releases show right after startup
- Watchlist counter appears immediately in the sidebar
- Discord notification tests send the correct message type
- Cover images no longer disappear after the first Discord test
- Notification preview no longer shows two overlapping messages
- Activity chart respects the selected number of days

## [0.9.0] - 2026-03-15

### Added
- Full backup and restore of the configuration
- Download, restore or delete backups from Settings
- Scheduled automatic backups via the task scheduler

### Changed
- Redesigned first-time setup wizard

## [0.8.0] - 2026-03-01

### Added
- Task scheduler: manage automated tasks from Settings
- First-time setup wizard to guide new users

## [0.7.0] - 2026-02-15

### Added
- 11 visual themes (Dark, AMOLED, Nord, Sakura, Cinema, and more)
- Advanced customization: adjustable border radius, custom wallpaper with opacity and blur
- New Settings interface organized in tabs

## [0.6.0] - 2026-02-10

### Added
- Interface available in French and English
- Language selector in the top bar
- Automatic browser language detection

## [0.5.0] - 2026-02-01

### Added
- Complete new interface: Dashboard, Statistics, Duplicates, Logs, Watchlist, Notifications, Settings
- Now Playing carousel on the Dashboard
- Real-time statistics ribbon
- 6 customizable Dashboard widgets
