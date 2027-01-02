# Changelog

<!--
[Unreleased] section: accumulate small changes here over time.
When ready to ship, rename `[Unreleased]` to `[x.y.z] - YYYY-MM-DD`
and update APP_VERSION in backend/api/changelog.py and the version in
frontend/package.json (a test checks that they match).
This section intentionally has no date so it is not shown to users.
-->

## [Unreleased]

### Action
- Privacy — MediaKeeper now records who saw and opened a news item, and which smiley each member reacted with. If the privacy text of the installation was changed, add it there; the same after the settings of an older backup were put back.
- News and polls — the news items that are over and the poll results already shown become visible again to the members, even those who joined since. Before updating, delete what should no longer be read, such as a code or a link.

### Added
- News — nothing said whether a news item was read. Each row now shows how many members saw and opened it, and their reactions; a click gives the names and the dates.
- News — members can react to a news item with a smiley. A setting turns the reactions off, one news item at a time.
- News — the news items that are over were mixed with the others. They now have their own history, below the current ones, with their numbers; the members can read them again too, as long as they are not deleted.
- Polls — a result shown to the members went away after a few days. It now stays in their "News and polls" page, without the names; a result never shown is not there.
- Duplicates — a deleted file was gone at once. It now waits in a trash, for 30 days or the time chosen, and can be put back. Its space is only freed afterwards.
- News — the text was plain, with neither bold nor headings. It now takes the formatting of a help article (headings, sizes, colors, lists, links), and a preview shows the result before publishing.
- News — the text being written was lost if the window closed. It is now kept by the browser as it is typed, and comes back when the window opens again, with a button to start over.
- Media manager — a new version of the page can be tried. One button goes to it, another goes back to the previous one, which is still the one that opens first.
- New media manager — each file has its new name beside it, already filled in and open to changes. The line says whether the name is certain or to be checked, and nothing uncertain is ticked by itself.
- New media manager — the model of names and the automatic replacements are the same for every administrator, and apply to every name proposed.
- New media manager — "Rename and put away" sends each file to the folder of its title, the one that is already there or a new one. The folders are shown before anything moves.
- New media manager — libraries kept by letter, by year, by genre or by collection stay that way. A title that is already there is found in its subfolder, and a new one goes to its letter or its year.
- New media manager — a title that has no folder yet goes to the place chosen for its kind: series, anime, documentary or film. That choice is kept for the next ones, and can be changed when putting away.
- New media manager — renaming, moving, extracting and deleting can be undone, at once or later from "Last actions". Subtitles and pictures follow their video.
- New media manager — subtitles follow their video even under another name, as "French.srt" or those of a "Subs" folder. They take the name of the video and keep their language.
- New media manager — when the disk of a place is no longer plugged in, only its folder is left, empty. Nothing is sent there: these files would be hidden once the disk is back.
- New media manager — what is deleted or replaced waits in the same trash as that of Duplicates, 30 days or the time chosen. "Delete right away" is still there.
- New media manager — two folders can be opened side by side. Files go from one to the other with the mouse, or with cut and paste.
- New media manager — when a file is already there, the two are compared: picture, languages, duration, size and date. Neither is replaced unless asked to.
- New media manager — when several series have the same name, the one you already have is chosen. When you have none of them, or several, the title is still to be checked.
- New media manager — a film in its extended, director's or 3D version keeps that mention at the end of its name.
- New media manager — a guided tour presents the page the first time, with bubbles on each part. A question mark button starts it again.
- New media manager — the details of a file show its picture, its audio tracks and its subtitles, and go to the next file without closing. They warn when a name announces several languages and the file holds only one.
- New media manager — putting files away or extracting them leaves folders without any video. The page then offers to delete them, once it has shown what they still hold.
- New media manager — some seasons, often of anime, are not on TMDB under the same number. The title of the episode is then looked for in its other numberings and is to be checked, else the one already in the name is kept.
- New media manager — before putting files away, the page says which episodes or films you already have under another name, with both sizes. Those files stay where they are, unless you ask to keep both.
- New media manager — Emby looks at the library again by itself, one minute after the last action, to show the new names and the new places. A right click on a place asks for it at once.
- New media manager — “Only those to change” shows the files whose name is not right yet, and nothing else, to see at a glance what is left to do in a folder.
- New media manager — “Rename the folders…” proposes the name of each ticked folder: the title and the year, or the season written as the others are. Each name can be changed before it is applied.
- Monitoring — nothing warned when a disk was filling up. A message is now sent to the monitoring Discord channel, if one is set, when less than 2 GB is left for the data or for the backups.
- Error messages — nothing linked an error seen on the screen to its line in the Logs. When the error comes from the server, some of the messages now carry a short reference, the same as in the Logs.

### Changed
- Sidebar — the Discord, GitHub and Wiki icons only showed on the sign-in screen. They are now also at the bottom of the bar, above "About".
- Sign-in — the wiki icon now opens the GitHub wiki.
- Media Manager — the language of the titles was chosen in each browser. It is now the same for every administrator.
- Administrators — the list of administrators in the configuration of the server now applies to the portal too. An administrator without an Emby account is signed out there when their name is taken off it, as they are from the dashboard. An account linked to Emby keeps the role it has on the "Users" page, where it can be changed.

