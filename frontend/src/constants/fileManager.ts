/** The media manager in its new version: which one is open, and how its list is shown. */
export const FILE_MANAGER_VERSION = Object.freeze({ CLASSIC: 'classic', NEW: 'new' } as const)

export type FileManagerVersion = (typeof FILE_MANAGER_VERSION)[keyof typeof FILE_MANAGER_VERSION]

/** What the list shows: one folder, several of them opened together, or every place at once. */
export const SCOPE = Object.freeze({ FOLDER: 'folder', TOGETHER: 'together', ALL: 'all' } as const)

export const SORT = Object.freeze({ NAME: 'name', SIZE: 'size', DATE: 'date' } as const)

/** A file dropped there since less than a day is marked as new. */
export const NEW_FILE_MS = 24 * 60 * 60 * 1000

/** Lines drawn at once: a folder can hold thousands of them. */
export const LINES_AT_ONCE = 150
