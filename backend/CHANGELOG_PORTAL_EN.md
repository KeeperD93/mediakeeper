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

### Fixed
- Installed app — on a phone, it could open on a white screen after an update. It now always shows the latest version.
- Availability — a missing series could show "Partially available", with a button that opened an unrelated movie. A movie and a series with the same catalog number are no longer confused.
- Notifications — turning them on shows it is on its way, and tells what failed.
- Year in review — it showed the original language of the movies, not the one you listen in. Your real languages will show from the 2027 review on.
- Notifications — pressing "Turn on" twice no longer adds the same device twice.

## [1.0.0-rc.11] - 2026-12-28

### Added
- Notifications — trophies, levels, XP boosts, the month's ranking, your year in review on January 1; a run of days at stake, to turn on.
- Trophies — "Trophy unlocked!" shows on every page, one tap opens the trophy; turned off along with the bell.
- Notifications — library arrivals: a requested season, your lists, followed series, awaited movies; your genres, to turn on.
- Notifications — movie night: a reminder 15 minutes before, on your phone too.
- Notifications — another member adds a title to one of your "Collaborative" lists.
- Notifications — your account: new device, refused sign-ins, password, username, end of access.
- Notifications — the server: maintenance, a news item coming out, a new portal version, polls.
- Polls — answer in "Today's digest", see the votes as they come, earn 100 XP when open to everyone.
- Polls — before you answer, you know what the others will see; anonymous, nobody sees your name.
- Trophies — "Model Citizen": answer the polls open to everyone.
- Notifications — someone writes your username in the chat; one of your reports was handled.
- Help — starter articles also in English.
- Help — three new articles: create and share a list; follow a series, wait for a movie; answer a poll.
- First sign-in — step-by-step guide (username, profile, progress, notifications, animated help).
- Today's digest — running XP boosts: multiplier, end, actions and libraries that count.
- Install the app — offered by the first sign-in guide and the avatar menu.
- Settings — Notifications tab: turn them on per device, send a test, list the devices.
- Notifications — choose what notifies you, in Settings or at your first sign-in.
- Notifications — signing out stops them on that device; they resume there when you sign back in.
- Notifications — another account signs in on the device: those of the one before stop there.
- Notifications — all of them on your phone too, portal closed, except a copy of one of your lists.
- Notifications — locked screen: never the title of a public movie night nor an adult title.
- Notifications — coming one after the other, they reach your phone as one.
- Notifications — "Do not disturb" and "One summary a day", to set in Settings.
- Personal data — the export includes your notification choices, your followed or finished series, your poll answers.
- My profile — "Continue watching": progress and the episode being resumed on each card.
- My profile — "Year in review": your year in animated scenes (days, months, favorites, records, rival), for your eyes only.
- Year in review — a card on My profile in December and January, then always in your avatar menu.
- Settings — Identity: the page says the photo is saved as soon as it is chosen.
- Series page — "Follow": told once when several episodes land together.
- Page of a movie to come — "Tell me when it's out", then when it lands in the library.
- Lists and Calendar — your followed series and your release reminders, with their poster.
- Title page — "Report as adult": the administrator reviews it before it is hidden, then you are told.
- Sign-in — "Remember me", ticked by default, keeps you signed in for 90 days after your last visit.

### Changed
- Branding — new logo and banner, app icons redone.
- Branding — the "MediaKeeper" wordmark takes the banner's two colours.
- "+" button — replaced by the MediaKeeper logo, smaller; its menu names each choice.
- First sign-in — what's new is introduced, a bubble on this button at the end, two more animated guides (following, movie night).
- Help — Notifications (choices, hours, devices, iPhone) and Events (reminder) articles brought up to date.
- Help and leaderboard — they speak of your visits, no longer of your sign-ins.
- Watch XP — 20 XP per hour of a title watched to the end, instead of 10 a movie and 3 an episode.
- XP of the day — 10 XP instead of 2, at your first visit of the day, without signing in again.
- Days in a row and Regular — from 5 min watched; music, audiobooks and live TV left out.
- Live TV — does not count toward watch time, XP or day streaks.
- Days in a row — the days the server was down no longer break the run.
- Secret trophies — name and icon shown, description and progress hidden until unlocked.
- Today's digest — redesigned: news first, sorted by type, compact view, expiry notice, "For you", new version.
- Usernames — reserved words, look-alikes, mixed alphabets and shapes of a provisional username refused, 3 characters (2 in Chinese or Korean).
- Usernames — "MediaKeeper", "Modérateur", "Modératrice", "Moderator", "Support" and "Staff" can no longer be picked.
- Usernames — a warning if the username typed is your sign-in name: every member will see it.
- Organizer trophy — only counts evenings that happened with someone attending.
- Trophies — watching means watching to the end: starting a title is no longer enough.
- Trophies — episodes also count for decades.
- Trophies — a title removed from the library still counts.
- "Time Traveler" trophy — real decades, no longer neighbouring years.
- "World Palette" trophy — counts the original languages of the works.
- "Polyglot" trophy — only subtitles shown since this update; your tiers stay.
- "Globe-Trotter" trophy — an earlier play counts when the title, still there, is a single file in a single language.
- "Explorer" trophy — only movie and series libraries, renamed or not.
- "Marathoner" trophy — an evening past midnight counts on both days; last tier at 100 days instead of 50.
- "Chatty" trophy — a deleted message no longer counts.
- "Completionist" trophy — every season of a series, watched to the end, two weeks after its last episode.
- "Season Binge" trophy — every episode of a season (at least 3) within 24 hours, after the same two weeks.
- "Completionist" and "Season Binge" trophies — on hold for two weeks after the update, then a week for each new series library; updating takes no tier back.
- "Completionist" and "Season Binge" trophies — what you finished counts for good, even removed or followed by one more season.
- "Completionist" and "Season Binge" trophies — they find a series removed before the update again when its episodes confirm it.
- "Collector" trophy — last tier at 150 trophies instead of 200: there are not that many.
- "Requester" and "Ambassador" trophies — higher tiers, up to 500 requests; updating takes none back.
- "Weekend Warrior" trophy — 10, 20 then 30 titles finished in the same weekend.
- "Genre Master" trophy — a hundred different titles of one genre: watching the same one again no longer counts.
- Trophies and XP — a recalculation reads your whole history again: trophies, dates and level can change.
- Requesting a title — adult content, when allowed: only if you do not hide it.
- Sign-in — you sign in once more after this update.
- Requesting a title — an automatic quota counts the days you visit, even without signing in again.
- Movie nights — an event can be planned up to two years ahead.
- Sign-out — closes the session of this device; your other devices stay signed in.
- Settings — Account: the page says that a password changed in Emby signs out no device.
- Maintenance — the waiting page opens by itself, then the portal comes back on its own.
- What's new — new name and new layout: topics, search, one version at a time.

