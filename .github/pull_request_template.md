## What and why

<!-- What does this change, and why is it needed? Link any issue: "Closes #123". -->

## How it was tested

<!-- Commands run, output, screenshots for anything visual. -->

## Checklist

- [ ] `uv run pre-commit run --all-files` passes
- [ ] `uv run pytest` passes (pre-commit runs the tests only on push)
- [ ] For a change under `web/`: `npm --prefix web run lint`, `typecheck`, `test` and `build` pass
- [ ] Tests added or updated for behaviour changes
- [ ] README updated if setup or behaviour changed
