import pytest
from alembic import command

from tests.conftest import alembic_config

pytestmark = pytest.mark.integration


def test_models_match_migrations(migrated_db: None) -> None:
    """Fails if a model was changed without writing a migration."""
    command.check(alembic_config())
