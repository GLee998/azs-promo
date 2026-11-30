"""participant name; toy redeemed by the client, no cashier

Кассиров больше нет: заявка сразу получает купон, игрушку клиент гасит сам на экране у кассы.
Новая колонка — имя участника. Старые заявки остаются без имени.

Revision ID: 0003
Revises: 0002
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('registrations') as b:
        b.add_column(sa.Column('name', sa.String(length=60), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('registrations') as b:
        b.drop_column('name')
