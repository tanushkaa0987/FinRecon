"""Security checks for environment-backed configuration."""

from finrecon.config import DatabaseConfig


def test_database_password_is_not_in_configuration_repr() -> None:
    config = DatabaseConfig(
        host="localhost",
        port=3306,
        database="finrecon",
        user="finrecon_user",
        password="sentinel-do-not-display",
    )

    assert config.password == "sentinel-do-not-display"
    assert "sentinel-do-not-display" not in repr(config)