### Fixed
- Statistics — a series Emby created again could receive the plays of another one of the same name, and a single episode those of a whole import. MediaKeeper now compares their numbers when it knows them, and leaves such an import aside.
- Statistics — a series or a film created again under a translated name stayed "not found". MediaKeeper now finds it by the length of its files; for a series, if the episodes watched are enough to recognise it.
- Statistics — a series created again, then renamed by Emby, kept its former name in the history. Those MediaKeeper renames while relinking them, from this version on, now follow the name Emby gives them, if the episodes watched are enough to recognise them.
- Statistics — the list of recreated titles repeated the name of a series for each of its episodes. They are now grouped, with their number and the reason.
- Duplicates — a rule could delete the only version of a film in your language. Each version now shows its languages, and the only one to speak one is never deleted by a rule any more.
- Duplicates — the window of "Keep" read "Keep this file" above the name of the file it deleted. It now names what stays and what goes, with the folder, the definition and the size, and warns when a language goes too.
- Duplicates — a film seen by two paths, its disk and the pool of disks, was taken for two copies: deleting one deleted the film. MediaKeeper now checks that the other version is still there before it deletes for good.
- Duplicates — a file listed under two titles could be deleted while the other title had no other. The rules now leave it alone.
- Duplicates — a deleted file only showed in the history once the page was reloaded. It is there at once.
- Duplicates — an extended cut and the theatrical one were taken for copies. The rules leave them alone when the file name says so.
- Duplicates — a changed rule was not saved, and the former one came back with the page. Every change is now kept, and the rules are the same for every administrator.
- Duplicates — between two versions that matched the same rule, the first in the list was kept, even the lesser one. The next rules now decide, then the best one stays.
- Duplicates — the "Preferred codec" rule understood neither "H265" nor "x265", the other names of HEVC: the version wanted could be deleted. It now understands them.
- Duplicates — the "Minimum resolution" rule always kept the highest definition, even when followed by "Keep the smallest". It now means "at least": the next rule decides between the versions that are high enough, and when none is, the highest stays.
- Picture quality — a widescreen film without its black bars was rated below its real quality: a 4K film showed as "1080p". Duplicates, Statistics and Media Health now read the width of the picture as well.
- News — when the list could not be read, it showed as empty. It now says so, and offers to try again.
- News — past twenty news items, an old pinned one came back a second time after "Load more". Each now shows once.
- Help — in the editor of an article, the same text size could not be picked twice in a row. The menu now follows the selected text.
- Help — in the editor of an article, a line starting with a year, such as "2027. A good year", became a list and showed as "1. A good year". It now stays as it is, and so does "M. Smith" pasted as plain text.
- Portal administration — a click beside a window being filled in closed it and erased the text, such as that of a news item. It now closes from the cross, "Cancel" or the Escape key.
- Portal administration — with the keyboard, after a refused save, the Tab key went behind the window, such as that of a news item. It now stays inside.
- Dashboard — a member who had only left Emby open could show as "watching", paused and without a title, and count among what is playing. Only what is really playing or paused shows now.
- Backups — after a long stop of the server, the first successful backup deleted all the older ones. The last three complete ones now always stay, and a box allows not keeping them.
- Backups — without a backup folder, the page showed "Failed to load", and creating a backup failed without saying why. It now explains what to add to your docker-compose file, and so does the Scheduler.
- Backups — restoring a damaged archive showed a general error. The message now says that the archive is invalid, so that you can pick another one.
- Backups — "Import & restore" replaced your settings as soon as a file was chosen, and "Restore" did not say what it replaced. A window now names the backup, what it will replace and what will not change, before anything is modified.
- Startup — with a network share or a USB drive mounted on the folder of the backups or of the logs, MediaKeeper could refuse to start. It now starts, and the log only says so when it cannot write there.
- Restore guide — it replaced the database without keeping a copy. It now checks the archive first, says how many accounts it holds, keeps the database in place so that you can go back, and lists what to do again afterwards.
- Update and incident guides — after a failed update, they had you restore a backup for no reason. They now say that putting the previous version back is enough, as nothing was written to the database.
- Backups — a backup made with the logs, or of a large database, could be refused when putting it back although it was good. It is now accepted.
- Media Manager — renaming removed the comma of a title, such as "One day, one night", and glued together the words around a slash. The comma now stays, and the slash becomes a space.
- Media Manager — in "Configuration", the name format, the replacement rules and the profiles were saved but changed no name. They now apply, and are the same for every administrator.
- Media Manager — "Season 10" came before "Season 2". Folders, files and the series of the Watchlist now follow the order of the numbers.
- Media Manager — with several seasons in the list, an episode could be given the name of another one. A name now goes to the file that bears its number, in the folder of its season.
- Media Manager — opening "Season 01" dropped the chosen series. It now stays chosen, and the season that was opened selects itself.
- Media Manager — the automatic search cut some titles short, like "Independence Day", searched as "Ind". It now searches the whole title.
- Media Manager — moving about fifteen files from one disk to another blocked MediaKeeper for everyone, until the copies were over. Everyone can now keep browsing meanwhile.
- Media manager — the details of an empty or damaged file opened with nothing in them. They now say that it could not be read.
- Media manager — a copy to another disk began without looking at the room left, and could fill it before failing. It is now refused at once when there is not enough, and the original does not move.
- Media Manager — behind a proxy that gives up after a minute or two, a long move was announced as a failure while it went on. The screen now says that it may still be going on, and to check the list.
- Media Manager — with the files of several folders listed together, deleting one went back to the list of folders. Its row alone now goes, and the list stays open once sorted, filtered or renamed.
- Media Manager — a file whose episode TMDB does not have, as the second half of a double one, could be given the name of another. It now keeps its number, and its row says "Not on TMDB".
- Media manager — videos in .ts, .m2ts, .webm or .mpg were missing from the list. They are now there.
- Media manager — changing only the capitals of a name could be refused, as if another file had it. The change is now made.
- Statistics — starting an import again while it was still at work could freeze the whole application for minutes. The second one now waits for the first, then says the plays are already here.
- Statistics — from a page left open, "Merge" could send the plays of a member to another one erased meanwhile. It is now refused.
- Lists of the administration — two administrators adding something at the same moment (ignored episode, followed title, exclusion from the statistics) lost one of the two choices. Both are now kept.
- Double click — a message reported, an alert read, a duplicate ignored or a setting saved for the first time could give an error, or count twice. It is now taken once.
- Portal home — a title featured twice came up twice in the banner. It is now there once, and adding it again after turning it off features it again.
- Library — a single film with odd details in Emby (impossible TMDB number or year, very long name) stopped the update of the whole library: nothing became "Available" any more. It is now left aside, and the others go on.
- Large installations — every chat message, request or poll had all the trophies counted again, and could slow the whole portal down. Only the trophies concerned are now checked.
- Requests — a request approved from a page left open, or by two administrators at the same moment, told the member twice, or two opposite things. Only one decision now counts, and the second administrator is told.
- Subtitles — the same batch started twice at the same moment downloaded everything twice and counted twice on the quota. The second start is now refused, and a batch that fails as it starts no longer blocks the next ones.
- Watchlist — an episode showed as ignored even when the server had not saved it. It now comes back to the list, with a message.
- Logs — a value the database cannot hold filled the log with a long trace. It is now refused, in a single line.
- Scheduler — when the server started with a wrong date, almost every automatic task stopped until the next restart. Each one now goes on at its usual pace.
- Scheduler — a task that no longer answered, on a frozen network drive for example, blocked all the next ones. It is now stopped after one hour or six depending on the task, and the others go on.
- Users — an access that had come to its end stayed open for as long as a long scan of the library was running. It now closes without waiting for the scan to end.
- Scheduler — when Emby was off or refused the key of MediaKeeper, almost every task was shown as successful. The page now says why Emby is unavailable, and the tasks start again on their own when it is back.
- Monitoring — a database that was cut sent some fifteen messages, and an outage of Emby was not named. Each outage now has a single message, which says what is missing, then another one when it is back, even after a restart.
- Library — when TMDB no longer answered, the scan waited title by title, sometimes for more than half an hour, and requests were no longer marked available. It now stops after a few tries, keeps what was known and tries again later.
- Discord notifications — films and series that arrived while Discord was down, or more than thirty at once, were never announced. They now wait for up to a day, and leave as soon as Discord answers.
- Discord notifications — switched on again after weeks, they announced dozens of titles that had long been there. Only those of the last day are announced now.
- Discord notifications — a restart while the additions were being sent sent again those that had already left. It now goes on where it stopped.
- Feedback — a report accepted just before a restart could disappear without having been sent. It now comes back to the list to handle.
- Posters — when TMDB answered with an error, a poster could stay missing for a week in the browser, with the image cache turned on. It is now asked for again on the next visit.

