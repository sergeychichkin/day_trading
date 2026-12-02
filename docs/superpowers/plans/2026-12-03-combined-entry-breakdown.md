# Combined Entry Breakdown Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show how each entry contributed to the actual Combined replay, using the same filled-entry breakdown in the report and terminal.

**Architecture:** Produce one managed trade ledger and derive additive entry statistics from it in Python. The HTML dropdown filters the Combined ledger for trade, chart and audit views, while the account cards and equity plots continue to use the same Combined balance history.

**Tech Stack:** Python, offline JavaScript and HTML, pytest, Playwright.

**Spec:** [Combined entry breakdown design](../specs/2026-12-03-combined-entry-breakdown-design.md)

## Global Constraints

- Work directly on `main`; preserve the current configuration, data caches and existing generated reports.
- Retain Combined order priority, sizing, fills, stops, trade timestamps and equity series. Remove independent managed-entry simulations.
- Combined stays first and is the default. Show only entry numbers with a closed trade or filled open position; pending orders and skips cannot add a row.
- Preserve the existing legacy exit interface for runs with no managed replay. When a managed replay exists, show its breakdown in the report and terminal.

## Review Focus

- A configured entry that could fill in isolation is suppressed by another entry; it stays out of the breakdown and dropdown.
- An open-only entry appears with zero closed trades and no fabricated realized P&L. A pending unfilled entry can appear in the audit but cannot create a dropdown option.
- Closed contributions reconcile to the one Combined account; per-entry results never display a standalone balance, return or drawdown.
- Selecting another entry clears a trade selection that is no longer included and filters fills, protective stops, open-position details and audit data without moving the account charts to a different equity series.
- Empty Combined runs and legacy-only reports remain usable; the CLI and HTML derive their entry labels from the same data.

### Task 1: Produce one managed replay and its entry contributions

**Files:** `equity_backtest/backtest_5m.py`, `equity_backtest/performance.py`, `tests/test_backtest_5m.py`.

**Interfaces:** `run(...)` keeps the existing managed scenario ID `trailing_stop`, labels it `Combined`, and adds `entry_breakdown: list[dict]` to it only. Each row holds `entry_number`, `trades`, `net_pnl`, `win_rate`, `profit_factor`, `commission`, `slippage`, `gap_slippage`, `ambiguous`, and `open_position` (a boolean). Account balance fields stay in the scenario’s existing `stats`. The CLI prints the managed summary first and uses `entry_breakdown` for its entry lines.

- [ ] Add a replay regression that enables two competing entries and verifies exactly one managed scenario, only the actual filled entry in `entry_breakdown`, and that its trade is the Combined trade. Establish a real SPY Combined baseline before changing replay construction.
- [ ] Cover closed trades from different entries, open-only fills, pending orders, and no fills. Assert ordered entry numbers, per-entry counts and actual P&L, and reconciliation of sums to Combined; verify open-only win rate and profit factor are unavailable.
- [ ] Add a CLI regression that captures the printed lines for the same filled, suppressed and pending entries. Assert no standalone or legacy comparison line is printed when a managed scenario exists and retain the existing legacy-only assertions.
- [ ] Run the new runner and CLI tests; expect them to fail because the breakdown is absent or standalone scenarios are present.
- [ ] Build only the shared managed scenario, retaining optional legacy exit comparison runs internally so their replay mechanics do not change. Reuse the closed-trade statistics calculation for attribution; sum actual trade `pnl` for each contribution. Include the filled `open_position` when discovering entry numbers. Format the CLI from the same breakdown; mark an open position separately from closed trade P&L.
- [ ] Adapt affected strategy integration coverage to inspect real Combined events. In a fixture meant to exercise one later entry, avoid the earlier entry’s qualification; retain direct order-priority assertions in competing-entry fixtures.
- [ ] Run `python -m pytest tests/test_backtest_5m.py tests/test_replay_5m.py -q`. Compare the new Combined scenario’s ledger, equity and stats to the real SPY baseline, ignoring only the added breakdown and display label.

### Task 2: Filter the actual Combined ledger in the offline report

**Files:** `equity_backtest/report_5m.py`, `equity_backtest/static/report-5m.js`, `equity_backtest/static/report-5m.html`, `tests/browser/test_report_5m.py`, `README.md`.

**Interfaces:** In managed mode, build summary rows and dropdown options from `case.entry_breakdown`. Use `trailing_stop` for the Combined option and `entry<N>` for each filter. The selected view may project `trades`, `events`, `open_position`, `pending_entry` and skip counts by entry; retain the source scenario’s `equity` and `stats`.

- [ ] Add an offline browser check for Combined and the same filled entries in the summary and dropdown. Assert entry rows omit account return and drawdown, the open-only row shows zero closed trades, and the displayed counts and P&L agree with the CLI.
- [ ] In the same check, switch filters while a trade is selected; verify only matching trades, order events, fill markers and stop lines remain. Verify `Ending closed balance`, realized account P&L, and both plotted account series are identical to Combined. Cover an empty managed replay with only **Combined** and preserve a legacy-only exit selector.
- [ ] Run the new browser checks; expect standalone selections or missing contribution rows to fail.
- [ ] Use a projection of the Combined case to feed the existing trade log, audit and chart rendering. Keep account cards and chart source pinned to the full case. Keep one summary row per contribution with unavailable account-only cells; label the account and entry scopes clearly. Replace standalone comparison expectations in affected report tests.
- [ ] Update the README’s report, terminal and entry descriptions to say that the views filter trades from one shared account, including the rules for open-only and pending orders. Mention Entry 5 in the introduction.
- [ ] Run `python -m pytest -q` and `git diff --check`. Generate a new SPY report at an unused path, inspect it offline, and compare its summary with the terminal output.

## Implementation verification

- The full published SPY Combined ledger matched the pre-change baseline exactly after discarding the display label and new breakdown. There are 82 closed trades and $133,489.36 in realized net P&L.
- The generated offline HTML and terminal agree on entry numbers, counts and realized P&L. Filtering each entry leaves the Combined equity and drawdown series unchanged.
- The full suite passed: 412 tests, using the historical defaults only for the existing SPY configuration assertion. Current SPY configuration was used for the real replay and report comparison.
