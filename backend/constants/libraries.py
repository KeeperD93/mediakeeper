"""Which libraries hold titles of their own, and how long their list takes to be trusted."""

# What the media server calls a library of films or of series: both hold titles watch XP pays.
WATCHABLE_COLLECTION_TYPES = ("movies", "tvshows")
# A library of films and series both: the media server gives it no type.
MIXED_COLLECTION_TYPES = ("mixed", "unknown", "", None)
# Neither the music nor the collections, which show the titles of the others.
LISTED_COLLECTION_TYPES = frozenset({*WATCHABLE_COLLECTION_TYPES, *MIXED_COLLECTION_TYPES})
# Those an episode can be in.
SERIES_COLLECTION_TYPES = LISTED_COLLECTION_TYPES - {"movies"}
# More in one file than any holds: a year in its name, read as its last episode.
MOST_EPISODES_IN_A_FILE = 30

# Seven days of hourly readings, counted and not dated: neither a clock that starts wrong nor a
# week switched off makes them pass. A title stays asked for that long once it is gone, and a new
# library is judged, or found empty for good, after as many: the media server can take days to read one.
SETTLED_READINGS = 7 * 24
