# Portal Changelog

<!--
Changelog for users of the Portal viewer (public surface).
Do not mention strictly admin / backoffice changes here — those go in
CHANGELOG_EN.md. A change that touches both surfaces must appear in both
files.

[Unreleased] section: accumulate viewer-visible changes here over time.
When ready to ship, rename `[Unreleased]` to `[x.y.z] - YYYY-MM-DD`
and update PORTAL_VERSION in backend/api/portal_changelog.py.
This section intentionally has no date so it is not shown to users.
-->

## [Unreleased]

### Added
- What's new today? — a thumb now lets members react to a news item, and the arrow on its left opens five other smileys: one each, to change or take back. Members see the numbers, the administrators see the names too.
- News and polls — a news item that was over could not be read again. A new page in the avatar menu keeps them, with the poll results the members were already shown, without the names.

### Changed
- What's new today? — the line breaks of a news item or of an XP boost could vanish. Each text now shows as it was written, and a news item can have headings, colors and lists.
- Trophies — the details of "Explorer" said how many libraries were left, but not which ones. They are now named, and the details say since when the plays count, as for the other trophies of the kind.
- Sign-in — the wiki icon now opens the GitHub wiki.
- Error messages — when an error comes from the server, some of the messages now carry a short reference. Giving it to the administrator lets them find what happened.

### Fixed
- Trophies — "Explorer" also asked for the libraries closed to the member in Emby, and could then never be earned. Only those the member can open now count.
- What's new today? — in the compact view, a long news item could be cut without "Read more" in some browsers. The button is now always there.
- What's new today? — a news item that was over or deleted could still show for an hour. It is now gone the next time the window opens.
- What's new today? — opened by a notification, the window could leave the "New" mark on a news item that was read. The mark now goes when it closes, as usual.
- Posters — with a keyboard, the page of a title did not open and the buttons stayed invisible. Enter now opens the page, and a white outline shows which poster is selected.
- Notifications — with a keyboard, after "Load more", the Tab key left the window. It now goes to the first notification added.
- Home — the same title could come up twice in the banner. It is now there once.
- Chat — when two members opened the portal at the same moment for the very first time, the chat stopped answering everybody. This no longer happens, and a chat already in that state works again.
- Chat — on a large installation, a lively conversation could slow the whole portal down. It no longer does.
- Home — the "Top 20" row could take more than a minute to come when TMDB did not answer, and stay without the length of its titles after a restart. It now comes in a few seconds, and its list is prepared once for everybody.
- Notifications — a request, an issue or an event handled twice at the same moment notified twice, or of two opposite things. Only one decision now counts.
- Movie nights — the last seat could be given to several members who took it together. The others now read that it is full.
- Posters — when the service that provides them answered with an error, a poster could stay missing for a week. It is now asked for again on the next visit.

## [1.0.0-rc.12] - 2026-12-31

### Added
- Trophies — the counter of some trophies, such as "Globe-Trotter", did not say what already counted. A click on them now shows the languages, genres, decades or libraries counted, and how many are left.

### Changed
- What's new — every line has been rewritten to be easier to understand.

### Fixed
- Application — on a phone, it could open on a white screen after an update. It now always shows the latest version.
- Availability — a missing series could show "Partially available", with a button that opened an unrelated movie. A movie and a series with the same catalog number are no longer confused.
- Requests — once a movie was requested, the series with the same catalog number seemed to be as well, and could no longer be requested. Each now has its own status.
- Year in review — it showed the original language of the movies, not the language heard. The languages heard will show from the 2027 review on.
- Notifications — turning them on could fail without a word. The screen shows what is going on and explains what failed.
- Notifications — two quick presses on "Turn on" registered the same device twice. It is registered once.
- Requests — a request for more than 14 seasons only showed 14 of them. They are now all there, in order.
- Title page — without a poster, the text of the banner was squeezed into a narrow column. It now takes the full width.
- Profiles and leaderboard — when the server did not answer, a profile seemed not to exist and the leaderboard to be empty. A failure now says so, with a button to try again.

