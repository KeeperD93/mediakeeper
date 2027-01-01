<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="branding/mk_banner_clair-1280.png">
    <img src="branding/mk_banner_sombre-1280.png" width="520" alt="MediaKeeper">
  </picture>
</p>

<p align="center">
  Le portail de demandes de votre serveur Emby, avec tout ce qui va autour.<br>
  Pour ceux qui regardent, et pour vous qui le faites tourner.
</p>

<p align="center">
  <a href="#installer"><b>Installer</b></a> &nbsp;·&nbsp;
  <a href="https://github.com/KeeperD93/mediakeeper/wiki">Wiki</a> &nbsp;·&nbsp;
  <a href="https://discord.gg/A2hyNUUn6a">Discord</a> &nbsp;·&nbsp;
  <a href="README.md">English</a>
</p>

<p align="center">
  <a href="https://github.com/KeeperD93/mediakeeper/releases"><img alt="Version" src="https://img.shields.io/github/v/release/KeeperD93/mediakeeper?include_prereleases&label=version&color=6e56cf"></a>
  <a href="https://github.com/KeeperD93/mediakeeper/actions/workflows/backend.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/KeeperD93/mediakeeper/backend.yml?branch=main&label=tests"></a>
  <a href="LICENSE"><img alt="Licence GPL v3+" src="https://img.shields.io/badge/licence-GPL%20v3%2B-blue"></a>
  <a href="https://discord.gg/A2hyNUUn6a"><img alt="Discord" src="https://img.shields.io/discord/1507137232941617234?label=Discord&logo=discord&color=5865F2&logoColor=white"></a>
  <a href="https://ko-fi.com/keeperd93"><img alt="Ko-fi" src="https://img.shields.io/badge/Ko--fi-Soutenir-FF5E5B?logo=ko-fi&logoColor=white"></a>
  <img alt="Assisté d'une IA" src="https://img.shields.io/badge/Assist%C3%A9%20IA-Oui-8A2BE2">
</p>

<br>

<p align="center">
  <img src="docs/images/portal-home-fr.webp" alt="L'accueil du portail" width="100%">
</p>

<br>

MediaKeeper s'installe à côté d'Emby, dans un seul conteneur Docker. Vos proches demandent ce qui leur manque et sont prévenus dès que c'est arrivé. Vous gardez la main sur la bibliothèque, les fichiers et les comptes, au même endroit.

> [!NOTE]
> La version stable approche, mais ce n'est pas encore elle. Gardez une sauvegarde sous la main avant chaque mise à jour.

<br>

## En un coup d'œil

| Vos proches… | Vous… |
| :-- | :-- |
| demandent un film ou une série, et savent quand il arrive | voyez en direct qui regarde quoi, et tout l'historique |
| ont leur profil : niveau, trophées, idées selon leurs goûts | traitez les demandes, avec un quota par personne |
| suivent une série, attendent la sortie d'un film | repérez les épisodes manquants et les sorties à venir |
| signalent un problème, et suivent la réponse | comparez les doublons et gardez le bon |
| font des listes de films ou séries, seuls ou à plusieurs | renommez et rangez une saison entière d'un coup |
| gagnent de l'XP et grimpent au classement du mois | contrôlez la qualité des fichiers et les sous-titres |
| discutent, ou laissent le hasard choisir pour eux | ouvrez un accès qui se ferme tout seul à la date choisie |
| et bien plus encore | et bien plus encore |

**Application web sur Android et iOS, avec notifications push** : demande disponible, nouvel épisode, actualités, sondages, et chacun choisit ce qu'il veut recevoir. Tout existe en français et en anglais. Le [wiki](https://github.com/KeeperD93/mediakeeper/wiki) entre dans le détail.

<br>

## Côté spectateurs

On cherche un film, on clique sur « Demander », la cloche prévient quand il est là. Chacun a son profil : son niveau, ses trophées, ses demandes en cours, les films laissés en route et des idées selon ses goûts. Il y a près de 180 trophées, dont certains restent secrets, et le 1er janvier une rétrospective raconte l'année écoulée.

<p align="center">
  <img src="docs/images/portal-profile-fr.webp" alt="Le profil d'un membre et ses trophées" width="100%">
  <br>
  <sub>« Mon profil », et une partie des trophées.</sub>
</p>

<br>

## Côté administration

<p align="center">
  <img src="docs/images/admin-dashboard-fr.webp" alt="Le tableau de bord de l'administration" width="100%">
</p>

Un tableau de bord que vous arrangez à votre goût : les lectures en cours, les demandes à traiter, les sorties à venir, l'état des services. Derrière, les outils qu'on finit toujours par chercher : doublons, épisodes manquants, qualité des fichiers, sous-titres, renommage, comptes Emby et statistiques. Les alertes peuvent aussi partir sur Discord.

<br>

## Installer

```sh
mkdir mediakeeper && cd mediakeeper
curl -O https://raw.githubusercontent.com/KeeperD93/mediakeeper/main/docker-compose.prod.yml
docker compose -f docker-compose.prod.yml up -d
```

Au premier démarrage, un compte `admin` est créé et son mot de passe s'affiche une seule fois, dans les journaux :

```sh
docker compose -f docker-compose.prod.yml logs mediakeeper | grep -A 6 "ADMIN ACCOUNT CREATED"
```

Ouvrez ensuite `http://<votre-serveur>:8888` et laissez-vous guider.

<details>
<summary>À savoir avant de commencer</summary>

<br>

- Préparez une clé [TMDB](https://www.themoviedb.org/settings/api), gratuite. Sans elle, le portail reste vide.
- Gardez `/data` sur un disque local ou un volume Docker. La base de données refuse de démarrer sur un partage réseau.
- Montez vos dossiers de médias au même chemin que dans Emby, sinon les doublons et les sous-titres ne retrouvent pas les fichiers.
- Donnez un dossier aux sauvegardes avec `BACKUP_PATH`, hors du volume de données.

Le reste est dans le [guide de déploiement](docs/deployment/README.md) : Synology, reverse proxy, HTTPS. Pour une mise à jour, suivez [ce guide](docs/operations/updating.md).

</details>

<br>

## Un coup de main, une question

Le [Discord](https://discord.gg/A2hyNUUn6a) est le plus rapide. Pour un bug ou une idée, ouvrez une [issue](https://github.com/KeeperD93/mediakeeper/issues). Pour une faille de sécurité, passez par [ce chemin](SECURITY-fr.md) plutôt que par une issue publique. Et si vous voulez mettre les mains dans le code, tout est expliqué [ici](CONTRIBUTING-fr.md).

La suite du projet se suit sur la [feuille de route](https://github.com/users/KeeperD93/projects/1). Si MediaKeeper vous rend service, une étoile ou [un café](https://ko-fi.com/keeperd93) fait toujours plaisir.

<br>

---

<sub>MediaKeeper est un logiciel libre, sous licence <a href="LICENSE">GPL v3 ou ultérieure</a>, assisté d'une IA. Il utilise l'API de TMDB sans être approuvé ni certifié par TMDB. <a href="THIRD_PARTY_LICENSES.md">Licences tierces</a>.</sub>
