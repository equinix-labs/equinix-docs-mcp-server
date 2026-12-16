"""Guard: tests must never reach the developer's real home directory."""

from pathlib import Path

from conftest import REAL_HOME

from equinix_docs_mcp_server.config import equinix_cli_config_path


def test_home_is_temporary(tmp_path):
    """Path.home() points into this test's temporary directory."""
    home = Path.home().resolve()
    assert home != REAL_HOME
    assert home.is_relative_to(tmp_path.resolve())


def test_cli_config_path_is_temporary(cli_config, tmp_path):
    """The server's config path is the fixture's, never the real file."""
    path = equinix_cli_config_path().resolve()
    assert path == cli_config.resolve()
    assert path.is_relative_to(tmp_path.resolve())
    assert not path.is_relative_to(REAL_HOME / ".config")
