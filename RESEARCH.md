# Research — cache stampede

A hot key serving thousands of rps expires; during the recompute window every request misses and loads origin. Herd size is roughly rps x recompute time (3,000 rps x 400ms = ~1,200 identical loads). Origin slows under the herd, recompute stretches, more requests pile in — a self-sustaining feedback loop triggered by success (high hit ratio). Fixes solve different parts: request coalescing/single-flight collapses duplicate loads (but per-process coalescing still multiplies by instances); stale-while-revalidate means users never wait; TTL jitter stops many keys expiring together after a deploy; probabilistic early refresh (XFetch) avoids the miss entirely; serve-stale-on-error and negative caching stop error herds.

Sources:
- https://prism.nicofortuin.com/systems/cache-stampede/
- https://stackharbor.com/en/knowledge-base/cache-stampede-mitigation/
- https://yanonymousv2.github.io/yeshasvi/blog/cache-stampedes/

Gap: guides explain patterns; nothing free/offline simulates *your* numbers (rps, TTL, recompute, instances, capacity) and shows duplicate loads, peak origin rps and what each fix buys, in CI.
