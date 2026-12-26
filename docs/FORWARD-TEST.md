# Forward-test paper scanner

`forward_test.py` records what the shipped pipeline would do on
live public markets, without placing orders or needing a key. The
point is an auditable decision log: realised win rate of confirmed
candidates can only be measured forward, because historical caches
carry no insider/news timestamps.

```bash
python3 forward_test.py                 # bundled sample, one scan
python3 forward_test.py --live          # live Polymarket + Kalshi
python3 forward_test.py --live --fundamentals inputs.json --orientation 1
python3 forward_test.py --live --interval-minutes 15 --scans 96
```

Each scan appends one JSONL row to `logs/forward_test.jsonl`
(`--log` to change): timestamp, bankroll/gate settings,
`orders_placed: false`, and every decision with side, implied,
fair, edge, paper stake, action, reason codes, and the structured
news-decision dict when a news context was supplied.

Scheduling is the operator's choice (cron/systemd); the script
scans once by default and only loops with `--interval-minutes`.
Score the log later against resolved markets: filter
`action == "PAPER_BUY"`, split by `CONFIRMED_CANDIDATE` /
`STRONG_CONFIRMED` reason codes, and compare win rate against the
implied probabilities recorded at decision time. Paper only — the
live adapter still refuses orders.
