"""Shared JRU library: decisions saved for everyone, and notes on them. Two new empty tables, additive only.

- shared_library_items: one row per decision per library, with who saved it and why.
- shared_library_notes: a general note or a note on one numbered paragraph, with the author's typed name.

Undo: DROP TABLE shared_library_notes; DROP TABLE shared_library_items;

Revision ID: 0052_shared_library
Revises: 0051_workbench_library
"""

import sqlalchemy as sa
from alembic import op

revision = "0052_shared_library"
down_revision = "0051_workbench_library"
branch_labels = None
depends_on = None


def upgrade() -> None:
	inspector = sa.inspect(op.get_bind())
	tables = set(inspector.get_table_names())
	if "shared_library_items" not in tables:
		op.create_table(
			"shared_library_items",
			sa.Column("id", sa.Integer(), primary_key=True),
			sa.Column("library", sa.String(40), nullable=False, server_default="jru"),
			sa.Column("case_id", sa.Integer(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
			sa.Column("why", sa.Text(), nullable=True),
			sa.Column("why_by", sa.String(60), nullable=True),
			sa.Column("why_owner", sa.String(80), nullable=True),
			sa.Column("folder", sa.String(80), nullable=True),
			sa.Column("added_by", sa.String(60), nullable=False),
			sa.Column("added_owner", sa.String(80), nullable=False),
			sa.Column("added_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
			sa.UniqueConstraint("library", "case_id", name="uq_shared_library_item_case"),
		)
		op.create_index("ix_shared_library_items_library", "shared_library_items", ["library"])
		op.create_index("ix_shared_library_items_case_id", "shared_library_items", ["case_id"])
	if "shared_library_notes" not in tables:
		op.create_table(
			"shared_library_notes",
			sa.Column("id", sa.Integer(), primary_key=True),
			sa.Column("item_id", sa.Integer(), sa.ForeignKey("shared_library_items.id", ondelete="CASCADE"), nullable=False),
			sa.Column("paragraph", sa.Integer(), nullable=True),
			sa.Column("body", sa.Text(), nullable=False),
			sa.Column("author", sa.String(60), nullable=False),
			sa.Column("author_owner", sa.String(80), nullable=False),
			sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
			sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
		)
		op.create_index("ix_shared_library_notes_item_id", "shared_library_notes", ["item_id"])
		op.create_index("ix_shared_library_notes_author_owner", "shared_library_notes", ["author_owner"])


def downgrade() -> None:
	op.drop_table("shared_library_notes")
	op.drop_table("shared_library_items")
