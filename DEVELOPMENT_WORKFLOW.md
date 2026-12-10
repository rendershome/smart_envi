# Development workflow

Set up the tools first: see [Development](README.md#development) in the README.

## Making a change

1. Branch from `main`:

   ```bash
   git switch main && git pull
   git switch -c fix/short-description
   ```

2. Make the change, with a test that fails without it.
3. Run the tests and check for mistakes:

   ```bash
   scripts/test
   ~/.venvs/smart_envi/bin/ruff check --no-fix --select F custom_components
   ```

   `scripts/lint` reformats every file in the repository, so don't mix it with other changes.

4. Open a pull request into `main`. GitHub runs three checks: Tests, Hassfest and HACS Action.

Remaining work is listed in [TODO.md](TODO.md).

## Releasing

Marketplace offers users the latest GitHub release.

1. Pick the version number: `X.0.0` for breaking changes, `0.X.0` for new features, `0.0.X` for fixes.
2. Set it in `custom_components/smart_envi/manifest.json` and `pyproject.toml`.
3. Write `RELEASE_NOTES_vX.Y.Z.md`, for the people who use the integration.
4. Commit and push to `main`, and wait for the three checks to pass.
5. Create the release:

   ```bash
   gh release create vX.Y.Z -R OWNER/smart_envi --target main \
     --title "vX.Y.Z - Short title" --notes-file RELEASE_NOTES_vX.Y.Z.md
   ```

   Always give `-R`. In a clone of a fork, `gh` can pick the original repository instead.
