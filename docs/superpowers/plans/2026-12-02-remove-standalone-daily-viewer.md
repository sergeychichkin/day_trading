# Standalone Daily Viewer Removal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the standalone U.S. stock and ETF daily viewer and Yahoo refresh CLI while preserving replay results and the report’s offline daily chart.

**Architecture:** Move the daily data adapter, indicators, and chart assets used by the report into `equity_backtest`. Delete the standalone page, server and refresh command after the report no longer imports them.

**Tech Stack:** Python, setuptools, standalone JavaScript, pytest, Playwright.

**Spec:** [Standalone daily viewer removal design](../specs/2026-12-02-remove-standalone-daily-viewer-design.md)

## Global Constraints

- Work on `remove-standalone-daily-viewer` in a separate worktree. Compare it against `main` without editing its runtime files, caches or generated reports.
- Keep strategy and report settings, inputs, fingerprints, output payload shapes and offline behavior.
- Preserve the legacy SPY viewer in `qqq_viewer` and existing independent acquisition commands.

## Review Focus

- A generated report must contain its daily JavaScript, markup and CSS in a wheel installation as well as an editable install.
- An old or incomplete Yahoo snapshot must still yield the same valid candles, missing-date notices and indicator resets.
- RID must remain visible, and daily fill/exit markers, protective stops and five-minute navigation must continue working.
- Test fixtures or helper imports must not reintroduce the retired package.
- Remove active links and instructions for the generic viewer while keeping unrelated data workflows and dated records for retained features.

### Task 1: Move the daily report code and establish parity

**Files:** `equity_viewer/report_data.py`, `equity_viewer/indicators.py`, `equity_viewer/chart_assets.py`, `equity_viewer/static/daily-chart.{html,js}`, `equity_viewer/static/daily.css`, `equity_backtest/backtest_5m.py`, `equity_backtest/report_5m.py`, `tests/test_backtest_5m.py`, `tests/browser/test_report_5m.py`, `tests/test_equity_viewer_server.py`.

**Interfaces:** `equity_backtest.report_data.daily_report_snapshot(...)` keeps its existing arguments, validation and result shape. The report writer embeds `equity_backtest/static/daily-chart.html`, `daily-chart.js` and `daily.css` using the existing `daily-` IDs. Move reusable test data and indicator tests into `tests/test_daily_report_data.py`.

- [x] Before editing runtime code, capture a SPY replay result and daily chart payload with the existing local config and a fixed, available date interval. Use this as the comparison baseline; record the selected dates and do not overwrite an existing report.
- [x] Adapt `test_report_daily_chart_matches_viewer_and_is_embedded_separately` to assert equivalent retained enrichment output with custom periods and a gap without calling the viewer-specific loader. Update imports for the new report dependency; verify that they fail before the move.
- [x] Move report data preparation and indicators under `equity_backtest`, bringing over the ISO date and finite-value validation that the report uses. Update both Python consumers. Move the three retained assets into the already-packaged backtest static directory. The report is their only retained consumer; remove toggle-only and viewer-only initialization branches where the report never takes them.
- [x] Keep indicator tests for strict one-cent RID boundaries, the 25-session reset, missing sessions, custom periods and zero denominators. Replace fixture imports in the backtest and report browser tests. Run the retained unit and report browser tests; compare the complete baseline replay payload to the result after the move using identical inputs.

### Task 2: Remove the standalone feature and verify packaging

**Files:** remaining `equity_viewer` modules and assets, `pyproject.toml`, `README.md`, `EGM.md`, `qqq_viewer/EGM.md`, `equity_backtest/static/vendor/EGM.md`, the 2026-11-29 standalone viewer design and plan, `tests/test_equity_viewer_daily.py`, `tests/test_equity_viewer_server.py`, `tests/browser/test_equity_viewer_chart.py`.

**Interfaces:** No public `equity_viewer` module, route or command remains. `python -m equity_backtest.backtest_5m` and the legacy SPY and acquisition commands keep their existing interfaces.

- [x] Remove the standalone package, package metadata, viewer-only tests and feature-only design and plan. Remove the README’s standalone-viewer section and fix active links and references. Keep the documentation for the report’s **1 day** view.
- [x] Build a wheel in temporary storage and install it outside the source tree. Assert the wheel contains the daily chart assets under `equity_backtest` and no `equity_viewer` package. Use the installed runner to generate an offline report from the SPY caches and check that the daily view loads.
- [x] Run the retained suite, including the browser tests, legacy SPY viewer and acquisition coverage. Verify the legacy commands still resolve and run `git diff --check`.

## Comparison results

- The complete SPY replay payload, including the daily chart, matched `main` at `52f7602` for the full published interval (2008-05-05 through 2026-11-24). SHA-256: `301f6ebab44d43a7e258de33f332fd63c31f6900ad4ba5ea943972c99116f2e9`.
- For the 2025 replay, `main`, the branch and the installed wheel produced identical pixels in the five-minute view, daily view and restored five-minute exit view. The installed-wheel HTML matched the branch-source HTML byte for byte.
- The committed SPY exit overrides cause the existing shipped-default assertion to fail on both branches. All 422 retained tests passed when that one assertion was supplied the historical default config in temporary storage.