### Fixed
- Language trophies — they count the language you listen to and the subtitles you turn on.
- Genre trophies — the films of an imported history count too, and a genre named in two languages is one.
- Home — the banner stays on its title for the whole trailer.
- Surprise button — documentaries and animated titles sorted right, in every language; an "Animated movie" tab.
- Surprise button — every card fits the screen, and the draw always comes from the open tab.
- My lists — the "Public" tab shows the lists made public.
- "Collaborative" lists — anyone can add titles, to those already created too; you only take out your own.
- My lists — the owner sees who added each title and can take a contributor off; anyone can leave a list.
- My lists — a title taken out leaves the screen at once, and a public list bears the username of its author.
- My lists — the comment of a list says that whoever sees it reads it, no longer "Personal note".
- "Copy" buttons — they work over http too, or say that the copy failed.
- Title page and calendar — the release date is no longer shown a day early in America.
- Hide adult content — also hides what TMDB does not flag, and what the lists hold.
- Requesting a title — an unflagged pornographic film is refused too.
- Requesting a title — on a very large library, a title already there is no longer said to be missing.
- XP of the day, monthly quota and Top 20 — days and months start at midnight, on the clock of the instance.
- Help — seven guides rewritten: requests, quotas, username, XP, ranks, leaderboard, events.
- Help — seven more articles rewritten from the screens: surprise, issues, request status, recommendations, avatar, visibility, settings.
- Help — an article the administrator edits no longer comes back as a double.
- XP bar — same percentage in today's digest and the profile.
- Notifications — bar lasts as long as the message, full message on small phones.
- Settings — checkboxes keep their full size on a phone.
- Bell — a message from the administration shows in full, no longer its title alone.
- Notifications — an issue answered and settled within a minute lets you know only once.
- Events — one that was deleted or closed no longer stays stuck on "Loading".
- Events — "Under way" shows on an event that has started; no more "Accept" button once the host removed you.
- Issues — one that was deleted no longer stays stuck on "Loading".
- Bell — from an open issue, it does lead to another one.
- Bell and calendar — on a phone, the button at the bottom right goes under them and hides nothing any more.
- Issues — dates: colons placed right in English and French.
- Help, issues and trophies — coloured buttons, icons and texts easier to read.
- Help — bullets and step numbers shown, no more text under the close button; every category in view on a phone.
- Issues — the word "ticket" gives way to "issue" on every screen.
- Today's digest — Top 3 of the month matches the leaderboard ("YOU" label).
- Today's digest — streak and open issues shown even at 0, no gap.
- Today's digest — closes at once, blurred home page behind, no more cross.
- Today's digest — scrolling stops at the end of the window.
- Today's digest — the arrows of the new titles go away when there is nothing more to see.
- Reconnection — "Reconnecting to server…" no longer shows by mistake when many pages are open.
- Carousels, scrolling and counters — instant with "Reduce motion".
- Trophies — secret pulse and unlocked effects stop with "Reduce motion".
- Pinned badges — two pins in quick succession no longer overwrite each other.
- Settings — a new photo no longer clears the news badge, the Privacy tab or unsaved text.
- Trophies — pinning one no longer hides the Privacy tab of the Settings.
- My profile — weekdays and durations in the app's language.
- My profile — "Favorite day": always 7 bars after a language change.
- My profile — watch time: playback cut off early in a title no longer counts to the end.
- My profile — "Longest marathon": movies and episodes only, and two screens at once count once.
- Genres — series count towards the profile's genres and the genre trophies.
- My profile — your genres are right whatever the language your library's titles are described in.
- My profile — a genre watched once says "1 view", no longer "1 views".
- Numbers — written in the app's language, no longer the browser's.
- Levels — level 1 everywhere from 0 XP, the bar moves right away.
- Button at the bottom right — announced by screen readers (unread messages), menu reachable by keyboard.
- Phone tab bar — full labels on small screens.
- Settings — "Save" is no longer hidden by the tabs of a phone, nor by the button at the bottom right.
- Settings — the "Save" bar only appears when there is something to save.
- Settings — Account shows the name you sign in with, no longer your username.
- Settings — on a phone, the text that scrolls no longer shows through the tabs or "Save".
- Settings — tabs all of the same size; the page no longer moves from one to the next.
- Public profile — the page keeps its width, even with next to nothing in it.
- Button at the bottom right and its chat — now stay below open windows.
- Sign-in — the browser fills in the saved username and password.
- Sign-in — animations stop with "Reduce motion".
- Sign-in — a double press no longer opens two sessions, Enter retries after a refusal.
- Sign-in — signing in while Emby is slow no longer keeps members already signed in waiting.
- Sign-in — the page is in English for a browser neither in French nor in English.
- Slow Emby or TMDB — the home, the profile and the posters no longer hold up the other pages.
- Days in a row — a device switched off at the start of an unwatched title no longer counts.
- Days in a row — a movie finished after midnight counts for the new day too.
- Report form — description counter shows its real limit (1,500), sending stops before any cut.
- Credits — the full stop follows the link directly.
- Bonus events — XP rounded to the nearest, halves up.
- Requests — "Requested by" shows the display name, no longer the sign-in name ("you" for your own requests).
- Events — the display name replaces the sign-in name (guests, host, notifications).
- Events — replying to an invitation from a deleted host no longer fails.
- Public lists and events — those of a closed account no longer show, except to who takes part.
- My lists — a list made "Private" again leaves those who were filling it.
- Search — recent searches are kept by account.
- Texts — "<3" no longer makes the rest of a message disappear.
- Usernames — a username the rules now refuse can be changed at once, without the six-month wait.
- Today's digest — a new username, avatar, title or a private profile shows at once.
- Today's digest — XP, level and next trophy right at once after an administrator changes them.
- Profile and Settings — the XP bar counts from the start of the level, as in today's digest.
- Usernames — "taken" spots accents, capitals, look-alikes and rare letters; an existing duplicate or refused username is chosen again.
- Usernames — "taken" is only said of a username on display.
- Settings — Identity: a refused photo says why (too large, format, empty file).
- Settings — Identity: the message by the username always matches the last text typed.
- Usernames — an emptied username is refused with a message, no longer ignored.
- Usernames — a reserved username says why it is refused.
- Administrators — username kept everywhere, followed by an "Administrator" icon; if never confirmed, the portal asks for it.
- My profile — "Continue watching": row lined up with the others, left arrow only when useful.
- My profile — "Continue watching": Emby's thumbnail instead of a stretched poster.
- My profile — "Continue watching": titles that are in Emby no longer go missing.
- My profile and "Recent watches" — two titles of one name each have their card, one barely opened has none.
- "Recent watches" — the same "watched" marks as My profile, without the titles left out of the statistics.
- My profile — series: the right poster, the right page, and "Most rewatched" counts series too.
- My profile — ranking: "+1 place" instead of "+1 places".
- Portal home — the page no longer drops all at once when the banner appears.
- Portal home — rows keep their place while loading: nothing jumps if you scroll.
- Portal home — less work while loading: rows are built as you reach them.
- Portal home — coming back shows the rows you saw at once, then refreshes them.
- Portal home — its animations stop while a window is open over it.
- Trailers — several playing at the same time no longer block the portal.
- "Photogenic" trophy — only unlocks when you upload a profile picture of your own.
- Secret trophies — a problem that affected earning them has been fixed: "Trick or Treat", "Christmas Spirit", "Valentine", "Easter", "Friday the 13th", "Happy New Year", "Summer Vibes", "Early Bird", "Night Owl", "Insomniac", "The Gourmet", "Sunday Funday", "Faithful", "The Nostalgic", "The Latecomer", "The Classic", "The Purist", "The Bilingual", "4K Addict", "Pilot", "The Butterfly", "The Zapper", "The Indecisive", "Double Feature", "Triple Feature", "The Ghost", "The Loner", "In Sync", "The King", "No Life", "Background Noise", "Ultimate All-Nighter", "Ultimate Marathoner", "The Ultimate Collector" and "The Whole Thing".
- Secret trophies — earned whatever the language your library's titles are described in.
- "Master of Specials" and "Master of Profile" trophies — out of reach until now, they can be earned at last.
- Trophies — 100 % is reachable again: neither "The Whole Thing", "Model Citizen" nor the 10 years of "Senior" are asked for.
- Trophies — alone in the ranking, those that take another player no longer count towards 100 %.
- Trophies — 100 % no longer asks for what the library has none of, such as series; those you have still count.
- Trophies — a movie identified again in Emby counts with its real year and language.
- Trophies — after Emby is reinstalled, a title never watched no longer counts in place of another.
- Trophies and XP — an old disabled profile no longer takes your plays.
- Trophies — when two members share one Emby account, each earns on their own plays alone.
- Watch XP — on a shared Emby account, credited to the member named on the play, and to nobody otherwise.
- Privacy — an account erased on request is no longer re-created.
- Movie nights — a full evening refuses the extra seat instead of promising it.
- Movie nights — the windows (creation, detail) work entirely from the keyboard.
- Movie nights — a guest removed, an evening over or full: the message shows, no more blank page.
- Movie nights — cancelled while you are seated: the room says so and closes.
- Movie nights — the bar of a participant starts with the room, or where they resume the movie.
- Movie nights — a full room tells you so, then seats you once a place frees up.
- Movie nights — room chat: your message carries your username at once, no longer "me".
- Movie nights — room chat: messages keep showing past the 200th.
- Movie nights — the strip announces each event in turn, and stops behind an open window.
- Movie nights — removed from a private event, you no longer see it in the calendar; the bell tells you.
- Movie nights — opening the room before accepting shows the event, with its "Accept" button.
- Movie nights — when you arrive early, you are seated as the room opens, if its page is in front of you.
- Movie nights — a marathon stays open six hours per film, in the calendar as in the room.
- Movie nights — portal in another language than Emby: every trailer plays in turn, not just one.
- Movie nights — "Next film" moves on one film at a time, and tells you when it fails.
- Movie nights — marathon: the "Behind" tag can be read in full.
- Movie nights — a public event under way stays in the calendar: you can still join it.
- Movie nights — whoever enters the room is seated for the others in three seconds, no longer fifteen.
- Surprise me! — the glow of the chosen card is no longer cut at the edge.
- Movie nights — guests are searched by username.
- Chat — a report gives the moderator the username of its author.
- Chat — a provisional username keeps the same name, in your language, live as after a reload.
- Chat — reporting a message does not tell its author, even a moderator.
- Chat — a deleted message leaves the other screens at once.
- Stacked windows — Escape only closes the top one (list creation, trailer).
- Confirmations — Tab stays inside, then the keyboard returns to its place.
- Trophies and calendar — their window works from the keyboard, and Escape closes it.
- All trophies — the categories are in your language, "Curator" and "Librarian" have their icon.
- All trophies — categories, trophies and pins reachable by keyboard and screen readers.
- Expired session — something that was not sent is no longer announced as done.
- Sign-out — the page reloads: its bell and counters are those of the next account.
- Server restart — an open page reloads, and you stay signed in.
- Sign-in — when it worked right after an update, it no longer says "Couldn't sign in".
- Updates — from the next one on, the new version shows on the first page load.
- Browser's Back — an account's page no longer returns once it is signed out.
- Sign-out — announced only once the server has confirmed it, otherwise a message says to try again.
- Requests — the window also opens for a portal administrator without dashboard access.
- Installed app — offline, it keeps the version last opened.
- Sign-in — also works when the browser's storage is full.
- Sign-in — a refusal says that the account may be disabled, and whom to contact.
- Sign-in — refusing an Emby account that isn't linked to MediaKeeper says why and whom to contact.
- Sign-in — two accounts whose names differ only by a capital can sign in again.
- Session — a server busy for a moment no longer makes you sign in again.
- Home — during a TMDB outage, most rows keep their last list.
- Home — "Oscars & awards": the best rated movies, no longer Christmas ones.
- Home — "Platforms": those that exist in the country of your server.
- Home — without the banner, the first row is no longer hidden under the top bar.
- Catalog not ready yet — a sentence says so, instead of an empty home and empty searches.
- Catalog — a title with accents that comes from a Mac is recognised, and no longer missing.
- Title page — age rating and "where to watch" of the country of your server, never of another.
- Titles and synopses — in your language, even when Emby keeps them in another.
- Title page — runtime written properly: "2h08" instead of "2h8".
- Title page — original language written properly: "Cantonese" instead of "Cn".
- Title page — "Details": labels and values line up on a computer.
- Title page — always the right title, even when going back while another one loads.
- Personal data — the export also works with a name written in Russian, Japanese or else.
- Private profile — your username no longer shows on the titles you request, except to an administrator.
- Requested titles — anonymous requests: "Requested on…", no more gap where the name was.
- Holiday trophies — the years you earned them show in the trophy window.
- Bell, calendar and chat — the background is blurred again: the page behind no longer shows through.
- Avatar menu — on a short screen, it scrolls down to "Log out".
- Trailers — a video that YouTube refuses gives way to the next one; a message says when none can play.

