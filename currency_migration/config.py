"""Settings for migrate_remove_shards.py and rollback.py.

Show the dry-run numbers to the owner before changing these or running
``--apply``.
"""

# XP granted per PentaShard when an existing balance is converted.
XP_PER_SHARD = 10

# Nobody gains more than this many levels from the conversion. The grant is
# cut so the player lands at most exactly this many levels higher.
MAX_LEVELS_GAINED = 2

# Collection that keeps every user's old balance and shard history.
ARCHIVE_COLLECTION = "archived_pentashards"

# Field set on a user once migrated. Re-runs skip users that have it.
MIGRATED_MARKER = "pentashards_migrated"

# economy_events kinds that recorded shard movements.
SHARD_EVENT_KINDS = ("shards_earned", "shards_paid", "shards_spent")
