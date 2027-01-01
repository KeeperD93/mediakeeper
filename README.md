<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="branding/mk_banner_clair-1280.png">
    <img src="branding/mk_banner_sombre-1280.png" width="520" alt="MediaKeeper">
  </picture>
</p>

<p align="center">
  The request portal of your Emby server, and everything around it.<br>
  For those who watch, and for you who keep it running.
</p>

<p align="center">
  <a href="#install"><b>Install</b></a> &nbsp;·&nbsp;
  <a href="https://github.com/KeeperD93/mediakeeper/wiki">Wiki</a> &nbsp;·&nbsp;
  <a href="https://discord.gg/A2hyNUUn6a">Discord</a> &nbsp;·&nbsp;
  <a href="README-fr.md">Français</a>
</p>

<p align="center">
  <a href="https://github.com/KeeperD93/mediakeeper/releases"><img alt="Version" src="https://img.shields.io/github/v/release/KeeperD93/mediakeeper?include_prereleases&label=version&color=6e56cf"></a>
  <a href="https://github.com/KeeperD93/mediakeeper/actions/workflows/backend.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/KeeperD93/mediakeeper/backend.yml?branch=main&label=tests"></a>
  <a href="LICENSE"><img alt="License GPL v3+" src="https://img.shields.io/badge/license-GPL%20v3%2B-blue"></a>
  <a href="https://discord.gg/A2hyNUUn6a"><img alt="Discord" src="https://img.shields.io/discord/1507137232941617234?label=Discord&logo=discord&color=5865F2&logoColor=white"></a>
  <a href="https://ko-fi.com/keeperd93"><img alt="Ko-fi" src="https://img.shields.io/badge/Ko--fi-Support-FF5E5B?logo=ko-fi&logoColor=white"></a>
  <img alt="AI-assisted" src="https://img.shields.io/badge/AI--assisted-Yes-8A2BE2">
</p>

<br>

<p align="center">
  <img src="docs/images/portal-home-en.webp" alt="The home page of the portal" width="100%">
</p>

<br>

MediaKeeper runs next to Emby, in a single Docker container. The people you share your server with ask for what they miss, and hear about it as soon as it lands. You keep a hand on the library, the files and the accounts, all in one place.

> [!NOTE]
> The stable version is close, but this is not it yet. Keep a backup at hand before every update.

<br>

## At a glance

| They… | You… |
| :-- | :-- |
| request a movie or a series, and know when it lands | see live who watches what, with the whole history |
| have their profile: level, trophies, ideas they may like | handle the requests, with a quota for each person |
| follow a series, wait for a movie to come out | spot the missing episodes and the coming releases |
| report a problem, and follow the answer | compare the duplicates and keep the right one |
| make lists of movies or series, alone or together | rename and sort a whole season at once |
| earn XP and climb the monthly leaderboard | check the quality of the files and the subtitles |
| chat, or let chance pick for them | open an access that closes by itself on the day you chose |
| and much more | and much more |

**A web app on Android and iOS, with push notifications**: request available, new episode, news, polls, and everyone picks what they want to receive. Everything comes in English and in French. The [wiki](https://github.com/KeeperD93/mediakeeper/wiki) goes into the details.

<br>

## For those who watch

You look for a movie, you click "Request", and the bell tells you when it is there. Everyone has a profile: their level, their trophies, their ongoing requests, the movies they left halfway and ideas they may like. There are nearly 180 trophies, some of them secret, and on January 1st a year in review looks back on the months gone by.

<p align="center">
  <img src="docs/images/portal-profile-en.webp" alt="The profile of a member and their trophies" width="100%">
  <br>
  <sub>"My profile", and some of the trophies.</sub>
</p>

<br>

## For the one who runs it

<p align="center">
  <img src="docs/images/admin-dashboard-en.webp" alt="The admin dashboard" width="100%">
</p>

A dashboard you arrange the way you like: what is playing, the requests waiting for you, the coming releases, the state of the services. Behind it, the tools you always end up looking for: duplicates, missing episodes, file quality, subtitles, renaming, Emby accounts and statistics. Alerts can go to Discord too.

<br>

## Install

```sh
mkdir mediakeeper && cd mediakeeper
curl -O https://raw.githubusercontent.com/KeeperD93/mediakeeper/main/docker-compose.prod.yml
docker compose -f docker-compose.prod.yml up -d
```

On the first start, an `admin` account is created and its password is shown once, in the logs:

```sh
docker compose -f docker-compose.prod.yml logs mediakeeper | grep -A 6 "ADMIN ACCOUNT CREATED"
```

Then open `http://<your-server>:8888` and follow the guide.

<details>
<summary>Good to know before you start</summary>

<br>

- Have a free [TMDB](https://www.themoviedb.org/settings/api) key ready. Without it, the portal stays empty.
- Keep `/data` on a local disk or a Docker volume. The database refuses to start on a network share.
- Mount your media folders at the same path as in Emby, or duplicates and subtitles will not find the files.
- Give the backups a folder with `BACKUP_PATH`, outside the data volume.

The rest is in the [deployment guide](docs/deployment/README.md): Synology, reverse proxy, HTTPS. To update, follow [this guide](docs/operations/updating.md).

</details>

<br>

## Need a hand?

[Discord](https://discord.gg/A2hyNUUn6a) is the quickest. For a bug or an idea, open an [issue](https://github.com/KeeperD93/mediakeeper/issues). For a security problem, go [this way](SECURITY.md) rather than through a public issue. And if you want to get your hands on the code, the [contributing guide](CONTRIBUTING.md) explains everything.

What comes next is on the [roadmap](https://github.com/users/KeeperD93/projects/1). If MediaKeeper is useful to you, a star or [a coffee](https://ko-fi.com/keeperd93) is always welcome.

<br>

---

<sub>MediaKeeper is free software, under the <a href="LICENSE">GPL v3 or later</a>, AI-assisted. It uses the TMDB API but is not endorsed or certified by TMDB. <a href="THIRD_PARTY_LICENSES.md">Third-party licenses</a>.</sub>
