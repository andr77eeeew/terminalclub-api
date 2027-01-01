from pathlib import Path

import pytest
from pydantic import ValidationError

from terminalclub_api.core.settings import Settings

ENV_VAR = "TERMINALCLUB_DOCS_ENABLED"
ENV_LOG_LEVEL = "TERMINALCLUB_LOG_LEVEL"
ENV_LOG_FORMAT = "TERMINALCLUB_LOG_FORMAT"


def test_docs_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_VAR, raising=False)

    settings = Settings(_env_file=None)

    assert settings.docs_enabled is False


def test_docs_enabled_read_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, "true")

    settings = Settings(_env_file=None)

    assert settings.docs_enabled is True


def test_invalid_docs_enabled_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, "banana")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_log_level_info_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(name=ENV_LOG_LEVEL, raising=False)

    settings = Settings(_env_file=None)

    assert settings.log_level == "INFO"


@pytest.mark.parametrize("log_level", ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"])
def test_valid_log_level_values_from_env(
    monkeypatch: pytest.MonkeyPatch,
    log_level: str,
) -> None:
    monkeypatch.setenv(name=ENV_LOG_LEVEL, value=log_level)

    settings = Settings(_env_file=None)

    assert settings.log_level == log_level


def test_invalid_log_level_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(name=ENV_LOG_LEVEL, value="TRACE")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_log_format_json_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(name=ENV_LOG_FORMAT, raising=False)

    settings = Settings(_env_file=None)

    assert settings.log_format == "json"


@pytest.mark.parametrize(
    "log_format",
    [
        "json",
        "console",
    ],
)
def test_valid_log_format_value_from_env(
    monkeypatch: pytest.MonkeyPatch,
    log_format: str,
) -> None:
    monkeypatch.setenv(name=ENV_LOG_FORMAT, value=log_format)

    settings = Settings(_env_file=None)

    assert settings.log_format == log_format


def test_invalid_log_format_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(name=ENV_LOG_FORMAT, value="xml")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_read_from_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(ENV_VAR, raising=False)
    (tmp_path / ".env").write_text(f"{ENV_VAR}=true\nFOO=bar\n")

    settings = Settings()

    assert settings.docs_enabled is True
