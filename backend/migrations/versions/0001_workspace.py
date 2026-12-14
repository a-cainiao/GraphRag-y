"""Adopt existing databases without claiming unowned conversations."""
from alembic import op
import sqlalchemy as sa

revision = "0001_workspace"
down_revision = None


def upgrade():
    op.add_column("conversations", sa.Column("owner_hash", sa.String(64), nullable=True))
    op.create_index("ix_conversations_owner_hash", "conversations", ["owner_hash"])
    op.add_column("messages", sa.Column("status", sa.String(16), nullable=False, server_default="complete"))
    op.execute("UPDATE messages SET status='cancelled' WHERE role='assistant' AND content=''")
    op.create_table("runtime_settings",
                    sa.Column("name", sa.String(64), primary_key=True),
                    sa.Column("value", sa.JSON(), nullable=False))
    op.create_table("relation_evidence",
                    sa.Column("relation_id", sa.Integer(), sa.ForeignKey("relations.id", ondelete="CASCADE"), primary_key=True),
                    sa.Column("chunk_id", sa.Integer(), sa.ForeignKey("chunks.id", ondelete="CASCADE"), primary_key=True),
                    sa.Column("description", sa.String(500), nullable=False))
    op.create_index("ix_relation_evidence_chunk_id", "relation_evidence", ["chunk_id"])


def downgrade():
    op.drop_table("relation_evidence")
    op.drop_table("runtime_settings")
    op.drop_column("messages", "status")
    op.drop_index("ix_conversations_owner_hash", table_name="conversations")
    op.drop_column("conversations", "owner_hash")