### Removed
- "What's new" window after an update — replaced by today's digest.

## [1.0.0-rc.10] - 2026-11-11

### Added
- Leaderboard — Today, Week, Month and All time tabs, also on My profile.
- Monthly leaderboard — counter of trophies awarded this month.
- Monthly leaderboard — each player's level shown on every row.
- Monthly leaderboard — trophies won this month shown on every row.

### Changed
- Monthly leaderboard — only activity counts (views, sign-ins, requests), no longer trophies.
- Competitor trophy — based on the leaderboard, once the month is over (2 players minimum).
- Monthly leaderboard — your row replaces the top bar ("See my place" link).
- Monthly leaderboard — cleaner page (no glows, crown in the corner).
- Leaderboard — fixed page width on desktop, tabs no longer shift between clicks.
- Leaderboard — Top 10 positions without bubbles, smaller "YOU" label.
- Leaderboard — podium: metal frame with a turning shine.
- My profile — ranking matches the Leaderboard page.
- Trophies, leaderboard, My profile, Today's digest — in the instance time zone.
- Regular trophy — unlocked on the longest streak, not only the current one.
- "Faithful" trophy — a problem that affected earning it has been fixed.
- XP and trophies — earned from the first Emby play, even before signing in.
- Private profile — dedicated "This profile is private" page, without name or avatar.