## [1.0.0-rc.12] - 2026-12-31

### Changed
- Sidebar — a new version of MediaKeeper went unnoticed. An animated card now announces it, until its release notes are opened.
- Changelog — every line has been rewritten to be easier to understand.

### Fixed
- Movie nights — the announcement of a night open to everyone also went to disabled or deleted accounts. Only open accounts receive it.
- What's new today? — a disabled or deleted member stayed on the podium for up to an hour. They now leave it at once.
- Statistics — "titles left aside" stopped at 50 and counted theme songs. The number is now right, and an arrow shows that the list opens.

## [1.0.0-rc.11] - 2026-12-28

### Action
- Before updating — make a full backup. This version changes the database a lot, and the backup will allow going back.
- Sign-in — everyone has to sign in again once after the update.
- Portal — to enter the portal, an administrator uses their MediaKeeper password.
- Users — run "Sync Emby IDs" once. If the "Emby links to check" window opens, settle the accounts it shows.
- Portal — choose the country in the portal settings. If the portal is in French, France is already chosen.
- Trophies and XP — put the portal in maintenance, then run the full recalculation once: Configuration › Debug › Maintenance › Full recalculation. It applies the new rules to the whole history.
- Privacy — the privacy text of the installation does not mention polls. Add that the answers of members are stored.
- Sign-in — if `JWT_EXPIRE_MINUTES` had been raised, set it back to 60. This setting now only counts when the "Remember me" box is unchecked.

### Added
- News — polls can be created, with answers to choose or to write, anonymous or not. Their duration is set, and the results are followed live.
- News — a news item can have a picture and be pinned.
- Debug tools — the full recalculation works out the trophies and XP of every member from their history. It shows the result before applying it, and can be undone for 30 days.
- Debug tools — a trophy catalog tells how each one is earned, who already has it and how far a member is.
- XP boosts — a boost can count for some libraries only, such as the Christmas one.
- Maintenance — days when the server was down can be declared. They no longer break the days in a row of members.
- Notifications on phones — a new tab turns them on for the whole server and tells whether they work.
- Notifications — administrators are told of a request to approve, a new issue, a reported chat message, a duplicate or an expired account. The most important ones also reach the phone.
- Notifications — a member is told when their report is handled, and when maintenance is turned on.
- Adult content — a member can report an adult title. A new tab allows accepting or refusing each report.
- Users — a member's sheet allows linking them to an Emby account, even one already taken by somebody else.
- Users — a member blocked or deleted in Emby is signed out of the portal automatically.
- Title page — on the portal, administrators see who watched a title, how far and how many times.
- Sign-in — the "Remember me" box keeps the session open for 90 days after the last visit. Without it, the session lasts an hour.
- Country of the installation — the setup guide works it out, and it can be changed in the portal settings. Age ratings and streaming platforms depend on it.
- Portal — if the TMDB key or the country is missing, the bell and the portal home say so.
- Portal settings — titles without any genre can be hidden. This is on by default.
- Statistics — when a rename makes Emby create a title again, its former plays are given back to it.
- Statistics — a tool repairs the genres of episodes already recorded.
- Security — a banner warns when MediaKeeper is opened without an encrypted connection.
- Security — the "Purge" button deletes sign-in attempts older than 90 days.
- Scheduler — new tasks take care of announcements, movie night reminders, the daily summary and the XP of polls.
- Test instance — an installation declared as a test instance (`MK_INSTANCE_ROLE`) no longer acts by itself on Emby or on members.

