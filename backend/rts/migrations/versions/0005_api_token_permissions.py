"""api token permissions: trigger, read and read logs

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Existing tokens keep doing exactly what they did: trigger only.
    for name, default in (
        ("can_trigger", sa.true()),
        ("can_read", sa.false()),
        ("can_read_logs", sa.false()),
    ):
        op.add_column(
            "api_tokens", sa.Column(name, sa.Boolean(), nullable=False, server_default=default)
        )


def downgrade() -> None:
    # A read-only token must not come back as a trigger token in the previous version.
    op.execute(
        sa.text(
            "UPDATE api_tokens SET revoked_at = CURRENT_TIMESTAMP "
            "WHERE NOT can_trigger AND revoked_at IS NULL"
        )
    )
    for name in ("can_read_logs", "can_read", "can_trigger"):
        op.drop_column("api_tokens", name)