### Fixed
- My lists — stable order, even after a list is edited.
- Movie nights — seats left and capacity shown as numbers.
- Watch time — only time really watched counts.
- Account deletion — the dialog says what is kept.
- Sign-in — three real tries, counter reset after a successful sign-in.
- Sign-in — clear messages: wait shown, media server unreachable, inactive account.
- Sign-in — double press or held Enter: only one try counted.
- Personal data — the export includes successful sign-ins and account details.
- Monthly leaderboard — singular respected ("1 ranked player", "1 day remaining").
- Top bar — one row on tablets, tabs scroll when needed.
- XP — a simultaneous gain no longer overwrites the one just granted.
- XP — one player's failed trophy check no longer costs the others XP.
- XP — credited to the account in use when two accounts share one Emby account.
- Lists — creating a list or changing its visibility no longer shows a false error.
- Trophies — unlocked even when two checks of the same player overlap.
- Monthly leaderboard — chosen title also shown from 2nd to 13th place.
- Monthly leaderboard — compact page on phones, nothing cut off on the right.
- Monthly leaderboard — readable top ten XP.
- Monthly leaderboard — "YOU" label translated and whole.
- Monthly leaderboard — first-place card fully read by screen readers.
- My profile — ranking readable on laptops.
- My profile — trophies sorted by true rarity, without deactivated or local accounts.
- Leaderboard — a private profile no longer appears, as the settings promise.
- My profile — no percentage or bar without a place in the ranking.
- Portal — leaderboard, generated names and maintenance in the app language.
- First sign-in — no more popups in a row after choosing a name.
- My profile and trophies — plays tied to the Emby account, no longer the chosen name.

