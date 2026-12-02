# Daily RID limit for all five entries

Give each entry its own `max_days_in_rid_range` setting in the symbol TOML, with a default and explicit SPY value of `24`. Use the existing inclusive Entry 3/4 rule: a reading above the limit blocks the setup, equality passes, and missing readings do not block it. Accept nonnegative integers only. Daily RID Days currently ranges from 0 to 24, so existing configurations that omit the new settings retain their behavior.

Use the immediately preceding completed NYSE session for Entries 1–4, including Entry 1 in the legacy exit modes. Entry 5 checks the completed daily signal candle at the close. Apply the limit only to new setups; pending orders, fills and protective stops continue under their existing rules.

**Approach:** Extend the existing daily RID signal filter to all entries. Adding config keys without a filter would make lower values ineffective; checking at fill time would change the lifetime of submitted orders and potentially use a candle that had not closed at the decision. Reuse the existing Daily RID Days calculation and document the common rule in the README.
