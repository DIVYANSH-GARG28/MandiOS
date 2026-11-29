"""OPT-02 persistent versioned product embeddings for scalable semantic retrieval."""

from alembic import op
import sqlalchemy as sa


revision = "5a1b2c3d4e5f"
down_revision = "4f6b127ac801"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_embeddings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("distributor_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("model_version", sa.String(length=120), nullable=False),
        sa.Column("text_digest", sa.String(length=64), nullable=False),
        sa.Column("embedding_dim", sa.Integer(), nullable=False),
        sa.Column("vector_blob", sa.LargeBinary(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["distributor_id"], ["distributors.id"]),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("product_id", "model_version", name="uq_product_embedding_version"),
    )
    op.create_index("ix_product_embeddings_id", "product_embeddings", ["id"], unique=False)
    op.create_index("ix_product_embeddings_distributor_id", "product_embeddings", ["distributor_id"], unique=False)
    op.create_index("ix_product_embeddings_product_id", "product_embeddings", ["product_id"], unique=False)
    op.create_index(
        "ix_prod_emb_tenant_version_prod",
        "product_embeddings",
        ["distributor_id", "model_version", "product_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_prod_emb_tenant_version_prod", table_name="product_embeddings")
    op.drop_index("ix_product_embeddings_product_id", table_name="product_embeddings")
    op.drop_index("ix_product_embeddings_distributor_id", table_name="product_embeddings")
    op.drop_index("ix_product_embeddings_id", table_name="product_embeddings")
    op.drop_table("product_embeddings")