## [1.0.0-rc.9] - 2026-10-23

### Added
- Home — Play button on the banners for titles already on Emby.
- Notifications — rejected requests show up in the bell, with the reason.

### Changed
- Home — larger banner navigation markers on desktop.
- Lists — more compact page on phones.

### Fixed
- Home — banners easier to tap, usable with the keyboard, no sticky hover.
- Home — the banner no longer offers Request for a title already in Emby.
- Home — reduced motion: banners stay still, recently added row stops sliding.
- Home — featured titles keep their image when the image cache is on.
- Profile — realistic watch time and movie/series split (pauses and resumed plays no longer skew them).
- Requests — automatically marked Available once the requested content arrives.
- Requests — re-request missing seasons, rejected titles (detail page, banner) or titles gone from Emby.
- Requests — missing poster restored (new and existing requests).
- Requests — available requests now leave the tab after the delay set by the admin.
- Requests — failed request: clear message instead of a technical code.
- Posters — Request and Re-request buttons correctly labelled in French.
- Trophies — Ambassador counts available requests; Requester and Ambassador keep archived ones.
- Issues — report form and filters accessible (keyboard, screen readers, phones).
- Issues — failed report: clear message, typed text kept.
- Lists — failures explained, no list created twice, no sticky hover.
- Issues and Lists — portal colours kept after login (glowing active pills).
- Feedback — window in the portal colours, more accessible, failures explained, no more zoom on phones.
- Chat — real-time messages on every tab and device, no loss on reconnection.
- Chat — a frozen device no longer holds up others' messages.
- Chat — accurate unread count: only messages actually shown are marked read.
- Errors — readable, translated messages (refused input, startup, server error, too many requests).
- Confirmations — queued, no accidental acceptance (double click, Enter key).
- Dialogs — Shift+Tab stays inside the open dialog.

## [1.0.0-rc.8] - 2026-10-11

### Fixed
- Interface — native controls (dropdowns, date pickers, scrollbars) now use the dark theme.
- Credits — the displayed version matches the installed version again.

## [1.0.0-rc.7] - 2026-07-07

### Added
- Feedback — report a bug or suggestion to the maintainer from the account menu (when allowed).

## [1.0.0-rc.6] - 2026-06-30

### Changed
- Privacy — random pseudo ("Blue-Fox-42") instead of the Emby login for accounts without a chosen pseudo.
- Pseudo picker — the first-login modal pre-fills the generated pseudo (keep or change it).

## [1.0.0-rc.5] - 2026-06-30

### Added
- Posters — movie or series duration shown on hover everywhere.
- Posters — TMDB rating (gold star) shown on hover.
- Posters — title, release date and rating shown under the poster on mobile.
- Preferences — "Default" language option that follows the portal default.
- Issues — paged navigation with a per-page count selector (10/25/50/100).
- Lists — "Load more" button to reach beyond the first 50 items.
- Lists — Public tab: "Load more" beyond the first 50 lists.
- Notifications — "Load more" button to see older notifications.
- Support — header heart opening the server's donation link (when configured).

### Changed
- Notifications — those older than 6 months are removed automatically.
- Media detail — TMDB rating colour unified to gold.
- Avatars — legendary ring (level 50): animated rainbow on every surface.
- Preferences — the "hide adult content" setting moved here, under the genres.
- Home — Popular and Top-rated rows now sourced from Discover.
- What's new — recent additions stay until your next visit.
- Notifications — marked read when the panel closes (highlight kept while open).
- Forms — fields with sharper corners, distinct from rounded filters.
- Media detail — accent colour and corner radii aligned with the portal palette.
- Mobile nav — active tab tinted with the portal accent.