## [1.0.0-rc.11] - 2026-12-28

### Added
- Notifications — MediaKeeper now sends them even when the portal is closed, on a phone or a computer, if notifications are turned on in Settings › Notifications.
- Notifications — each member chooses what to be told about: requests, lists, followed series, trophies, movie nights, polls, account security.
- Notifications — "Do not disturb" silences them at chosen hours. They can also come as a single summary a day.
- Notifications — on a locked screen, the title of a public movie night or of adult content never appears.
- Notifications — they stop on a device after signing out, and start again at the next sign-in.
- Series page — the "Follow" button tells when new episodes reach the library.
- Page of an upcoming movie — a reminder can be set for the release day, followed by another notification when the movie reaches the library.
- Lists and calendar — followed series and release reminders are found there.
- Year in review — the year told in animated scenes: days, months, favorites, records and rival. Each member alone sees their own, from the avatar menu.
- Polls — answers are given in "Today's digest", with the votes shown live. A poll open to everyone earns 100 XP.
- Polls — what others will see is announced before answering. In an anonymous poll, nobody sees the names.
- First sign-in — a step-by-step guide helps choose the username, the profile and the notifications, and shows the portal around.
- Install the app — the avatar menu offers to install MediaKeeper as an application.
- Trophies — a "Trophy unlocked!" window announces each trophy earned, on any page.
- Trophies — "Model Citizen" rewards answers to the polls open to everyone.
- My profile — the continue watching row shows where each title stopped, and at which episode.
- My lists — a collaborative list tells who added each title. Its owner can remove a participant, and anyone can leave it.
- Sign-in — the "Remember me" box keeps the session open for 90 days after the last visit. Before, it closed after an hour.
- Adult content — an adult title can be reported from its page. The administrator checks it, then the person is told of the decision.
- Today's digest — an XP boost under way shows there, with its end date and what it applies to.
- Help — three new articles explain lists, followed series and polls. The articles also exist in English.

### Changed
- Sign-in — everyone has to sign in again once after this update.
- Watch XP — a title watched in full earns 20 XP per hour. Before, a movie gave 10 XP and an episode 3, whatever their length.
- Daily XP — the first visit of the day earns 10 XP instead of 2, even without signing in again.
- Days in a row — a day counts from 5 minutes watched. Music, audiobooks and live TV do not count.
- Days in a row — a day when the server was down no longer resets the counter.
- Trophies — a title has to be watched in full to count. Before, starting it was enough.
- Trophies — a title removed from the library still counts for those who watched it.
- Trophies — the administrator can run a recalculation that reads the whole history again. Trophies, their dates and levels may then change.
- Secret trophies — they all showed as "???". Their name and icon are now visible, but not how to earn them.
- "Time Traveler" trophy — it counted years, and a few movies from neighboring years were enough. It now takes really different decades.
- Language trophies — "Globe-Trotter" counts the language heard, "World Palette" the original language of the titles, and "Polyglot" the subtitles shown.
- "Completionist" trophy — every season of a series has to be watched in full. It is earned two weeks after the last episode came out or was added, and is kept if the series is deleted.
- "Season Binge" trophy — a whole season has to be watched in 24 hours, 3 episodes at least, with the same two-week wait.
- Trophies — some tiers change: 100 days instead of 50 for "Marathoner", 150 trophies instead of 200 for "Collector". The update takes no earned tier back.
- "Organizer" trophy — only movie nights that really took place, and that somebody attended, count.
- "Genre Master" trophy — it takes a hundred different titles of one genre. Watching the same title again no longer counts.
- "Chatty" trophy — a deleted message no longer counts.
- Usernames — a username that imitates "Administrator" or another member's is refused. An old one that is no longer allowed has to be changed at the next visit.
- Usernames — the screen warns when the chosen username is also the sign-in name, since everyone will see it.
- Today's digest — the window is redesigned: news first, then the member's figures and what is new. A compact version exists too.
- Button at the bottom right — the "+" becomes the MediaKeeper logo, and its menu names each choice: chat, surprise, movie night.
- Requests — a request allowance worked out automatically now depends on visits, no longer on sign-ins.
- Sign-out — it only closes the device in use. The other devices stay signed in.
- Maintenance — the waiting page opens by itself, then the portal comes back by itself.
- Movie nights — one can be planned two years ahead at most.
- What's new — the page is redesigned, with topics, a search and one version at a time.
- Visual identity — MediaKeeper has a new logo, a new banner and new icons.

