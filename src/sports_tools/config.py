"""Settings, read from the environment and from a `.env` file. `.env.example` lists them."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

APP_DIR = "sports-tools"


@dataclass(frozen=True)
class Settings:
    sleeper_username: str | None
    cache_dir: Path
    # The key for The Odds API. It is a secret, so it is left out of the settings' repr.
    odds_api_key: str | None = field(default=None, repr=False)
    # The promotions the owner has entered. They describe real accounts, so git ignores it.
    promos_file: Path = Path("promos.toml")


def read_env_file(path: Path) -> dict[str, str]:
    """The `NAME=value` lines of a file. A missing file gives no settings."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    values = {}
    for raw in lines:
        line = raw.strip().removeprefix("export ")
        name, separator, value = line.partition("=")
        if not separator or line.startswith("#"):
            continue
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[name.strip()] = value
    return values


def default_cache_dir(environ: Mapping[str, str]) -> Path:
    """The user's cache directory for this tool, which is outside the repository."""
    if local_app_data := environ.get("LOCALAPPDATA"):
        return Path(local_app_data) / APP_DIR / "cache"
    if xdg_cache_home := environ.get("XDG_CACHE_HOME"):
        return Path(xdg_cache_home) / APP_DIR
    return Path.home() / ".cache" / APP_DIR


def load_settings(
    environ: Mapping[str, str] | None = None, env_file: Path | None = None
) -> Settings:
    """Read the settings. The environment takes precedence over the `.env` file."""
    environ = os.environ if environ is None else environ
    values = {**read_env_file(env_file or Path(".env")), **environ}
    cache_dir = values.get("SPORTS_TOOLS_CACHE_DIR")
    promos_file = values.get("SPORTS_TOOLS_PROMOS_FILE")
    return Settings(
        sleeper_username=values.get("SLEEPER_USERNAME") or None,
        cache_dir=Path(cache_dir) if cache_dir else default_cache_dir(environ),
        odds_api_key=values.get("ODDS_API_KEY") or None,
        promos_file=Path(promos_file) if promos_file else Path("promos.toml"),
    )
