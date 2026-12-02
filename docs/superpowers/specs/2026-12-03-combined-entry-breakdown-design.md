# Report actual Combined trades by entry

## Replay and breakdown

- Use one managed replay with a shared account. Each entry keeps its existing order priority, sizing and exit rules. Replace standalone entry runs with a breakdown of the actual fills in this replay.
- The Executive Performance Summary and the `equity_backtest.backtest_5m` terminal output show **Combined** and a row for each entry number that filled in that replay. Sort entry rows by entry number. An entry with a filled position still open appears with zero closed trades if it has not closed any; identify the open position separately from realized results. Signals, skipped orders and pending unfilled orders do not qualify an entry for a row.
- Entry rows report their actual closed-trade P&L, trade count, win rate, profit factor, costs and ambiguity count. These rows are contributions to one account. Account balance, return and drawdown belong to Combined only. When a managed replay has no fills, show only the Combined total.
- Preserve explicitly configured legacy exit comparisons for runs without a managed replay. When a managed replay is present, its breakdown is the report and terminal view.

## Dropdown and charts

- The **Entry** dropdown lists **Combined** first, followed by the same filled entry numbers in the summary. **Combined** opens by default.
- Selecting an entry filters the executed trades, price-chart markers and stop lines, open-position details and order audit by that entry number. Use the Combined trade records so original fills, sizes and timestamps are preserved. Entry selection does not change the simulated account, summary account cards, closed-balance chart or drawdown chart.

## Approaches

- Build the breakdown from the shared replay’s ledger, and use the dropdown as a filter over that ledger. Keep the Combined equity and drawdown charts in every entry view. This is the selected approach.
- Keep standalone replays or create separate per-entry balance curves. Standalone trades may never occur in Combined, and a contribution curve does not represent the shared account’s drawdown.

Update the README. Verify that an entry suppressed by another entry is absent, open-only fills appear, unfilled orders cannot add a row, realized contributions reconcile to the Combined total, and filtering leaves the Combined charts unchanged. Verify the CLI and HTML list the same entries.