### Fixed
- Home — the page jumped while it was loading. Each row now keeps its place.
- Home — everything loaded again on each return. Rows already seen show at once, then update.
- Home — during a trailer, the large banner could go back to the first title. It stays on the chosen one.
- Home — "Oscars & awards" showed Christmas movies. The row now shows the best rated movies.
- Home — the streaming platforms were always those of France. They are those of the server's country.
- Surprise — documentaries were mixed with movies and series. They have their own choice, like animated movies.
- Trailers — a video refused by YouTube blocked the player. The next one starts by itself, and a message tells when none works.
- Titles and summaries — a French member could read them in English, depending on the language of Emby. Everyone reads them in their own language.
- Title page — the age rating and the streaming services were always those of France. They follow the server's country.
- Title page — release dates showed one day too early in America. They are right everywhere.
- Title page — some details were badly written, like "2h8" for 2 h 08. They are fixed.
- Adult content — hiding it let through titles the catalog does not flag. They are hidden everywhere, lists included, and can no longer be requested.
- Requests — on a very large library, a title already there could be said to be missing. The whole library is now read.
- Requests — "Requested by" showed the sign-in name. It shows the username, and nothing at all for a private profile.
- My lists — a list made public did not appear among the public lists. It does.
- My lists — a "Collaborative" list refused titles from other members. Anyone can add some, and remove their own.
- My lists — a list made private again stayed with those who took part in it. It disappears from their lists.
- Genre trophies — series did not count. They do, in the genres of the profile too.
- Trophies — on a shared Emby account, each member could earn from what the other watched. Each now earns only from their own plays.
- Trophies — reaching 100% was impossible. Trophies that cannot be earned, such as those for series when the library has none, are no longer asked for.
- Trophies — "Master of Specials" and "Master of Profile" were impossible to earn. They can be earned.
- Secret trophies — "Trick or Treat", "Christmas Spirit", "Valentine" and "Easter" were impossible to earn: a problem that affected earning them has been fixed.
- Secret trophies — some thirty others could be earned or missed by mistake: a problem that affected earning them has been fixed.
- "Photogenic" trophy — it could unlock by itself when the Emby account already had a picture. A picture has to be uploaded.
- All trophies — the categories stayed in English in the French portal. They are translated, and the list works with the keyboard.
- Days in a row — a movie finished after midnight did not count for the new day. It does.
- Days in a row — starting a very long movie then switching the device off at once could validate the day. It no longer does.
- Levels — under 100 XP, some screens showed level 0. It is level 1 everywhere.
- XP bar — the profile and "Today's digest" did not show the same figures. Both count from the start of the level.
- My profile — a series could show the poster of another, and "Most rewatched" forgot series. Both are fixed.
- My profile — in the recent watches, two titles of the same name made only one. Each has its own card.
- My profile — the days of the week stayed in French. They follow the chosen language, like the numbers.
- Settings — on a phone, the "Save" button was partly hidden. It is visible, and only appears when there is something to save.
- Settings — a refused picture showed a general message. The screen tells whether it is too large or in the wrong format.
- Usernames — two members could bear the same username if one had an accented capital. A username already taken is always refused.
- Usernames — a refused username did not say why. The reason is shown.
- Movie nights — a removed guest landed on a blank page. A message explains what is going on.
- Movie nights — after six hours, the "Next movie" button of a marathon did nothing any more. The room stays open six hours per movie.
- Movie nights — somebody entering the room could take fifteen seconds to appear on their seat. It takes three.
- Movie nights — a public one that had started disappeared from the calendar. It stays there, and can still be joined.
- Movie nights — a full one could accept one person too many. It refuses them, and tells them when a seat frees up.
- Chat — writing "<3" made the rest of the message disappear. The whole text is kept.
- Chat — reporting a moderator told that same moderator. The alert goes to the other members of the team.
- Issues and events — when one had been deleted, its page stayed stuck on "Loading". A message says so.
- Sign-in — with an account disabled in Emby, the screen said the credentials were wrong. It says the account may be disabled, and whom to contact.
- Sign-in — the browser did not fill in the saved name and password. It does.
- Sign-out — on a shared device, the next person could see the recent searches or the counters of the previous one. Everyone only sees their own.
- Help — some articles described rules or buttons that do not exist. Fourteen articles are rewritten.
- Help — titles and icons in dark purple could hardly be read. They are lighter.
- Personal data — the download failed when the sign-in name was written in Russian or Japanese. It works.
- Windows — pressing Escape to cancel a confirmation also closed the window behind it. Only the confirmation closes.
- Windows — the page could be read through the bell, the calendar or the chat. The background is blurred again.
- Reduce motion — some carousels and trophies moved despite this setting of the device. They no longer do.
- "Copy" buttons — on an address without https, they copied nothing and did not say so. They copy, or announce the failure.
- Slow Emby or TMDB — a page waiting for their answer made everyone wait. The other pages answer normally.