### Changed
- Visual identity — MediaKeeper has a new logo, a new banner and new icons.
- Watch XP — a title watched in full earns 20 XP per hour. Before, a movie gave 10 XP and an episode 3, whatever their length.
- Daily XP — the first visit of the day earns 10 XP instead of 2, even without signing in again.
- Statistics — a day counts towards the days in a row from 5 minutes watched. Music, audiobooks and live TV do not count.
- Trophies — every rule and every text has been reviewed: a trophy is now earned exactly as its text says. Only the full recalculation can take one back.
- Trophies — 100% no longer asks for impossible trophies, such as those for series when the library has none.
- Secret trophies — they all showed as "???". Members now see their name and icon, but not how to earn them.
- Debug tools — giving or taking back a trophy or XP first tells what it will change.
- Portal — the "Today's digest" window is redesigned: news first, then what concerns the member.
- Automatic request allowance — it counts the days the member came, even without signing in again.
- Adult content — when it is allowed, only members who do not hide it can request it.
- Users — an access closes at the exact time of its end date. Before, it stayed open until the next run of the scheduled task.
- Security — blocking a name or an address also closes the pages already open, within a minute or so.
- Maintenance — members see the waiting page within a minute or so, then the portal comes back by itself.
- Sign-out — signing out only closes the connection of that device. The other devices stay signed in.
- Duplicates — the search needs far less memory on a large library.
- Network — the pictures kept on disk no longer exceed about 2 GB.
- Issues — the word "ticket" is replaced by "issue" everywhere.
- Changelog — the page is redesigned: what has to be done first, then what is new by topic, with a search.

### Fixed
- Statistics — importing a history counted twice the days already recorded by MediaKeeper. The import now only adds the missing days.
- Statistics — an import filed plays at the wrong time, took music for a movie and forgot genres. All of this is fixed.
- Statistics — the language recorded was the first one of the file, not the one heard. It is now the right one, and only the subtitles shown count.
- Statistics — a title stopped shortly after the start could be counted to the end. Only the time really watched counts.
- Statistics — a renamed library lost its former plays. It keeps them.
- Statistics — an episode had no genre. It now takes that of its series.
- Dashboard — a figure that could not be loaded showed as "0". It is now a dash.
- Left menu — the counters kept an old figure when the server did not answer. They go away.
- Media Manager — moving, extracting or merging files could overwrite others without warning. MediaKeeper now asks before replacing a file.
- Media Manager — replacing a file deleted the old one before the new one was there: a cut could lose it. The old one only goes once the new one is in place.
- Media Manager — if the list changed during the confirmation, another file could be deleted instead. Only the chosen files are touched.
- Media Manager — pressing Delete to remove a suggested name also asked to delete the real file. Only the name is removed.
- Media Manager — deleting a shortcut erased the real content. Only the shortcut is deleted.
- Media Manager — a folder that could not be read, or full of files MediaKeeper cannot show, was said to be empty. It now tells what is the matter.
- Media Manager — "Organize folders" could mix two series under one name. It refuses two identical names, and asks before merging two folders.
- Media Manager — a whole tab or the backup folder could be deleted, moved or renamed by mistake. This is now refused.
- Media Manager — a failure showed as a code. A sentence says why, and the deletion question counts the files about to go.
- Media Manager — "Generate names" took episode 100 for episode 10. It reads the whole number, and marks with a "?" the names it is not sure of.
- Duplicates — applying the rules deleted at once, without checking the version kept. The list of files shows first, and the last version of a title is never deleted.
- Duplicates — different files, such as two episodes or the two parts of a movie, could pass for duplicates. They are flagged, and the rules leave them alone.
- Subtitles — removing several tracks at once could take out the wrong one. Only the chosen tracks go.
- Subtitles — replacing or deleting a subtitle file now asks for a confirmation.
- Subtitles — the automatic download fetched again subtitles already there in some languages, such as Dutch or Greek. It recognizes them.
- Subtitles — beyond 50 new titles at once, the automatic download forgot the others. Whatever arrives is checked for a week.
- Subtitles — downloads failed when Emby and MediaKeeper did not see the folders in the same place. They work, and each failure gives its reason.
- Subtitles — the library stayed empty on a very large screen and showed a wrong number of pages. Both are fixed.
- Health — an analysis cut short made the issues already found disappear. They are kept, and the page says the analysis is not complete.
- Scheduler — a task stopped by a restart stayed "running" forever. It can be started again.
- Scheduler — a failed task waited for its next turn, sometimes the next day. It tries again after a few minutes, and a lasting outage only sends one alert.
- Scheduler — the page did not show the progress of long tasks. The bar now follows the task from the moment it starts.
- Watchlist — an outage of Emby or TMDB during an analysis emptied the list. The last results are kept.
- Watchlist — the page kept the analysis started by hand, even several days old. It always shows the latest one.
- Watchlist — release dates showed one day too early in America. They are right everywhere.
- Watchlist — an episode announced by Emby without a file counted as present, and one without a date as missing. Both are fixed.
- Backups — when keeping the last ones by number, backups of the settings alone pushed out the full ones. The two kinds are now counted separately.
- Users — the tag filter found nobody if the tag had an accent, like "Invité". It now works.
- Users — importing Emby accounts could create the same member twice. A name already taken is skipped, and the import is much faster.
- Users — a member created by hand earned neither XP nor trophies. They do as soon as they sign in with their Emby account.
- Users — an access that had ended could stay open in Emby, or an extended one close anyway. The end date is now respected.
- Users — the XP history recorded the amount asked to be taken back, even if the member had less. It records what was really taken back.
- Sign-in — a name starting with an accented capital, like "Émile", could not sign in. It can.
- Sign-in — an account disabled in Emby showed "Invalid credentials". The message says the account may be disabled, and whom to contact.
- Password — a refused change did not say why. It tells which rule is not met.
- Sign-out — the page of the previous account could come back with the "Back" button of the browser. This is no longer possible.
- Security — the limit on requests per visitor protected hardly any page any more. It applies to the whole server again.
- Privacy — an account erased at a member's request could be recorded again. It no longer comes back.
- Updates — after an update, the page could keep the old version. From the next one on, the new version shows on first loading.
- Slow Emby or TMDB — a page waiting for their answer made everyone wait. The other pages answer normally.
- Portal and Discord — age ratings and streaming platforms were always those of France. They are those of the chosen country.
- Portal — "Requested by" and the events showed a member's sign-in name. They show the username.
- Help — a provided article, once edited, came back as a duplicate after a restart. It no longer does.
- News and XP boosts — when saving failed, nothing said so. A message tells it, and what was typed is kept.
- Appearance — changing it erased the choices made on the portal. They are kept.
- Setup guide — the chosen language only applied to the administration: members got a portal in French. It now applies to everyone.
- Setup guide — it did not say that the portal stays empty without a TMDB key. It does.
- Search — "élite" did not find "Élite". Capitals no longer matter, whatever the alphabet.
- Language — some texts, file sizes and numbers stayed in French in the English interface. They follow the language of the application.
- Language — a browser in neither French nor English showed MediaKeeper in French. It shows it in English.
- Windows — pressing Escape to cancel a confirmation also closed the window behind it. Only the confirmation closes.
- Windows and menus — the page could be read through them. The background is blurred again.
- Settings — an API key pasted with an extra space passed the test, then did not work. The space is removed when saving.
- "Copy" buttons — on an address without https, they copied nothing and did not say so. They copy, or announce the failure.
- Logs — keys and passwords could appear in the details of an error. They are hidden, as in the rest of the logs.

