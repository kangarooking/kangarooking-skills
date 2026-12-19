# X Advanced Search Setup

[TwitterAPI.io shut down on December 19, 2026](https://twitterapi.io/). For live reads, set a separate Blipbird key and add `--provider blipbird` to each command, including scheduled jobs. Remove any legacy `--api-key` argument. The old command never forwards an existing credential to a new host. Test keys return samples and live reads can incur charges.

Required environment variable:

```bash
export BLIPBIRD_API_KEY="..."
```

One-shot command:

```bash
python scripts/twitter_monitor.py --provider blipbird --accounts sama --pages 1 --format json
```

Use `--pages` to cap cursor pagination. Keep the default at `1` unless the user asks for a deeper pull or confirms an API-cost tradeoff.

Useful variants:

```bash
python scripts/twitter_monitor.py --provider blipbird --accounts sama,elonmusk --pages 2 --format csv
python scripts/twitter_monitor.py --provider blipbird --accounts-file assets/accounts.example.json --since-hours 24
python scripts/twitter_monitor.py --provider blipbird --accounts sama --since-date 2026-04-27 --until-date 2026-04-27
```

The script accepts handles with or without `@`, comma-separated lists, and `x.com` or `twitter.com` profile URLs.
