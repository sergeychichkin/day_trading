# Ticker-Only Five-Minute Backtest Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run a five-minute backtest by naming a ticker with published local data.

**Architecture:** Load common strategy defaults with per-table overrides. On the first ticker-only run, find a published cache pair and pass its identity through the same settings parser and replay validation used by explicit TOMLs.

**Tech Stack:** Python 3.13, TOML, SQLite, pytest.

**Spec:** [Ticker-only five-minute backtests](../specs/2026-12-03-ticker-only-backtest-design.md)

## Global Constraints

- Preserve current SPY settings exactly, including the configured RID limits and enabled exits.
- Use local published data only. Retain the existing single-instrument identity and session verification.
- Keep `--config` and the no-argument SPY default compatible. Reject an invocation supplying both a positional ticker and `--config`.

## Review Focus

- A partial ticker override must preserve its table's other common settings.
- A cached bundle with a later verified end wins over an older, longer bundle; equal end dates use the longer range.
- A raw, unpublished, wrong-ticker or incomplete bundle cannot create a ticker config.
- Existing ticker configs pin their data and survive reruns or concurrent first-run attempts.
- Unknown or malformed ticker input must not create a file or start a download.

### Task 1: Extract and load common settings

**Files:** `equity_backtest/backtest_5m.py`, `config/common.toml`, `config/SPY.toml`, `tests/test_backtest_5m.py`.

**Interfaces:** Keep `load_settings(path: Path) -> BacktestSettings`. Extract `_parse_settings(data: dict, path: Path) -> BacktestSettings` to resolve inheritance and apply existing validation. `load_settings` reads the TOML and calls it; first-run ticker setup passes parsed TOML text and the intended destination path.

- [x] Snapshot the effective settings from the existing `config/SPY.toml` before editing it.
- [x] Add `test_common_settings_inheritance`: a child overrides `entry1.max_days_in_rid_range` to `2` while keeping the common ATR buffer of `0.3`; confirm two ticker-relative cache paths resolve from the child. Add cases for missing common files, nested inheritance, identity fields in the common file, and invalid inherited settings. Run the tests and confirm that `extends` is not yet supported.
- [x] Implement single-level `extends` relative to the child TOML. Merge the common tables and child keys before existing validation, keeping `Decimal` numeric parsing. Common files may contain only existing strategy, exits, account and chart tables. Preserve standalone config behavior.
- [x] Move the current SPY strategy tables into `config/common.toml` and reference them from `config/SPY.toml`. Compare effective settings against the snapshot. Run the inheritance and existing runner config tests.

### Task 2: Find the published bundle and run by ticker

**Files:** `equity_backtest/backtest_5m.py`, `tests/test_backtest_5m.py`, `README.md`, `docs/five-minute-inputs.md`.

**Interfaces:** `_published_bundle(ticker: str, data_root: Path) -> tuple[int, Path, Path]` returns the verified contract ID, intraday file and daily file. `_new_ticker_config(ticker: str, config_path: Path, bundle: tuple[int, Path, Path]) -> str` produces a TOML document referencing `common.toml` and the selected pair.

- [x] Add `test_ticker_run_generates_and_reuses_config` using real published replay fixtures and the CLI. Verify the first run produces a report and config with the selected contract and both paths, and that a later candidate or custom override cannot change the existing config. Add `test_published_bundle_ranking` for different end dates, equal end dates and equal ranges; reject mismatched, incomplete and unpublished bundles. Add CLI checks for unknown or invalid ticker and conflicting `--config`, with no file created. Run these tests and confirm failure before implementation.
- [x] Implement `_published_bundle` over `data/etf_history/*/replay/<TICKER>/config.toml` and `data/stock_history/*/replay/<TICKER>/config.toml`. Read identity and cache paths from the publisher TOML and rank using SQLite publication metadata, after checking cache identities and paired daily input. Reuse the runner's existing identity and publication validation. Report malformed or unavailable candidates when none qualify. Use the replay's normal whole-session validation for the selected inputs.
- [x] Implement `_new_ticker_config`, then add the positional ticker to `main()`. Normalize lowercase ticker input and validate before constructing paths. Use an existing `config/<TICKER>.toml` directly after checking that it names the requested ticker. For a new ticker, resolve the generated TOML as if located at the destination, run the replay, then publish the config atomically without replacing another file. If a concurrent invocation creates it first, tell the user to rerun using that file. Print the discovered bundle and the new config path separately from the performance summary. Retain output safeguards.
- [x] Update the README and local input docs with `python -m equity_backtest.backtest_5m QQQ`, bundle precedence, how to override one setting, and how to use an explicit TOML for a different cache.
- [x] Run `python -m pytest -q` and `git diff --check`. Smoke-run the real QQQ ticker command into an unused HTML path and verify it pins the `2007-01-03` through `2026-11-27` bundle and reproduces the manual run's 91 closed trades and $126,618.95 net P&L if the SPY strategy settings have not changed.

**Review and verification:** Discovery now verifies the full published range before pinning even on a date-limited replay, skips malformed publication metadata, and protects inherited settings from report replacement. The first-run QQQ report matched the manual run byte for byte. The full suite had 448 passes and the known failure in `test_managed_scenario_defaults_and_daily_enable_switches`; that test passed separately with the historical SPY config.