### Fixed
- Person & saga — filmography, biography and collection shown in your language.
- Profile — carousel titles (recently watched, to finish, my requests) shown in your language.
- Trailers — "Try another" button when a video is region-blocked in your country.
- Home — hero trailer pauses the carousel, resumes on close.
- Tabs and bottom menu — label edge letters no longer clipped.
- Media detail — fixed an intermittent white glow on tabs while scrolling.
- Event invites — private profiles and admins can no longer be invited.
- Notifications — keyboard navigation (Esc to close) and no duplicates on load.
- Notifications — unread highlight now follows your theme accent colour.
- Continue watching — shows only your own in-progress titles.
- Requests — refused (not allowed through) when the adult check can't reach TMDB.
- Lists — collaborator history shows pseudonyms, never raw Emby logins.
- Posters — an upcoming title's duration appears once TMDB publishes it.
- Posters — no more shift leaving a dark gap below the artwork.
- Home — featured banner shows "Pending" for an already-requested title.
- Requests — one-click movie requests now show success or refusal.
- Maintenance mode — the portal is now fully locked (holding page only).
- Surprise — the drawn pick's title and synopsis follow your language.
- Home — carousel titles and synopsis follow your language.
- Settings — your rank colours applied on open (no flash).
- Cinema room — Start button centred on screen, Emby launch made reliable.
- Cinema room — trailer resumes when returning from the Emby tab.
- Cinema room — intro countdown synced with the main countdown.
- Cinema room — no more looping requests after leaving the room.
- Cinema room — people who join after you appear without refreshing.
- Cinema room — switching browser tabs no longer leaves your seat.
- Requests — titles follow your language.
- My Lists — titles shown in your language (rows, history, export).
- Issues — ticket titles shown in your language (list, detail).
- Media detail — TMDB link opens in the app language.
- Dates now shown in your language (instead of the browser).
- Discover — lists (trending, popular, …) now shown in your language.
- Discover — "Recently added" page: titles and synopsis in your language.
- Discover — watch history and my requests: titles shown in your language.
- Changelog — versions with no entries are hidden (no more blank cards).
- Custom avatars now shown in list contributors and the user picker.
- "Already requested" badges now load on large lists.
- What's new — full XP bar at max level (no level 51).
- What's new — a same-day addition stays visible even after dismissing the overlay.
- Recommended for you — the home row now fills to 20 distinct titles.
- Adult content — hiding it now applies to every list, search and recommendations.
- Requests — adult titles can only be requested if the administrator allows it.
- Notifications — admin messages and list updates now show a readable label.
- Movie night — private event: capacity follows the guests (picker hidden).
- Network errors — clear message shown instead of a misleading empty list.
- Event invites — search no longer treats special characters as wildcards.

## [1.0.0-rc.4] - 2026-05-30

### Changed
- Avatars — level-coloured ring (bronze → legendary) everywhere.
- Cinema room — seats use the leaderboard avatar style.

### Fixed
- Events ticker — readable (static) when reduced-motion is on.
- Availability badge — no longer flickers when the index is catching up.
- Home posters — first-paint burst no longer breaks tile rendering.
- Browsing — availability and request badges keep loading during fast scrolling.

## [1.0.0-rc.3] - 2026-05-22

## [1.0.0-rc.2] - 2026-05-22

## [1.0.0-rc.1] - 2026-05-21

### Added
- Cinema room — dedicated mobile view (3-column avatar grid).
- Cinema room — per-participant progress, "Late" tag.
- Cinema room — realtime presence (seats freed on disconnect).
- Cinema room — live playback timer for every event.
- Movie nights — per-event capacity picked at creation (5/10/15/20).

### Changed
- Footer — attribution banner removed (credits kept on the Credits page).
- Unified poster visuals across all surfaces (PEGI removed from detail hero)
- Home: unified list rhythm (airier titles, tighter posters).
- Subtitles — library: 3 covers per row on mobile
- Detail page — mobile densification (more info on small screens)
- Detail page — "Available on Emby" banner removed (redundant info)
- Detail page — premium sidebar (icons, status dot, capitalised labels).
- Discover — grid tightened on mobile (auto-fit + clamp)
- Person page — responsive hero (photo + title adapted to mobile)
- Mobile posters: actions removed, tap opens the detail page
- Mobile home: hero descriptions hidden to declutter
- Home — hero strip: image slideshow (10 s, crossfade between items).
- What's new — overlay shown once per day (Close button is enough)
- Lists — 3 posters per row on mobile, tighter spacing
- Cinema room — dynamic seats centred, "Full" badge.
- Cinema room — seats show avatar + pseudo, marathon panel relocated.
- Cinema room — "Launch" button always clickable, intro synchronised.

### Fixed
- Movie nights: past events locked (room closed, accept blocked, "Ended" pill).
- Display name picker: modal re-arms each login, overlays hidden until saved.
- Home: removed the burst of "Too many attempts" notifications on load
- Posters: restored white outline and Top 3 medals (gold/silver/bronze).
- Posters: duration shown on hover (TMDB cache for Top 20).
- Posters: tooltip dates restored on all diagonal ribbons.
- Posters: fixed stuck panel after clicking "Requested" status.
- Posters: "New" pulse animation now smooth (GPU-friendly).
- Detail page: status ribbon and availability chip aligned with portal.
- Posters: bookmark button tooltip renamed to "Add to a list".
- Emby hero: smaller title on mobile to free the trailer view.
- Emby hero: mobile posters at natural height (no dead space below).
- Mobile nav: "My profile" moved up to second position.
- Requests — clear error message when a request fails (quota, duplicate, blacklist)
- Mobile posters: availability badge repositioned to avoid overlap
- Person page — request status badge visible again on filmography
- Search — live TMDB rework with 5-minute cache (posters always fresh)
- Detail page — language and country localised in the UI language.
- Detail page — original language now read from TMDB (not first audio).
- Home — hero trailers: official + recent prioritised (better French dub).
- Home — manual hero slide jump now resets the 10 s timer.
- Home — hero trailers: on-demand playback only, no background auto-play.
- Preferences — save bar stays visible after changing language or genres.
- Preferences — overviews, recommendations and trailers reload in the new language.
- Settings — sticky tabs: blur removed where it bled over cards.
- Cinema room — fits any screen size with no vertical scroll.
- Cinema room — URL blocked for non-invitees, audio cut after intro.

## [0.3.0] - 2026-05-14