### Removed
- What's new after an update — this window is gone. New features are announced in "Today's digest".

## [1.0.0-rc.10] - 2026-11-11

### Added
- Leaderboard — it can be shown for today, the week, the month or all time, on My profile too.
- Monthly leaderboard — each row shows the player's level and the trophies earned in the month.

### Changed
- Monthly leaderboard — only activity counts: plays, sign-ins and requests. The XP of trophies is no longer part of it.
- Leaderboard — the page is simpler, and a link leads to one's own row.
- "Competitor" trophy — it is earned once the month is over, with at least two players.
- "Regular" trophy — the longest run of days counts, no longer only the current one.
- "Faithful" trophy — a problem that affected earning it has been fixed.
- XP and trophies — they are earned from the first play on Emby, even before coming to the portal.
- Time — the leaderboard, the trophies and the profile follow the time zone of the server.
- Private profile — others see a page saying the profile is private, without username or picture.

### Fixed
- Watch time — interrupted plays counted. Only the time really watched counts.
- Sign-in — each name has three real tries, reset after a successful sign-in. The screen tells how long to wait.
- Leaderboard — a private profile still appeared there. It no longer does.
- My profile — plays were found by username, and could mix with another member's. They follow the Emby account.
- XP — some could be lost when two gains came at the same time. It is always counted.
- My lists — their order changed by itself, and creating a list sometimes showed an error for no reason. Both are fixed.
- Movie nights — the number of seats left was not shown. It is.
- First sign-in — several windows opened one after the other once the username was chosen. This is no longer the case.
- Personal data — the file to download also holds the sign-ins and the account details.
- Account deletion — the window now tells what is kept after the deletion.
- Phone and tablet — the leaderboard and the top bar ran off the screen. They fit.

## [1.0.0-rc.9] - 2026-10-23

### Added
- Home — a play button appears on the large banners when the title is already in Emby.
- Notifications — when a request is refused, the bell says so, with the reason.

### Changed
- Phone — the lists page is more compact.

### Fixed
- Home — the large banner offered "Request" for a title already in Emby. It no longer does.
- My profile — pauses inflated the watch time. It is now realistic.
- Requests — a request turns to "Available" by itself as soon as the title arrives.
- Requests — a missing season, a refused title or one that is no longer in Emby can be requested again.
- Requests — a failed request showed a technical code. It is now a clear sentence.
- Issues — if sending fails, the text is kept and a message explains why.
- My lists — a double click could create the same list twice. Only one is created.
- Chat — messages were lost with several tabs or devices. They arrive everywhere.
- Chat — the number of unread messages was wrong. It only counts those that were not seen.
- "Ambassador" trophy — it counts every request that became available, archived ones included.
- Confirmations — a double click or the Enter key could confirm by accident. This is no longer possible.
- Phone — the page zoomed by itself when a menu opened. It no longer moves.