## [1.0.0-rc.10] - 2026-11-11

### Action
- Time zone — choose it in Settings › General. Without it, the hours shown stay shifted.
- Reverse proxy — if MediaKeeper is behind a reverse proxy, set the trusted proxies again by following the deployment guide.
- Privacy — read the privacy text of the installation again: it has to say what is kept after an account is deleted.

### Added
- Settings — the time zone of MediaKeeper can be chosen. The setup guide asks for it from the start, along with the language.
- Debug tools — a tool takes back the trophies earned because of a wrong time zone.

### Changed
- Portal leaderboard — only the activity of members counts. The XP of trophies and the XP given by an administrator are no longer part of it.
- Dashboard — the leaderboard widget shows each member's level and their trophies of the month.
- Statistics — days, hours and records follow the chosen time zone. The days in a row no longer fall back to zero every morning.
- Users — an Emby account earns XP and trophies without ever having signed in to the portal.
- Users — an "Inactive" account is now "Never activated" or "Deactivated", as the case may be.
- Users — the "Create an administrator" button replaces the one that created a user. It gives a temporary password.

### Fixed
- Statistics — a play left open on a device switched off counted, and the time really watched was slightly underestimated. Both are fixed.
- Sign-in — the wrong passwords of one member could count for another. Each name has its three tries, reset after a successful sign-in.
- Sign-in — the message now says why it does not work: waiting time, Emby out of reach or inactive account.
- Sign-in — the screen no longer reveals anything about an account until the password is right.
- Sign-in — a member with a temporary password could already open the portal and the chat. They have to choose a new one first.
- Security — behind a proxy, a visitor could pass for another address. The false address is ignored.
- Security — "Unblock" sometimes left the person blocked. Their name and address are now freed together.
- Security — a block set by hand could be replaced by a shorter automatic one. The manual one is kept.
- Backups — a restore was announced as successful without putting anything back. The settings now return as they were on the day of the backup.
- Backups — a backup whose secret keys cannot be read can no longer be restored by mistake: it is refused.
- Privacy — an erased person who still watched Emby got an account back. This is no longer the case, and their picture and name are deleted too.
- Users — "Never logged in" listed members who had already come, and the Emby sync linked local accounts. Both are fixed.
- Startup — after a change of the container's user (PUID), the encryption key and the pictures could not be read any more. This is no longer the case.
- Scheduler — a change that failed showed nothing. The reason is shown, and the page updates when coming back to the tab.
- Dashboard — the leaderboard showed members with a private profile. They no longer appear there.

## [1.0.0-rc.9] - 2026-10-23

### Added
- Updates — the sidebar tells when a new version is available. This message can be turned off.
- Requests — a request already approved can be refused, with a reason.
- Requests — a title marked "Available" by mistake can go back. MediaKeeper also asks for a confirmation if the title cannot be found in Emby.
- Requests — a switch hides the requests already available from the list.

