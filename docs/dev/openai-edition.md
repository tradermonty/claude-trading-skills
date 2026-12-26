# OpenAI plugin review build (#1079)

Build from a clean checkout with Python 3.11 or later. Choose a new output
path each time. The command creates a local ZIP only.

```sh
python scripts/build_openai_edition.py --out tradermonty-research.zip
python -m pytest scripts/tests/test_build_openai_edition.py -q
```

Review every change to directory/openai/sources.txt and the files it names.
Two connector-only calendars live in directory/openai. The other five
skills come from the main tree. Inspect the resulting archive for private
data before sharing. No connector, credentials or server are bundled.

## Acceptance log

Record archive digest, host, version, date and outcome separately for ChatGPT
and Codex. The personal trial predates this archive. All rows are pending
on both hosts for this build.

| Exercise | Evidence to retain |
|---|---|
| Both calendars, FMP disconnected | Stops with connection instructions, no key request |
| Both calendars, FMP connected | Compare dates, estimates, exchange and time zones against connector rows, including empty results |
| Position sizer | Compare fictional inputs to the same script locally |
| Breadth and uptrend | Check requests dependency, CSV timestamp, score and unavailable-source behavior |
| US stock analysis and market news | Check dated sources, missing web access and absence of invented data |

Before submission confirm the listing owner, verification and submission
rights, review the current portal requirements, and obtain publication approval.
Record the actual submission and review result separately.