### Added
- Public profile pages — card, bio, genres and trophies reachable from the leaderboard
- "View my public profile" button to preview exactly what others see
- Profile — anonymous "User 1234" alias until a pseudo is picked
- Custom username — mandatory pick on first sign-in, live availability check, editable every 6 months
- Reserved usernames ("admin", "administrator", "root")
- Custom avatar upload — bring your own image (5 MB max), fall back to the default at any time
- Live preview of equipped titles and avatar cosmetics before saving
- Premium Settings page redesigned as a 5-tab layout (identity, appearance, preferences, visibility, account)
- Settings — Account tab shows the account expiry date (or "No limit")
- Login — dedicated Portal sign-in page
- Login — streak indicator and direct link for the password
- Cinema room — marathon: live progress, next film gated until everyone reaches 85 %
- Search — instant suggestions, recent searches, keyboard navigation and Ctrl/Cmd+K shortcut
- Tickets — pinpoint the exact movie, series, season or episode when reporting (or off-library topic)
- Tickets — detail page redesigned: visual preview, avatars, admin badge, clear status
- Tickets — automatic close after 7 days of inactivity, admin alert on creation, filters by status/source/type
- Help Center wired into the avatar menu — 15 articles grouped by categories, search, full-screen reader
- Admins can edit the help inline — rich-text editor, auto-save, drafts, 30-day restore trash
- Chat — unread counter persists across sessions, history loaded on open, realtime connection kept alive
- Chat — report button animates then locks after submission
- Notifications — admins and moderators see flagged chat messages
- Notifications — admins can now push a targeted message into the bell
- Monthly leaderboard — every user listed, local and deactivated accounts excluded
- XP and trophies start accumulating as soon as an administrator activates the account
- Achievements — 14 new unlockable trophies (social plays, marathons, classics, surprises)
- List achievements — two new tiered families (Curator, Librarian) with 5 tiers each
- Credits — new partners page reachable from the footer
- Legal attribution notice added to the footer
- Page not found — proper accessible 404 with back-to-portal link
- Accessibility — keyboard "Skip to main content" link

### Changed
- Leaderboard — premium showcase revamp: monthly champion hero, live stats bar, top 100, enriched podium
- Leaderboard — #1 avatar no longer rotates, static gold ring
- Media cards — diagonal "Available" ribbon removed (the green dot is enough)
- Avatars — inner fill matches the page background, silhouette more prominent, icon replaces the letter
- TMDB credit — compact single-line footer, reduced padding
- Notifications — icons aligned with the rest of the UI in lieu of emojis
- Home and profile — tighter spacing on mobile
- Cinema room — back-to-back trailers with black fade, Info button on the active trailer
- Cinema room — poster shown on the screen after the countdown
- Requests — available requests can be automatically cleaned up after a delay (admin-configurable)
- Lists — anonymized pseudos on owner and contributors of a list detail
- Settings — active tab synced with the URL (deep links and refresh)
- What's new today — monthly Top 3 aligned on the dashboard's Ranking widget, your position appended as a 4th row off the podium
- Tickets — slimmer filter row (status pills, type + sort selects); Source filter retired
- Tickets — "My tickets" shortcut removed from the avatar menu (duplicate of the Issues tab)
- URLs standardized (old bookmarks must be re-created)
- Top bar — settings cog removed (configuration handled from the admin)
- Top bar — Dashboard button now an icon-only home button to the right of notifications
- Top bar — tabs slightly offset from the logo
- Notifications — opening the bell marks every notification as read ("Mark all read" button removed)
- Sub-page tabs aligned to the same glass style as the rest of the app
- Mobile bottom nav — active tab highlight wraps both icon and label, "Lists" tab added
- Mobile top bar streamlined — Dashboard, Lists, Calendar and Admin moved into the avatar menu
- Mobile profile — identity card tightened (narrower width, slimmer padding and avatar)
- Profile — rotating halos and breathing glow around the card removed
- Trophies — breathing glow removed from cards (coloured halo kept static)
- All trophies overlay — leftover row animations stripped
- Trophies — reward XP lowered to smooth progression (already-earned XP adjusted accordingly)

### Fixed
- Home — backdrop image is shown when the trailer can't start (instead of a black hero)
- Home — trailers: cinematic fade-to-black between two clips, next trailer prefetched
- Home — tap the trailer to toggle sound (mute button removed)
- "Recently added" hero — opaque full-bleed trailer, transitions aligned with the main hero, gradients blended with the topbar
- "Recently added" hero — "More info" button icon now visible (broken render fixed)
- "Recently added" hero — end of a trailer now rotates to the next item instead of looping
- Mobile — top bar always opaque, "MediaKeeper" name now shown next to the logo
- Mobile — tighter home gap, bell dropdown no longer clipped, TMDB credit wraps cleanly
- Mobile — request, launch, re-request and add-to-list buttons always visible on poster cards
- Mobile — All trophies overlay: compact cards by default, tap to expand details
- Mobile — profile trophy grid capped at 2 rows per page to stay smooth
- Mobile — "divine crown" avatar effect and legendary profile optimized
- What's new today — avatars and posters fill their circle on mobile, overlay size reduced on large screens
- What's new today — overlay scrollbar restyled (accent gradient, no more white slab)
- Report-a-problem modal — media dropdown closes when clicking elsewhere
- Public profile — photoless avatar now shows the silhouette icon
- Public profile — XP bar shows the next-level threshold (instead of the current one)
- Private profile — dedicated landing instead of a generic error from the leaderboard
- Trophy toast — no longer re-fires on every refresh
- Surprise Me — intermittent 500 on rapid successive clicks fixed
- Search — result posters now display correctly
- Carousels — "See more" card shares the same rounded corners as adjacent posters
- Media detail page — always scrolls to the top on open
- Username-choice modal — no more bottom-left text leak during the enter transition
- Requests — auto-switch to "Available" and bell notification as soon as the media is on the library
- Top of the month — series count once per viewer (no longer inflated by episode count)
- Top genres — each series counts once per genre
- Top of the month and genres — plays only counted from 85 % of the runtime
- Achievements — instant unlock on chat, requests, tickets, avatar, events
- Achievements — global progression percentage reflects only attainable trophies
- Dashboard — shortcut hidden for moderators without backoffice access
- Availability pill — fully-stocked series no longer flagged "partially available" after a re-import
- Help articles — edits no longer revert mid-typing
- Chat — default room auto-created, conversation usable from first open
- Browser tab titles fixed across the Requests module pages
- Changelog page — background matches the rest of the module
- Bell and calendar popups — repositioned right under the icon on wide screens
- Top bar — calendar button and mobile search button share the same corner radius as the other icons
- Admin requests list — acting on a row no longer jumps back to the top
- Event creation — clicking outside no longer closes the window, search limited to library titles
- Upcoming-event ticker — transparent background, lighter text, flush below the top bar
- Brand renamed "MediaKeeper" (capital K) across the UI

