"""tenant timezone: zona horaria del negocio"""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('tenants') as batch_op:
        batch_op.add_column(
            sa.Column('timezone', sa.String(length=64), nullable=False, server_default='America/Lima')
        )


def downgrade():
    with op.batch_alter_table('tenants') as batch_op:
        batch_op.drop_column('timezone')
