
import argparse, html, json, sys
from pathlib import Path
from . import __version__
from .core import simulate, what_if, scan, DEFAULTS
PRESETS={
 "bad":dict(requests_per_second=3000,hot_keys=50,ttl_seconds=60,recompute_ms=400,origin_capacity_rps=500,instances=10,coalescing="none",synchronized_expiry=True,origin_error_rate=0.02),
 "good":dict(requests_per_second=3000,hot_keys=50,ttl_seconds=60,recompute_ms=400,origin_capacity_rps=500,instances=10,coalescing="shared",stale_while_revalidate_seconds=60,ttl_jitter_pct=20,early_refresh=True,serve_stale_on_error=True,negative_cache_seconds=5,lock_timeout_ms=2000,origin_error_rate=0.02)}
def render(r,rows,fmt):
    if fmt=="json": return json.dumps({**r,"what_if":rows},indent=2)
    lines=[f"Cache Stampede Lab: {r['verdict']} {r['score']}/100 ({r['grade']})",
      f"Herd per hot key: {r['herd_per_key']:,.0f}  Duplicate loads/expiry: {r['duplicate_loads_per_expiry']:,.0f}",
      f"Peak origin: {r['peak_origin_rps']:,.0f} rps vs capacity {r['origin_capacity_rps']:,.0f} ({r['overload_x']}x)  Recompute stretch: {r['recompute_stretch_x']}x",
      f"User wait: {r['user_wait_ms']}ms  Expiries/hour: {r['expiries_per_hour']}  Errored/expiry: {r['errored_per_expiry']:,.0f}","",
      "What-if (same traffic):"]
    for x in rows: lines.append(f"  {x['variant']}: {x['duplicate_loads']:,.0f} loads, peak {x['peak_origin_rps']:,.0f} rps, score {x['score']} {x['verdict']}")
    lines.append("\nFindings:")
    lines += [f"  [{f['severity']}] {f['code']} {f['title']} - {f['detail']} Fix: {f['fix']}" for f in r["findings"]] or ["  none"]
    text="\n".join(lines)
    if fmt=="markdown": return "# "+text.replace("\n","\n\n")
    if fmt=="html":
        bars="".join(f"<div>{html.escape(x['variant'])}: {x['duplicate_loads']:,.0f} loads</div>" for x in rows)
        return f"<!doctype html><title>Cache Stampede Lab</title><h1>{r['verdict']} {r['score']}/100</h1><pre>{html.escape(text)}</pre>{bars}"
    return text
def main(argv=None):
    ap=argparse.ArgumentParser(prog="cache-stampede",description="Will one hot key expiring take your origin down?")
    ap.add_argument("--version",action="version",version=__version__)
    sub=ap.add_subparsers(dest="cmd")
    for name in ("analyze","preset"):
        p=sub.add_parser(name)
        if name=="analyze": p.add_argument("file")
        else: p.add_argument("name",choices=sorted(PRESETS))
        p.add_argument("--format",choices=["table","json","markdown","html"],default="table")
        p.add_argument("--fail-on",choices=["critical","high","medium","low"])
        p.add_argument("--min-score",type=int)
    p=sub.add_parser("scan"); p.add_argument("path"); p.add_argument("--format",choices=["table","json"],default="table")
    sub.add_parser("init")
    a=ap.parse_args(argv)
    try:
        if a.cmd=="init":
            Path("cache-stampede.json").write_text(json.dumps(PRESETS["bad"],indent=2)); print("Wrote cache-stampede.json"); return 0
        if a.cmd=="scan":
            out=scan(a.path)
            print(json.dumps(out,indent=2) if a.format=="json" else "\n".join(f"{x['file']}:{x['line']} [{x['severity']}] {x['code']} {x['title']} Fix: {x['fix']}" for x in out) or "clean")
            return 1 if any(x["severity"] in ("critical","high") for x in out) else 0
        if a.cmd in ("analyze","preset"):
            raw=PRESETS[a.name] if a.cmd=="preset" else json.loads(Path(a.file).read_text())
            r=simulate(raw); print(render(r,what_if(raw),a.format))
            sev={"critical":4,"high":3,"medium":2,"low":1}
            if a.fail_on and any(sev[f["severity"]]>=sev[a.fail_on] for f in r["findings"]): return 1
            if a.min_score is not None and r["score"]<a.min_score: return 1
            return 0 if r["verdict"]=="PASS" else 1
        ap.print_help(); return 2
    except (OSError,ValueError,json.JSONDecodeError) as e:
        print(f"error: {e}",file=sys.stderr); return 2
if __name__=="__main__": raise SystemExit(main())
