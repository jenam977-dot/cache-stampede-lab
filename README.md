# Cache Stampede Lab

**Will one hot key expiring take your origin down?**

A cache protecting your database at 3,000 rps expires. For the 400ms recompute, every request misses — ~1,200 identical origin loads at once. Origin slows, recompute stretches, the herd grows. Cache Stampede Lab simulates your design offline and shows duplicate loads per expiry, peak origin rps vs capacity, user wait, and a what-if table: coalescing vs stale-while-revalidate vs TTL jitter vs all fixes.

Deterministic, zero dependencies, never calls a real cache or origin.

## Install

```bash
pip install cache-stampede-lab
```

## Use

```bash
cache-stampede preset bad
cache-stampede preset good
cache-stampede init          # writes cache-stampede.json
cache-stampede analyze cache-stampede.json --format markdown
cache-stampede analyze examples/good.json --min-score 75
cache-stampede scan ./src    # flag stampede-shaped cache code
```

Scenario fields: `requests_per_second`, `hot_keys`, `ttl_seconds`, `recompute_ms`, `origin_capacity_rps`, `instances`, `coalescing` (`none|process|shared`), `stale_while_revalidate_seconds`, `ttl_jitter_pct`, `early_refresh`, `serve_stale_on_error`, `origin_error_rate`, `synchronized_expiry`, `lock_timeout_ms`, `negative_cache_seconds`. Unknown fields are ignored and never echoed.

Output: herd per key, duplicate loads/expiry, peak origin rps + overload, recompute stretch, user wait, findings CS001-CS011 with fixes, score 0-100, PASS/REVIEW/BLOCK, table/JSON/Markdown/HTML. Exit 0 pass, 1 findings/gate, 2 error.

## Limits

A model, not a load test: herd = rps x recompute, overload stretches recompute. Validate against your real cache/origin metrics before capacity decisions.

MIT. Built by Manas Jena.
