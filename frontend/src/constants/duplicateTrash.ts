/** The codes of the server about the trash of the Duplicates page (``constants/duplicate_trash.py``). */
export const TRASH_STATE = Object.freeze({
  HERE: 'here',
  RETURNING: 'returning',
  LEAVING: 'leaving',
  MISSING: 'missing',
  UNKNOWN: 'unknown',
})

export const TRASH_SETTINGS_CHANGED = 'trash_settings_changed'
/** In no trash that could be read. A disk unplugged with its own gives the same answer. */
export const ALREADY_DONE = 'already_done'
export const TRASH_DAYS_MAX = 365

/** What the history says became of a file. */
export const HISTORY_ACTION = Object.freeze({
  TRASHED: 'trashed',
  RESTORED: 'restored',
  DELETED: 'deleted',
})