## [0.2.0] - 2026-04-20

### Added
- "Today's digest" overlay: daily recap of the Demandes module with recent library additions, upcoming events, monthly ranking, request quota, open tickets, closest achievement and current viewing streak
- Avatar menu: new "Today's digest" entry to reopen the recap on demand
- Admin requests: rejection reason prompt when denying a request, shown on hover of the "Rejected" tag on user posters
- Personal playlists: create a list, make it private / public / collaborative, add movies and series, export as JSON or CSV, copy a public list, expanded panel with items, contributors and history
- New "Lists" button in the top bar, right of the heart icon
- Premium visual overhaul of the Requests, Lists and Issues pages: edge-to-edge rows with the media backdrop, animated status bar, requester avatar, numbering, type filters (movies / series), one-click approve / reject / delete actions as icons
- Clicking the poster on a request row opens the media detail
- Copy-title button revealed on row hover
- Posters: "Add to a list" button on hover, flush to the right edge
- Media detail page: inline YouTube trailer in the hero (no more lightbox), new "From the director", "Starring" and "In the same franchise" carousels
- New Person (filmography filterable by director / acting) and Franchise pages, reachable from a media's credits

### Changed
- Posters: state tags now rendered as diagonal sashes with a recalibrated palette (bronze, slate, indigo, emerald, rust)
- Home: faster load, each row appears the moment it is ready instead of waiting for the slowest one
- "More like this" tab: "Similar titles" section removed (poor relevance on recent releases), recommendations expanded to 20 titles
- When an admin deletes a request, the user can immediately submit it again
- Full redesign of the media detail page: edge-to-edge hero with poster, studio logos, score and popularity, age certification, tabs Overview / Cast / Extras & reviews / More like this
- Enriched detail page: keywords, streaming providers (FR), key crew (writing, music, cinematography, editing, production), expanded cast (20 roles), user reviews, extras (trailers, teasers, featurettes, behind the scenes), TMDB / IMDb / official site links, dedicated saga banner
- "Rejected" tag switched to red for clearer contrast with the "Requested" tag
- Avatar menu: "What's new" entry renamed "Changelog"

### Fixed
- Profile: "My lists" section now populated (was silently empty due to an error)
- List CSV export: title, year and added-at columns, file named after the list
- Media detail: trailer picked in the order user language → English → original language, no longer missing on foreign titles
- Media detail: synopsis falls back to English when no translation exists for the user's language, instead of showing "No synopsis available"
- List items: poster, title and year now visible (no longer just the TMDB id)
- List history: the title of the added or removed media now shown between quotes
- Diagonal state tag ("Rejected x3", "In progress"…): content now centred in the sash, no longer clipped by the poster edge
- Home: diagonal "Rejected" and "Approved" sashes now display their label again (they were rendering empty)
- "Rejected xN" sash: label re-centred when the x2/x3 retry counter is present
- Home posters: rejected requests now surface the "Rejected" tag and the "Re-request" button (instead of silently reverting to the neutral "Request" default)
- Detail page carousels (Cast, Recommendations, From the director, …) now properly left-aligned
- Media detail tab bar: no longer pinned to the top when scrolling
- Profile: the "Resubmit" button on a rejected request now opens the request overlay and flips to "Requested" once the resubmission goes through
- Media detail: "Add to list" button now opens an overlay with existing lists (no longer jumps to the lists page)
- Profile: "Your genres" card is denser in Full HD — inner tiles (favourite day, marathon, ratio…) now display in columns instead of stacking vertically, matching the height of the "Trophies" card
- Carousel alignment: title and first poster now share the exact same left edge on every row
- "More like this" tab: carousels now span full width, matching the home page
- "More like this" tab cards: availability dot, "Play" button and tags (new, watched…) now shown the same way as on the home page
- Saga block on the media detail page: same interactive cards (dot, play, request, tags) as on the home page
- Media detail: "Approved / Rejected / Requested / Available" statuses now render as a tag on the poster (below the age rating) instead of a disabled button
- Media detail: technical status ("Returning Series", "Post Production"…) translated to the active UI language

## [0.1.0] - 2026-04-18

### Added
- Dedicated "What's new" popup for the Demandes viewer, separate from the admin one
- "Resubmit" button on refused requests + x2/x3 badge showing the number of submissions

### Changed
- Backend error messages now translated client-side instead of shown raw

### Fixed
- Request status refreshed instantly after admin action across pages
- Availability of newly-added titles reflected within 1 minute without reload
- Monthly quota and XP protected against loss under rapid clicking
- Profile screen, "Top year" and "Upcoming" strips load faster
- Profile page no longer overflows horizontally on mobile when stats are fully populated
