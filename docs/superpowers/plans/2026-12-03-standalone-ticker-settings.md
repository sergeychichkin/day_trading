# Standalone Ticker Settings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every ticker TOML independently editable while preserving the first-run ticker command.

**Architecture:** Use `config/common.toml` only when generating a new ticker file. Append the template's strategy tables to the generated identity and validate the resulting standalone TOML before saving it through the existing first-run path.

**Tech Stack:** Python, TOML, pytest.

**Spec:** [Standalone ticker settings](../specs/2026-12-03-standalone-ticker-settings-design.md)

## Global Constraints

- Convert all 17 ticker TOMLs under `config/` and preserve their effective settings and cache paths.
- Keep `config/common.toml` as a template for new tickers. Remove `extends` support.
- Preserve the existing local bundle discovery, replay validation, and safe config publication.

## Review Focus

- A ticker remains runnable after the template changes or is removed.
- A malformed, absent, or incompatible template cannot create a ticker config.
- A first-run ticker inherits the template's values through copying, including settings not explicitly overridden.
- An existing ticker edit or a concurrent first-run config must not be overwritten.
- Existing self-contained `--config` and default SPY invocations still work.

### Task 1: Generate and migrate standalone TOMLs

**Files:** `equity_backtest/backtest_5m.py`, `tests/test_backtest_5m.py`, `config/*.toml`, `README.md`, `docs/five-minute-inputs.md`.

**Interfaces:** Keep `load_settings(path: Path) -> BacktestSettings` and `_new_ticker_config(ticker: str, config_path: Path, bundle: tuple[int, Path, Path]) -> str`. The latter reads the sibling `common.toml` as the one-time template.

- [x] Capture the effective settings and identity for every ticker TOML before the conversion.
- [x] Update the CLI regression to assert that the generated TOML contains copied settings and no `extends`. Change and remove the template between runs; verify that an edited ticker value and a second untouched value remain unchanged. Add cases for missing and invalid templates that leave no config or report, and replace inheritance tests with a check that `extends` is rejected. Run the tests and confirm failure on the current implementation.
- [x] Change `_new_ticker_config` to validate the template contains only supported settings tables and append its text after the ticker and cache fields. Let the standalone parser validate the resulting TOML. Remove the inheritance merge and its runtime-only path handling. Keep the existing config publication and explicit config safeguards.
- [x] Replace `extends` in all 17 ticker TOMLs with the current template tables. Preserve existing identity fields and any local values. Compare the migrated files' resolved settings and paths against the snapshots.
- [x] Update README and local input docs: edit each ticker's copy independently; template changes affect only future files. Update the custom config example to use a standalone file.
- [x] Run focused ticker/config tests, `python -m pytest -q`, and `git diff --check`. Smoke-run an existing ticker with a standalone TOML and exercise a first-run ticker generation in a temporary directory using verified local data.

**Verification:** All 17 effective configurations and cache paths matched their pre-migration snapshots. The existing and first-run QQQ reports matched byte for byte, including a rerun after removing the temporary template. The full suite had 448 passes and the known SPY Exit 4 assertion; that assertion passed separately with the historical config.

**Deferred minor:** Invalid template values report the offending table or key, but may omit the template filename from the diagnostic.
