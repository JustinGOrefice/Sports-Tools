from pathlib import Path

import pytest

from sports_tools.config import (
    default_cache_dir,
    default_data_dir,
    load_settings,
    read_env_file,
)


def test_read_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "# a comment",
                "",
                "SLEEPER_USERNAME=test_manager",
                'QUOTED="two words"',
                "SINGLE='single quoted'",
                "export EXPORTED = spaced ",
                "EMPTY=",
                "# COMMENTED=out",
                "not a setting",
            ]
        ),
        encoding="utf-8",
    )

    assert read_env_file(env_file) == {
        "SLEEPER_USERNAME": "test_manager",
        "QUOTED": "two words",
        "SINGLE": "single quoted",
        "EXPORTED": "spaced",
        "EMPTY": "",
    }


def test_a_missing_env_file_gives_no_settings(tmp_path: Path) -> None:
    assert read_env_file(tmp_path / "absent.env") == {}


def test_settings_come_from_the_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"SLEEPER_USERNAME=from_file\nSPORTS_TOOLS_CACHE_DIR={tmp_path / 'cache'}\n",
        encoding="utf-8",
    )

    settings = load_settings({}, env_file)

    assert settings.sleeper_username == "from_file"
    assert settings.cache_dir == tmp_path / "cache"


def test_the_environment_takes_precedence_over_the_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("SLEEPER_USERNAME=from_file\n", encoding="utf-8")

    settings = load_settings({"SLEEPER_USERNAME": "from_environment"}, env_file)

    assert settings.sleeper_username == "from_environment"


def test_an_empty_username_counts_as_unset(tmp_path: Path) -> None:
    assert load_settings({"SLEEPER_USERNAME": ""}, tmp_path / "absent.env").sleeper_username is None


def test_settings_default_to_the_process_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SLEEPER_USERNAME", "from_process")
    monkeypatch.setenv("SPORTS_TOOLS_CACHE_DIR", str(tmp_path / "cache"))

    settings = load_settings()

    assert settings.sleeper_username == "from_process"
    assert settings.cache_dir == tmp_path / "cache"


def test_default_cache_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")

    assert default_cache_dir({"LOCALAPPDATA": str(tmp_path / "local")}) == (
        tmp_path / "local" / "sports-tools" / "cache"
    )
    assert default_cache_dir({"XDG_CACHE_HOME": str(tmp_path / "xdg")}) == (
        tmp_path / "xdg" / "sports-tools"
    )
    assert default_cache_dir({}) == tmp_path / "home" / ".cache" / "sports-tools"


def test_default_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")

    assert default_data_dir({"LOCALAPPDATA": str(tmp_path / "local")}) == (
        tmp_path / "local" / "sports-tools" / "data"
    )
    assert default_data_dir({"XDG_DATA_HOME": str(tmp_path / "xdg")}) == (
        tmp_path / "xdg" / "sports-tools"
    )
    assert default_data_dir({}) == tmp_path / "home" / ".local" / "share" / "sports-tools"


def test_the_data_directory_is_outside_the_repository_unless_moved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    absent = tmp_path / "absent.env"

    assert load_settings({}, absent).data_dir == (
        tmp_path / "home" / ".local" / "share" / "sports-tools"
    )
    assert load_settings({"SPORTS_TOOLS_DATA_DIR": str(tmp_path / "kept")}, absent).data_dir == (
        tmp_path / "kept"
    )


def test_the_odds_api_key_is_read_and_kept_out_of_the_repr(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("ODDS_API_KEY=synthetic-key\n", encoding="utf-8")

    settings = load_settings({}, env_file)

    assert settings.odds_api_key == "synthetic-key"
    assert "synthetic-key" not in repr(settings)


def test_the_odds_api_key_is_optional(tmp_path: Path) -> None:
    assert load_settings({}, tmp_path / "absent.env").odds_api_key is None
    assert load_settings({"ODDS_API_KEY": ""}, tmp_path / "absent.env").odds_api_key is None


def test_the_promotions_file_defaults_to_the_working_directory(tmp_path: Path) -> None:
    assert load_settings({}, tmp_path / ".env").promos_file == Path("promos.toml")


def test_the_promotions_file_can_be_moved(tmp_path: Path) -> None:
    settings = load_settings({"SPORTS_TOOLS_PROMOS_FILE": str(tmp_path / "mine.toml")}, tmp_path)

    assert settings.promos_file == tmp_path / "mine.toml"


def test_the_bet_log_and_the_bankroll_rules_default_to_the_working_directory(
    tmp_path: Path,
) -> None:
    settings = load_settings({}, tmp_path / ".env")

    assert settings.bets_file == Path("bets.csv")
    assert settings.bankroll_file == Path("bankroll.toml")


def test_the_bet_log_and_the_bankroll_rules_can_be_moved(tmp_path: Path) -> None:
    settings = load_settings(
        {
            "SPORTS_TOOLS_BETS_FILE": str(tmp_path / "log.csv"),
            "SPORTS_TOOLS_BANKROLL_FILE": str(tmp_path / "rules.toml"),
        },
        tmp_path / ".env",
    )

    assert settings.bets_file == tmp_path / "log.csv"
    assert settings.bankroll_file == tmp_path / "rules.toml"


def test_the_projection_source_is_the_baseline_unless_set(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("SPORTS_TOOLS_PROJECTIONS= Model \n", encoding="utf-8")

    assert load_settings({}, tmp_path / "absent.env").projection_source == "baseline"
    assert load_settings({"SPORTS_TOOLS_PROJECTIONS": ""}, env_file).projection_source == "baseline"
    # The name is read whatever its case, and checked where it is used.
    assert load_settings({}, env_file).projection_source == "model"
    assert load_settings({"SPORTS_TOOLS_PROJECTIONS": "magic"}, env_file).projection_source == (
        "magic"
    )
