const REPOSITORY = 'https://github.com/KeeperD93/mediakeeper'

/** Where the project lives outside the application: the only copy of these addresses. */
export const PROJECT_LINK = Object.freeze({
  DISCORD: 'https://discord.gg/A2hyNUUn6a',
  REPOSITORY,
  WIKI: `${REPOSITORY}/wiki`,
} as const)
