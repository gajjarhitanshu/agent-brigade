"""Tables created by libraries (not by our models) that Alembic must never touch."""
FOREIGN_TABLE_PREFIXES = ("checkpoint",)     # LangGraph's Postgres checkpointer: checkpoints, checkpoint_blobs, checkpoint_writes, checkpoint_migrations


def include_object(obj, name, type_, reflected, compare_to):
    return not (type_ == "table" and reflected and (name or "").startswith(FOREIGN_TABLE_PREFIXES))
