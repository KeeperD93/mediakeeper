/** Compares two names the way people count: "Season 2" comes before "Season 10". */
export const byName = new Intl.Collator(undefined, { numeric: true }).compare