### Changed
- Statistics — watch time no longer counts pauses, forgotten players or music. The whole history is worked out again.
- Requests — a finished request is archived instead of deleted: the totals stay right.
- Requests — the page is more compact on a phone.
- Backups — a manual backup holds the database without having to tick the box.

### Fixed
- Requests — a title that reached Emby did not turn to "Available" if Discord notifications were off. It does in every case.
- Requests — posters were missing and the card of available requests showed a wrong total. Both are fixed.
- Requests — a double click no longer sends the same action twice, and a failure is now reported.
- Backups — restoring from a file chosen on the computer put nothing back. The ticked parts are restored, then listed.
- Backups — an incomplete backup could push out a good one. It is flagged, and the good ones are kept.
- Backups — MediaKeeper froze during a backup. It stays usable, and a failure is explained.
- Statistics — "Top watchers" ignored the chosen period. It follows it, and the most watched titles are ranked by time watched.
- Feedback — the reports of an administrator waited for their own approval. They go out directly.
- Chat — a member signed out by force still received messages. Everything stops within 30 seconds.
- Users — forcing a sign-out or changing a password did not close every session. All the other devices are now signed out.
- Confirmations — a double click or the Enter key could confirm by accident. This is no longer possible.
- Errors — technical codes were shown. They are now translated sentences.
- Phone — the page zoomed by itself when a menu opened. It no longer moves.

## [1.0.0-rc.8] - 2026-10-11

### Changed
- Feedback moderation — it opens directly from the report window.
- Statistics — repairing the libraries shows a report: what is repaired, what is not, and the errors.

### Fixed
- Backups — the number of backups to keep was not respected after a manual one. It is.
- Statistics — some libraries bore a wrong name, and intro videos were counted. Both are fixed.
- Interface — some lists, calendars and scroll bars stayed white. Everything follows the dark theme.
- Security — components used by MediaKeeper had known flaws. They are updated.

## [1.0.0-rc.7] - 2026-07-07

### Added
- Feedback — a bug or an idea can be reported, and goes to a Discord channel. This is set in the settings.
- Feedback moderation — reports from members wait for the approval of an administrator, who can correct, accept or refuse them.
- Scheduler — refused reports are deleted by themselves after an adjustable delay.

## [1.0.0-rc.6] - 2026-06-30

### Added
- Media Manager — the order of the tabs is changed by dragging them.

### Changed
- Users — a member without a username is shown under a random one, no longer under their sign-in name.

### Fixed
- Media Manager — it did not always open on the first tab. This is fixed.

## [1.0.0-rc.5] - 2026-06-30

### Added
- Users — each member can have a request allowance, set by hand or adjusted every night according to their activity.
- Users — the permissions and allowances of several members can be changed at once.
- Statistics — the Activity page shows how far each title was watched. Members can be filtered, and columns widened.
- Portal — the default language of members, requests for adult content and a donation link are set in the settings.
- Chat — how long messages are kept is adjustable.
- Scheduler — a task reads the Emby library to know what is available.
- Lists — lists deleted by members can be seen and restored.
- Long lists — requests, issues, users and histories are read page by page, without loading everything at once.

### Changed
- Interface — it is about 10% more compact on a computer, to show more at once.
- Configuration — the screen is organized in sections, with a single button to save everything.
- Statistics — plays of one title in a row are grouped on a single line.
- Dashboard — the next 30 releases are shown instead of 20, and episodes of the same day are grouped.
- Maintenance mode — the chosen message also shows on the sign-in page. Only administrators can enter.

### Fixed
- Language — titles, summaries, dates and statuses often stayed in English, or in the language of the browser. They follow the chosen one, Discord notifications included.
- Media Manager — renaming a folder with an empty name lost files. This is now refused.
- Media Manager — renaming a main folder could move it out of the allowed folders. This is no longer possible.
- Media Manager — undoing a rename of several files sometimes stopped halfway. It goes to the end, or can be started again.
- Media Manager — files were not lined up with their new names. They are.
- Statistics — a movie counted as soon as it started, and a series at each episode. A movie counts once watched, a series once per viewer.
- Statistics — some libraries bore the name of a subfolder. They bear their real name.
- Backups — the number of backups to keep did not apply to automatic ones. It does.
- Discord notifications — the address of the channel could not be saved. It can.
- Issues — the status filter crashed the page. It works.
- Avatars — the picture chosen by a member did not show everywhere. It does.
- Security — an administrator could block themselves by mistake. This is now refused.
- Security — the length of secret keys could be guessed on screen. It no longer shows.
- Network errors — an empty list was shown when the server did not answer. A message now tells what is going on.

## [1.0.0-rc.4] - 2026-05-30

### Added
- Setup guide — it also presents the members' portal.

### Changed
- Interface — the dark theme is redesigned, with more readable texts and the colors of MediaKeeper. The choice of an accent color is removed for now.
- Avatars — a colored ring shows each member's level, from bronze to legendary.
- Scheduler — tasks are arranged by category.
- Side menu — clicking a module opens its submenu without changing page.

### Fixed
- Posters — a page with many posters left some of them empty. They all load.
- Avatars — a picture changed in Emby took up to 7 days to appear. It appears within 5 minutes.
- Users — the log and the XP history showed code names. They show sentences.
- Scheduler — the names of the tasks stayed in English in the French interface. They are translated.
- Movie nights — accepting an invitation wrongly announced a schedule conflict. This message no longer appears without reason.
- Sign-in — changing the capitals of a name allowed trying more passwords. All these tries count together.
- Security — media folders, pictures and notification addresses are better protected against forged requests.

## [1.0.0-rc.3] - 2026-05-22

