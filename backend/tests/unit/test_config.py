from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import BACKEND_DIR, Settings

VARIABLES = [name.upper() for name in Settings.model_fields]


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Las pruebas no dependen del .env ni de las variables de quien las ejecuta."""
    for name in VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", None)


def test_real_accounts_need_permission_by_default() -> None:
    assert Settings().allow_real_account is False


def test_the_old_mode_setting_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    """Un `.env` de antes puede tenerla todavía."""
    monkeypatch.setenv("TRADING_MODE", "simulado")

    assert "trading_mode" not in Settings().model_dump()


def test_default_address_is_local_and_avoids_original_port() -> None:
    settings = Settings()

    assert (settings.host, settings.port) == ("127.0.0.1", 8010)


def test_values_come_from_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("ALLOW_REAL_ACCOUNT", "true")
    monkeypatch.setenv("PORT", "9000")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    settings = Settings()

    assert settings.allow_real_account is True
    assert settings.port == 9000
    assert settings.data_dir == tmp_path


def test_env_file_wins_over_inherited_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("ALLOW_REAL_ACCOUNT=false\n", encoding="utf-8")
    monkeypatch.setenv("ALLOW_REAL_ACCOUNT", "true")
    monkeypatch.setenv("PORT", "9000")
    monkeypatch.setitem(Settings.model_config, "env_file", env_file)

    settings = Settings()

    assert settings.allow_real_account is False
    assert settings.port == 9000


@pytest.mark.parametrize(
    ("name", "value"), [("ALLOW_REAL_ACCOUNT", "quizá"), ("ALLOW_REAL_ACCOUNT", ""), ("PORT", "0"), ("SYMBOL", " ")]
)
def test_invalid_values_are_rejected(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        Settings()


def test_symbols_are_normalized_without_repeats(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYMBOL", " xauusd ")
    monkeypatch.setenv("EXTRA_SYMBOLS", "eurusd, XAUUSD,,btcusd")

    assert Settings().symbols == ("XAUUSD", "EURUSD", "BTCUSD")


def test_extra_symbols_can_be_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXTRA_SYMBOLS", "")

    assert Settings().symbols == ("XAUUSD",)


def test_relative_data_dir_starts_at_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_DIR", "../data")

    assert Settings().data_dir == BACKEND_DIR.parent / "data"


def test_metatrader_password_is_never_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MT5_LOGIN", " 12345678 ")
    monkeypatch.setenv("MT5_PASSWORD", "inventada")

    settings = Settings()

    assert settings.mt5_login == 12345678
    assert settings.mt5_password is not None
    assert settings.mt5_password.get_secret_value() == "inventada"
    assert "inventada" not in f"{settings} {settings!r} {settings.model_dump()}"

    monkeypatch.setenv("MT5_LOGIN", "cuenta")
    with pytest.raises(ValidationError) as error:
        Settings()
    assert "inventada" not in str(error.value)


def test_example_file_matches_settings_and_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    example = BACKEND_DIR / ".env.example"
    names = {
        line.split("=", 1)[0] for line in example.read_text(encoding="utf-8").splitlines() if line and line[0] != "#"
    }
    defaults = Settings()
    monkeypatch.setitem(Settings.model_config, "env_file", example)

    assert names == {name.upper() for name in Settings.model_fields}
    assert Settings() == defaults


def test_allowed_hosts_are_separated_by_commas(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings().allowed_hosts == ()
    monkeypatch.setenv("ALLOWED_HOSTS", "192.168.1.20, mi-pc")
    assert Settings().allowed_hosts == ("192.168.1.20", "mi-pc")
