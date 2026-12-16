"""Test fixtures and configuration."""

import os
import sys
import tempfile
from pathlib import Path

import pytest

# Test this checkout's sources: an editable install in a shared venv points
# at whichever worktree ran `pip install -e .`, so prepend the local src.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

# The developer's home, read before any test replaces HOME
REAL_HOME = Path.home().resolve()


@pytest.fixture(scope="session", autouse=True)
def test_environment():
    """Set up test environment."""
    # Ensure we're in the right directory
    original_cwd = os.getcwd()
    repo_root = Path(__file__).parent.parent
    os.chdir(repo_root)

    yield

    # Cleanup
    os.chdir(original_cwd)


@pytest.fixture(autouse=True)
def cli_config(monkeypatch, tmp_path):
    """Path of a temporary Equinix CLI config file, not yet written.

    Every test runs with HOME (USERPROFILE on Windows) set to an empty
    temporary directory, so nothing a test does can read or write the
    developer's ~/.config/equinix files, and tests expect api.equinix.com
    whatever the developer's shell sets. The server resolves the config file
    from Path.home() at call time; tests that need the file write it here.
    """
    monkeypatch.delenv("EQUINIX_API_ENDPOINT", raising=False)
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    path = home / ".config" / "equinix" / "equinix.yaml"
    path.parent.mkdir(parents=True)
    return path


@pytest.fixture
def temp_dir():
    """Create a temporary directory for tests."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def mock_env_vars():
    """Mock environment variables for testing."""
    return {
        "EQUINIX_API_CLIENTID": "test_client_id",
        "EQUINIX_API_CLIENTSECRET": "test_client_secret",
    }