### Fixed
- Sign-in — the setup guide hid the screen that asks to change the password. That screen shows again.
- Setup guide — the folders step suggested names in English. It starts empty, and can be filled in later.

## [1.0.0-rc.2] - 2026-05-22

### Added
- Lost password — a command (`scripts/reset_admin`) gives access back to an administrator.

### Fixed
- Sign-in — signing in to a brand new installation crashed MediaKeeper. This is fixed.
- Sign-in — some errors showed as unreadable code. They are now sentences.
- Startup — when MediaKeeper is used without https, the startup message tells which setting to change (`COOKIE_SECURE=false`).

## [1.0.0-rc.1] - 2026-05-21

### Added
- Portal — a button makes a member choose a new username.
- Portal — the lowest and highest number of seats of a movie night are adjustable.
- Dashboard — on a phone, the order of the cards is chosen with "Customize".
- Settings — MediaKeeper can keep the pictures and addresses already seen, to load pages faster.

### Changed
- Dashboard — the starting layout is reviewed, with 8 cards and a shorter banner on a phone.
- Phone — tabs, statistics, notifications and posters are better arranged on a small screen.
- Interface — filters, switches and lists look the same on every page.
- Watchlist — the search bar, the filters and the export are gathered in one place.

### Fixed
- Sign-in — the name had to be typed with the right capitals. This is no longer needed.
- Sign-in — an expired session showed an error. MediaKeeper signs in again by itself, or explains what to do.
- Health — the configuration could no longer be saved. It can, with a confirmation message.
- Duplicates — the page opens faster, and going from one tab to another no longer disturbs it.
- Dashboard — the play button opened a wrong Emby address. It opens the right title.

## [0.9.9] - 2026-05-14

### Added
- Users — each member has a full sheet: identity, access, security, activity, trophies, notes and history.
- Users — everyone's rights are set one by one: chat, requests, issues, lists.
- Users — an access can have an end date, extended in one click. The account deactivates itself on that day.
- Users — Emby accounts can be imported, and others created by hand. A deleted member can be restored.
- Users — an administrator can send a message to a member and export all their data.
- Requests — the page is redesigned, with a search, filters and actions on several requests at once.
- Requests — available requests can leave the list by themselves after a few days.
- News — news can be published on the portal, with a start and an end date.
- Maintenance — the portal can be closed to members, with a custom message.
- Privacy — members can read the privacy policy, download their data and ask for their account to be deleted. This is off at first.
- Backups — a backup holds the database and the key needed to read it. A guide explains how to restore it.
- Security — sign-ins, tokens and exchanges with outside services are better protected. Passwords are no longer written in the logs.
- Alerts — a message can be sent when a serious incident happens: database, scheduler or backup.
- Media Manager — files can be selected by drawing a frame with the mouse.
- Media Manager — the TMDB search accepts a year, to tell a movie from its remake.
- Watchlist — each available episode shows its audio languages.
- Accessibility — MediaKeeper works better with a keyboard and a screen reader, and respects the "Reduce motion" setting.
- Debug tools — every trophy can be checked again, and one can be taken back from everybody.
- About — a new page presents MediaKeeper, its tools and its licenses.

### Changed
- Portal — issues and lists are now moderated directly on the portal.

### Fixed
- XP — a long pause or a trailer earned XP. Only the time really watched counts.
- Statistics — a restart created false plays of more than 24 hours. It no longer does.
- Users — emptying a field, such as the first name, did not erase it. It is erased.
- Users — deleting a member also erased their messages. They stay, without the name.
- Discord notifications — a whole series, a season or an episode added now has its own message.
- Notifications — a long message was cut off. It is shown in full.
- Watchlist — one series could appear twice among the missing ones. It appears once.
- Scheduler — running a task at once showed an error for some of them. They run.
- Trophies — "Ultimate Marathoner": a problem that affected earning it has been fixed.
- Updates — a database update could fail without saying so. It goes to the end, or stops cleanly.
- Application — the icon looked wrong on Android. It is redrawn.
- Dashboard — texts and figures ran off their cards in a small window. They fit.

## [0.9.8] - 2026-04-28

### Added
- Issues — a member can report an issue about a movie, a series, an episode or something else, and discuss it with an administrator.
- Requests — a new page manages requests, with filters, sorting and weekly statistics.
- Security — a new tab shows sign-ins and allows blocking a name or an address. Five wrong passwords block by themselves.
- Security — the Emby, TMDB and OpenSubtitles keys are encrypted.
- Settings — an administrator can change their password.
- Lists — the public lists of members can be moderated.
- Dashboard — new cards show the requests to handle and the next events of the portal.
- Phone — the administration works on a small screen, with a navigation bar at the bottom.
- Media Manager — when moving a file, MediaKeeper suggests the right folder, or creating one.
- Media Manager — the words to remove from a file name before looking for its title are adjustable.

### Changed
- Media Manager — the windows for moving, organizing and renaming are redesigned, larger and clearer.
- Side menu — each module shows its pages directly in the menu.
- Notifications — opening the bell marks everything as read.
- Discord notifications — several episodes of one season arrive in a single message.
- Page addresses — they changed: browser bookmarks have to be made again.

### Fixed
- Discord notifications — the summary, the year or the poster was often missing. MediaKeeper now waits until Emby has them.
- Discord notifications — a delay set in seconds was counted in minutes. It is respected.
- Media Manager — a rename failed if the list was out of date, or if the title ended with "…". Both are fixed.
- Media Manager — the frame selection took the wrong files after scrolling. It takes the right ones.
- Requests — a title that reached Emby took a long time to become available. It takes less than a minute.
- Phone — titles and buttons were cut off on the dashboard, the watchlist, the statistics and the requests. They fit the screen.
- Statistics — some words and durations stayed in English in the French interface. They are translated.

