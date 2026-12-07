"""Backup embeddings: chunks.embedding_local, and chunks.embedding may wait for the primary provider.

Revision ID: 0004
Revises: 0003
"""
import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("chunks", "embedding", nullable=True)
    op.add_column("chunks", sa.Column("embedding_local", pgvector.sqlalchemy.vector.VECTOR(dim=384), nullable=True))
    op.create_index("ix_chunks_embedding_local", "chunks", ["embedding_local"], postgresql_using="hnsw",
                    postgresql_with={"m": 16, "ef_construction": 64},
                    postgresql_ops={"embedding_local": "vector_cosine_ops"})


def downgrade() -> None:
    op.drop_index("ix_chunks_embedding_local", table_name="chunks")
    op.drop_column("chunks", "embedding_local")
    op.execute("DELETE FROM chunks WHERE embedding IS NULL")
    op.alter_column("chunks", "embedding", nullable=False)