## [1.0.0-rc.8] - 2026-10-11

### Fixed
- Interface — some lists, calendars and scroll bars stayed white. Everything follows the dark theme.
- Credits — the page showed a wrong version. It shows the right one.

## [1.0.0-rc.7] - 2026-07-07

### Added
- Report — the avatar menu allows reporting a bug or suggesting an idea, if the administrator permits it.

## [1.0.0-rc.6] - 2026-06-30

### Changed
- Usernames — a member without a username appears under a random one, built from an animal and a color. Before, their Emby name was visible.
- Usernames — the first sign-in window offers this username, to keep or to change.

## [1.0.0-rc.5] - 2026-06-30

### Added
- Posters — the length and the rating of the title show when the mouse passes over. On a phone, the title and the rating are written below.
- Language — "Default" follows the language chosen by the administrator.
- Long lists — issues, lists and notifications are read page by page, or with a button that loads more.
- Support — a heart at the top of the screen opens the donation link of the server, if there is one.

### Changed
- Notifications — those older than six months are deleted by themselves.
- Notifications — they are marked as read when the bell closes, not when it opens.
- Today's digest — new titles stay shown until the next visit.
- Avatars — at level 50, the ring becomes an animated rainbow.
- Adult content — the setting that hides it is now in the preferences, under the genres.

### Fixed
- Language — many titles, summaries and dates stayed in English or in the language of the browser. They follow the chosen language.
- Adult content — the setting that hides it did not work everywhere. It applies to lists, search and suggestions.
- Requests — an adult title can only be requested if the administrator allows it.
- Requests — requesting a movie in one click showed nothing. A message tells whether it is accepted or refused.
- Home — a title already requested now shows as pending on the large banner.
- Continue watching — the row only shows titles in progress.
- Privacy — a private profile could be invited to a movie night, and a sign-in name appeared in the history of lists. Both are fixed.
- Cinema room — changing tabs made people lose their seat. The seat is kept.
- Cinema room — the last to arrive did not appear without reloading the page. They do.
- Cinema room — the countdown and the introduction were not in step. They are.
- Trailers — if a video is blocked in a country, a button offers another.
- Maintenance — part of the portal could still be reached. Only the waiting page is shown.
- Avatars — the picture chosen by a member did not show everywhere. It does.
- Today's digest — at the highest level, a level 51 was shown. It is gone.
- Network errors — an empty list was shown when the server did not answer. A message tells what is going on.

## [1.0.0-rc.4] - 2026-05-30

### Changed
- Avatars — a colored ring shows everyone's level, from bronze to legendary.

### Fixed
- Posters — some stayed empty on first loading. They all load.
- Posters — the availability mark blinked, or was missing while scrolling fast. It stays shown.
- Events — the scrolling banner becomes still if the device reduces motion.

## [1.0.0-rc.3] - 2026-05-22

## [1.0.0-rc.2] - 2026-05-22

## [1.0.0-rc.1] - 2026-05-21

### Added
- Cinema room — it works on a phone, with everyone's avatar.
- Cinema room — the progress of each participant is visible, and a label marks those who are behind.
- Cinema room — a seat frees up as soon as somebody leaves.
- Movie nights — the number of seats is chosen when creating one.

### Changed
- Home — the large banner shows a new picture every 10 seconds. The trailer now only starts on demand.
- Posters — they look the same everywhere. On a phone, a tap opens the title page directly.
- Today's digest — the window opens only once a day.
- Title page — it shows more information on a phone.

### Fixed
- Search — it asks the online catalog directly, for posters that are always up to date.
- Requests — when a request fails, the message says why: limit reached, already requested or blocked title.
- Title page — the original language was that of the first track of the file. It is the real one, and its name is translated.
- Preferences — changing the language did not change the summaries and trailers already shown. They load again.
- Preferences — the "Save" button disappeared after a change. It stays visible.
- Home — a burst of "Too many attempts" messages appeared while loading. It is gone.
- Movie nights — one that was over could still be accepted. It is closed.
- Cinema room — its address opened without an invitation. It is for guests only.
- Usernames — as long as no username is chosen, the window comes back at each sign-in.