### Removed
- Themes — the light and colored themes are removed for now. Only the dark theme remains.

## [0.9.7] - 2026-04-17

### Added
- Member profile — everyone chooses their favorite genres and gets suggestions to their taste.
- Member profile — new cards show the longest marathon, the record month and the favorite hours.
- Trophies — seven "Master" trophies and four mythic ones give an animated effect around the picture.
- Trophies — a member can pin five on their profile and choose the title they wear.
- Setup guide — folders are chosen by browsing, without typing their path.
- Requests — a message tells how many requests are left in the month. Administrators have no limit.

### Changed
- Leaderboard — it shows the first 15 of the month, with arrows for places gained or lost.
- Dashboard — the monthly leaderboard replaces the list of the most active members.
- Requests — voting is removed: a title can only be requested once.

### Fixed
- Requests — the "Request" button of a title page did not open the request window. It does.
- Requests — a requested title did not show it at once. It does.
- Continue watching — each episode of a series took a place. A series now appears only once.
- Member profile — hiding adult content and the chosen title were not saved. They are.
- Watchlist — an episode ignored by the administrator was still offered for request. It no longer is.

## [0.9.6] - 2026-04-14

### Added
- Trophies — members can earn more than 150, and 29 secret trophies on top.
- Levels — watching titles earns XP and raises the level, up to 50.
- Trophies — some give a title, shown beside the name in the leaderboard.
- Member profile — it also shows the sign-up date, the favorite day and the most rewatched titles.

### Fixed
- Statistics — the total watch time stayed at 0. It is right.
- Secret trophies — some never unlocked. They do.

## [0.9.5] - 2026-04-13

### Added
- Member profile — the page is redesigned, with the favorite genres, the favorite day and the trophies.
- Ranks — each member has a rank, from bronze to legendary, visible on their profile.
- Leaderboard — it shows the picture and the title of each member.

### Changed
- Leaderboard — it counts the XP earned in the month, no longer the number of plays.

## [0.9.4] - 2026-04-05

### Added
- Subtitles — the module is redesigned: the library can be browsed, with the subtitles of each movie and each episode.
- Subtitles — they are searched and downloaded from OpenSubtitles, one by one or for several titles at once.
- Subtitles — they can download by themselves for each new title.
- Subtitles — an audio track or subtitles can be removed from a file.
- Subtitles — a tool fixes subtitles that are out of step or have broken accents.
- Subtitles — 28 languages are recognized, including Arabic, Chinese, Japanese and Hindi.

### Changed
- Language — the whole interface is translated into French and English.

### Fixed
- Subtitles — subtitles in the form of pictures were not counted. They are.
- Subtitles — the window of a movie no longer opened. It does.
- Statistics — the tab reloaded endlessly. It loads once.

## [0.9.3] - 2026-04-02

### Added
- Media Manager — tabs are created freely, and their folder is chosen by browsing.
- Media Manager — right-click, frame selection and the Backspace key to go up a folder work in the list.
- Media Manager — an extraction can be undone from the history.
- Health — files can be filtered by type.

### Changed
- Media Manager — cleaning names also removes what is in brackets or parentheses.
- Dashboard — the next releases keep the episodes of the last two days.

### Fixed
- Watchlist — followed movies and series did not appear in the calendar. They do.
- Dates — hours were shifted by two hours. They are right.
- Health — the filters disappeared when nothing matched. They stay shown.
- Scheduler — tasks an hour or more apart started at an unpredictable time. They start from midnight.

## [0.9.2] - 2026-03-31

### Added
- Statistics — several activity lines can be deleted at once.

### Changed
- Interface — the genre chart and the export buttons of the watchlist are larger.

### Fixed
- Dashboard — the duplicates card also counted ignored ones. It no longer does.
- Statistics — excluded titles still counted in the statistics of members. They no longer do.
- Statistics — a member's sheet opened under the menu. It opens in front.

## [0.9.1] - 2026-03-29

### Added
- Health — a new page finds files in an old format, of poor quality or without subtitles, and gives the library a score.
- Subtitles — a new page allows searching and downloading them from OpenSubtitles.
- Changelog — a page presents what is new in each version.
- Discord notifications — they exist in French and in English.
- Statistics — the number of days shown in the charts is adjustable.

### Changed
- Dates — they are shown in the time zone of the browser.

### Fixed
- Dashboard — the next releases and the watchlist counter were slow to appear. They are there on opening.
- Discord notifications — the test message was of the wrong kind, and the posters disappeared afterwards. Both are fixed.
- Statistics — the activity chart ignored the chosen number of days. It follows it.

## [0.9.0] - 2026-03-15

### Added
- Backups — the whole configuration can be backed up, downloaded and restored.
- Backups — they can be made by themselves, at the chosen time.

### Changed
- Setup guide — it is completely redesigned.

## [0.8.0] - 2026-03-01

### Added
- Scheduler — every automatic task is managed from the settings.
- Setup guide — it leads step by step through the first configuration.

## [0.7.0] - 2026-02-15

### Added
- Appearance — eleven themes to choose from, with adjustable corners and wallpaper.
- Settings — they are arranged in tabs.

## [0.6.0] - 2026-02-10

### Added
- Language — MediaKeeper exists in French and in English. It takes the language of the browser, which can be changed at the top of the screen.

## [0.5.0] - 2026-02-01

### Added
- MediaKeeper — first version: dashboard, statistics, duplicates, logs, watchlist, notifications and settings.
- Dashboard — it shows what is playing and six cards to arrange freely.
