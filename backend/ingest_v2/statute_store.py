"""Where statute references and their link results will be stored in ingest_v2 (names only, for now).

Daniel, 2026-12-03: write ALL statute references into v3 (linked, law known but text not stored, and could not
determine), so the unlinked ones stay visible; later passes add a new run beside the old one and overwrite nothing.
The two tables are defined in statute_schema.sql (new, empty, applied by hand after Daniel's typed yes). This module
only names them and checks whether they exist; the insert-only loader and the undo come later, each behind its own
dry run, Reviewer clearance and the PC gate. Nothing in the site imports it.
"""

from __future__ import annotations

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

SCHEMA = "ingest_v2"
TABLES = ("statute_runs", "statute_refs")

# The three plain statuses a reference can have (Daniel's wording); the reason code says why.
LINK_STATUSES = ("linked", "source_not_available", "could_not_determine")
LINK_LEVELS = ("provision", "parent", "law")


def tables_exist(conn: Connection) -> list[str]:
    return [
        r[0]
        for r in conn.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = :s AND table_name IN :t ORDER BY 1").bindparams(
                bindparam("t", expanding=True)
            ),
            {"s": SCHEMA, "t": list(TABLES)},
        )
    ]