## [0.3.0] - 2026-05-14

### Added
- Profiles — each member has a public page with their genres and trophies. A button shows one's own as others see it.
- Usernames — the username is chosen at the first sign-in, and can change every six months.
- Avatars — everyone can upload their own picture.
- Settings — a new page gathers identity, appearance, preferences, visibility and account.
- Help — the avatar menu opens a help center of 15 articles, with a search.
- Search — suggestions show while typing, along with recent searches.
- Issues — a report can be about a movie, a series, a season or one precise episode.
- Issues — one without an answer closes by itself after 7 days.
- Chat — it keeps the number of unread messages, and a message can be reported.
- Cinema room — in a marathon, the next movie opens when the current one is almost over.
- Trophies — fourteen new trophies, and two families for those who create lists.
- Sign-in — the portal has its own sign-in page.
- Credits — a page presents the services MediaKeeper uses.
- Accessibility — a keyboard shortcut leads straight to the content.

### Changed
- Leaderboard — the page is redesigned, with a podium and the first 100.
- Profiles — pages and trophies move less and load faster on a phone.
- Phone — the top bar is lighter. The calendar, the lists and the administration are in the avatar menu.
- Notifications — opening the bell marks everything as read.
- My lists — participants appear under their username, no longer under their sign-in name.
- Requests — a request that became available leaves the list after a delay chosen by the administrator.
- Trophies — they earn less XP, for a steadier progress. The XP already earned has been adjusted.
- Page addresses — they changed: browser bookmarks have to be made again.

### Fixed
- Home — a black screen showed when the trailer did not start. A picture takes its place.
- Requests — a request turns to "Available" as soon as the title arrives, and the person is told.
- Trophies — some unlocked late. They unlock right after a message, a request or an event.
- Trophies — the announcement of a trophy came back each time the page was reloaded. It only shows once.
- Trophies — the percentage counted trophies that could not be earned. It only counts the others.
- Popular titles — a series counted as many times as its episodes. It counts once per person.
- Availability — a complete series could show as partly available. It shows as complete.
- Surprise — quick clicks showed an error. They no longer do.
- Chat — it works from the first time it is opened, with nothing to prepare.
- Private profile — opening it from the leaderboard showed an error. A page explains that the profile is private.
- Events — clicking beside the creation window closed it. It stays open.
- Search — the posters of the results did not show. They do.
- Phone — some texts and windows were cut off. They fit the screen.

## [0.2.0] - 2026-04-20

### Added
- Today's digest — a daily summary shows new titles, events, the leaderboard and the next trophy to earn.
- My lists — lists of movies and series can be created, private, public or shared, and downloaded.
- Title page — it is redesigned: cast, reviews, extras, streaming platforms and similar titles.
- People and sagas — a click on a name or a saga shows all their movies.
- Requests — the reason for a refusal is shown.
- Posters — a button adds the title to a list.

### Changed
- Home — each row shows as soon as it is ready, without waiting for the others.
- Posters — the state of a request is written across the poster, in clearer colors.
- Requests — a request deleted by the administrator can be made again at once.

### Fixed
- My profile — "My lists" stayed empty. The lists are shown.
- Title page — the trailer or the summary was missing when it did not exist in French. The English version is shown.
- Home — a refused title showed "Request" again. It shows that it was refused and offers to request it again.
- Posters — the status labels were empty or ran over. They can be read.
- My lists — a title was sometimes only a number. Its poster, name and year are shown.

## [0.1.0] - 2026-04-18

### Added
- Requests — a refused title can be requested again. The poster tells how many times it was requested.
- What's new — the portal has its own window for new features.

### Fixed
- Requests — a change in the state of a request shows at once, on every page.
- Availability — a title added to Emby appears in less than a minute, without reloading the page.
- Requests — quick clicks could distort the number of requests and the XP. This is no longer possible.
- My profile — the page ran off the screen on a phone. It fits.
