# Standalone ticker settings

Convert all 17 ticker TOMLs under `config/` to standalone files. Copy the current entry, exit, account, and chart settings from `config/common.toml` into each file while preserving ticker identity, cache paths, and any ticker-specific values. The conversion must leave each ticker's effective settings unchanged.

Keep `config/common.toml` as a template for new tickers. On first use, the ticker command copies the template into the newly generated TOML. Later runs use the ticker file by itself. Remove `extends` support and update the README and local input documentation.

**Approach:** Copy the template once so each ticker can be edited independently. Runtime inheritance would couple existing tickers to later template edits. Hand-writing files or relying on code defaults would risk drifting from the current starting settings and would lose the ticker-only workflow.
