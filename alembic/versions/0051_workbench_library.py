"""Workbench library: a "why I saved it" column on pinned decisions and a table of paragraph notes. Additive only.

- workbench_pins.why: the reason an analyst saved a decision (nullable text).
- workbench_pin_notes: one analyst note on one numbered paragraph of a saved decision (new, empty).

Undo: DROP TABLE workbench_pin_notes; ALTER TABLE workbench_pins DROP COLUMN why;

Revision ID: 0051_workbench_library
Revises: 0050_search_speed_indexes
"""

import sqlalchemy as sa
from alembic import op

revision = "0051_workbench_library"
down_revision = "0050_search_speed_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
	bind = op.get_bind()
	inspector = sa.inspect(bind)
	if "workbench_pins" in inspector.get_table_names():
		columns = {c["name"] for c in inspector.get_columns("workbench_pins")}
		if "why" not in columns:
			op.add_column("workbench_pins", sa.Column("why", sa.Text(), nullable=True))
	if "workbench_pin_notes" not in inspector.get_table_names():
		op.create_table(
			"workbench_pin_notes",
			sa.Column("id", sa.Integer(), primary_key=True),
			sa.Column("owner", sa.String(80), nullable=False),
			sa.Column("pin_id", sa.Integer(), sa.ForeignKey("workbench_pins.id", ondelete="CASCADE"), nullable=False),
			sa.Column("paragraph", sa.Integer(), nullable=False),
			sa.Column("note", sa.Text(), nullable=False),
			sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
		)
		op.create_index("ix_workbench_pin_notes_owner", "workbench_pin_notes", ["owner"])
		op.create_index("ix_workbench_pin_notes_pin_id", "workbench_pin_notes", ["pin_id"])


def downgrade() -> None:
	op.drop_table("workbench_pin_notes")
	op.drop_column("workbench_pins", "why")
