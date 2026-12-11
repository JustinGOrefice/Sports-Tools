# Agent guide

Instructions for coding agents (Claude Code, Copilot, Codex and others) working in this
repository. Humans are welcome to read it too.

## Commands

```bash
uv sync                               # install the project and dev tools into .venv
uv run ruff check --fix && uv run ruff format
uv run mypy                           # strict
uv run pytest                         # 80% coverage floor
uv run pre-commit run --all-files     # ruff, mypy, the secret scan and file checks; not the tests

npm --prefix web ci                   # install the web app's packages into web/node_modules
npm --prefix web run lint && npm --prefix web run typecheck
npm --prefix web test                 # vitest
npm --prefix web run build            # the web app, into web/dist
```

Use `uv add <pkg>` / `uv add --dev <pkg>` to change dependencies; never edit `uv.lock` by
hand or use pip. Run ruff, mypy and pytest before calling a change done, and say so if any
of them fail. For a change under `web/`, run its lint, type check, tests and build as well.
Change its dependencies with `npm --prefix web install <pkg>`, pinned to an exact version.

## Conventions

- Code lives in `src/sports_tools/`, tests in `tests/`, mirroring module names.
- The web app lives in `web/src/`, with each test beside the file it tests. It only shows
  what the service answers: wording and figures come from the engine, not the front end.
- Add or update tests with every behaviour change. Keep coverage at or above 80%.
- Type everything; mypy runs in strict mode. Prefer fixing a type error to `# type: ignore`.
- Don't silence a ruff rule inline without a short reason; add per-file ignores in
  `pyproject.toml` only when a whole file needs it.
- Update README.md when setup, commands or behaviour that users see change.

## Legal and compliance

The owner requires this project to follow the law, and the repository is public. `ROADMAP.md`
has the full rules and the reason for each. In short:

- Never write code that logs in to, scrapes or places bets on a sportsbook, or that stores
  sportsbook credentials.
- The tool is for the owner's own accounts. Don't add features for betting on behalf of anyone
  else or for running more than one account at a book.
- Use only documented data sources, within their terms and licences. Read the terms before
  adding a source, and don't call undocumented endpoints unless the terms allow it.
- Never commit real data: league or league-mate names, bet records or responses from a data
  provider. Test fixtures are synthetic.
- Don't add team, league or sportsbook logos, affiliate links or public betting picks.
- If a task seems to conflict with these rules, with a law or with a provider's terms, stop
  and ask the owner.

## Git and GitHub

- `main` is protected. Work on a branch and open a pull request; it is squash-merged.
- Claude reviews each pull request, and merging needs its approval and every thread
  resolved. When you fix a finding, reply on its thread with what changed and in which
  commit, then resolve it. When you decline one, or it needs the owner's decision, reply
  with why and leave it open.
- Commit as the GitHub noreply address already set in the local git config. Don't commit
  under a personal email address.
- Never commit secrets. `.env` is ignored; document new variables in `.env.example`.
  gitleaks runs on commit and in CI.
- Don't merge pull requests or change repository settings unless asked.
