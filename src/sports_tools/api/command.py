"""The serve command: run the web service on this machine."""

import argparse
import ipaddress
from pathlib import Path

import uvicorn

from sports_tools.api.app import LOCAL_HOSTS, create_app
from sports_tools.api.engine import Engine
from sports_tools.config import Settings

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000

# Where `npm run build` leaves the web app, from the top of the repository.
DEFAULT_WEB_DIR = Path("web/dist")

OPEN_WARNING = (
    "warning: the service has no login. With --host {host}, anyone who can reach this "
    "machine on port {port} can read your leagues. Use it only on a network you trust."
)


def add_serve_command(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    serve = commands.add_parser(
        "serve",
        help="run the web app on this machine, at http://127.0.0.1:8000 unless told otherwise",
    )
    serve.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help="the address to listen on (default: %(default)s, which only this machine can "
        "reach). The service has no login, so any other address opens your leagues to "
        "whoever can reach it",
    )
    serve.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help="the port to listen on (default: %(default)s)",
    )
    serve.add_argument(
        "--web-dir",
        type=Path,
        default=DEFAULT_WEB_DIR,
        metavar="DIR",
        help="the built web app (default: %(default)s, which `npm --prefix web run build` "
        "writes). Without it the service still answers under /api",
    )


def is_local(host: str) -> bool:
    """Whether an address to listen on can only be reached from this machine."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def allowed_hosts(host: str) -> list[str]:
    """The host names requests may ask for when the service listens on `host`.

    On this machine alone, only its local names. On any other address the service is
    reached by names it cannot know in advance, so every name is allowed.
    """
    return list(LOCAL_HOSTS) if is_local(host) else ["*"]


def run_serve(args: argparse.Namespace, settings: Settings) -> int:
    """Run the service until it is stopped."""
    if not is_local(args.host):
        print(OPEN_WARNING.format(host=args.host, port=args.port))
    if not (args.web_dir / "index.html").is_file():
        print(
            f"The web app has not been built in {args.web_dir}, so only /api will answer. "
            "Build it with: npm --prefix web ci && npm --prefix web run build"
        )
    app = create_app(Engine(settings), web_dir=args.web_dir, allowed_hosts=allowed_hosts(args.host))
    uvicorn.run(app, host=args.host, port=args.port)
    return 0
