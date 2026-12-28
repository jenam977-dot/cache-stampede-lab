
"""Cache Stampede Lab core: deterministic offline model. Never calls a real cache/origin."""
import math, random, re
from dataclasses import dataclass, field, asdict
from pathlib import Path

DEFAULTS=dict(requests_per_second=3000,hot_keys=1,ttl_seconds=60,recompute_ms=400,
 origin_capacity_rps=500,instances=10,coalescing="none",stale_while_revalidate_seconds=0,
 ttl_jitter_pct=0,early_refresh=False,serve_stale_on_error=False,origin_error_rate=0.0,
 synchronized_expiry=True,lock_timeout_ms=0,negative_cache_seconds=0,seed=42)

@dataclass
class Finding:
    code:str; severity:str; title:str; detail:str; fix:str

def _num(s,k,lo=None):
    v=float(s[k])
    if lo is not None and v<lo: raise ValueError(f"{k} must be >= {lo}")
    return v

def normalize(raw):
    if not isinstance(raw,dict): raise ValueError("scenario must be a JSON object")
    s=dict(DEFAULTS)
    for k in DEFAULTS:
        if k in raw: s[k]=raw[k]  # unknown fields ignored, never echoed
    for k in ("requests_per_second","hot_keys","ttl_seconds","recompute_ms","origin_capacity_rps","instances"):
        if _num(s,k)<=0: raise ValueError(f"{k} must be > 0")
    if s["coalescing"] not in ("none","process","shared"): raise ValueError("coalescing must be none|process|shared")
    for k in ("stale_while_revalidate_seconds","ttl_jitter_pct","origin_error_rate","lock_timeout_ms","negative_cache_seconds"):
        _num(s,k,0)
    if not 0<=float(s["origin_error_rate"])<=1: raise ValueError("origin_error_rate must be 0..1")
    if float(s["ttl_jitter_pct"])>100: raise ValueError("ttl_jitter_pct must be <= 100")
    return s

def simulate(raw):
    s=normalize(raw)
    rps=float(s["requests_per_second"]); keys=int(s["hot_keys"]); ttl=float(s["ttl_seconds"])
    recompute=float(s["recompute_ms"])/1000; cap=float(s["origin_capacity_rps"]); inst=int(s["instances"])
    swr=float(s["stale_while_revalidate_seconds"]); jitter=float(s["ttl_jitter_pct"])/100
    rng=random.Random(int(s["seed"]))
    # Herd arriving during one recompute window, per hot key (analytic anchor rps x recompute)
    per_key_rps=rps/keys
    herd_per_key=per_key_rps*recompute
    # Synchronized expiry: many keys expire together unless jitter spreads them.
    sync_factor=1.0
    if keys>1 and s["synchronized_expiry"]:
        sync_factor=1.0-(0.9*jitter)  # jitter spreads the avalanche
    elif keys>1:
        sync_factor=1.0/keys + jitter*0.1
    effective_keys=max(1.0,keys*sync_factor) if keys>1 else 1.0
    # Duplicate origin loads per expiry event
    if swr>0:
        loads_per_key=1 if s["coalescing"]=="shared" else (inst if s["coalescing"]=="process" else min(herd_per_key,inst*5))
        user_wait_ms=1.0  # serve stale instantly
    elif s["coalescing"]=="shared":
        loads_per_key=1; user_wait_ms=float(s["recompute_ms"])/2
    elif s["coalescing"]=="process":
        loads_per_key=min(inst,herd_per_key); user_wait_ms=float(s["recompute_ms"])/2
    else:
        loads_per_key=max(1.0,herd_per_key); user_wait_ms=float(s["recompute_ms"])
    if s["early_refresh"]:
        loads_per_key=max(1.0,loads_per_key*0.05); user_wait_ms=min(user_wait_ms,5.0)
    duplicate_loads=loads_per_key*effective_keys
    # Feedback: origin overload stretches recompute, widening the miss window (metastable loop)
    peak_origin_rps=duplicate_loads/max(recompute,0.001)
    overload=peak_origin_rps/cap
    stretch=1.0
    for _ in range(20):
        new=min(10.0,1.0+max(0.0,overload-1.0)*0.5)  # queue saturation caps stretch
        if abs(new-stretch)<1e-6: break
        stretch=new
        if s["coalescing"]=="none" and swr==0 and not s["early_refresh"]:
            duplicate_loads=loads_per_key*effective_keys*stretch
            peak_origin_rps=duplicate_loads/max(recompute,0.001); overload=peak_origin_rps/cap
    effective_recompute_ms=float(s["recompute_ms"])*stretch
    if swr==0 and s["coalescing"]=="none": user_wait_ms=effective_recompute_ms
    # Monte Carlo jitter check: expiry offsets across keys
    offsets=[rng.uniform(-jitter,jitter)*ttl if jitter else 0.0 for _ in range(min(keys,500))]
    spread_s=(max(offsets)-min(offsets)) if offsets else 0.0
    # Error exposure: failed recompute with no stale fallback errors the herd
    err=float(s["origin_error_rate"])
    errored_per_expiry=0.0 if (s["serve_stale_on_error"] or swr>0) else herd_per_key*effective_keys*err
    if float(s["negative_cache_seconds"])==0 and err>0 and not s["serve_stale_on_error"]:
        errored_per_expiry*=2  # no negative caching: every request retries origin
    expiries_per_hour=3600/ttl
    findings=[]
    def add(c,sev,t,d,f): findings.append(Finding(c,sev,t,d,f))
    if s["coalescing"]=="none" and herd_per_key>10:
        add("CS001","critical","No request coalescing on a hot key",f"~{herd_per_key:,.0f} requests miss during one {s['recompute_ms']}ms recompute and each loads origin.","Single-flight per key (shared lock across instances); waiters reuse the first result.")
    if s["coalescing"]=="process" and inst>1:
        add("CS002","high","Coalescing is per-process only",f"{inst} instances still send up to {inst} duplicate loads per key.","Use a shared lock / proxy_cache_lock / CDN coalescing, or accept and size origin for instances x keys.")
    if swr==0 and herd_per_key>10:
        add("CS003","high","No stale-while-revalidate","Every expiry makes users wait for the recompute; a slow origin becomes user latency.","Serve stale for a bounded grace window while one refresh runs in background.")
    if keys>1 and s["synchronized_expiry"] and jitter<0.1:
        add("CS004","high","Synchronized expiry (avalanche risk)",f"{keys} keys written together expire together; jitter is {s['ttl_jitter_pct']}%.","Jitter TTLs by at least +/-10-20% so expiries spread out.")
    if overload>1:
        add("CS005","critical","Peak origin load exceeds capacity",f"Peak ~{peak_origin_rps:,.0f} rps vs capacity {cap:,.0f} rps ({overload:.1f}x); recompute stretches {stretch:.1f}x, widening the miss window.","Coalesce + SWR, cap origin concurrency, shed load; size origin for expiry peaks not average hit ratio.")
    if ttl<10 and rps>100:
        add("CS006","medium","Very short TTL on hot traffic",f"TTL {ttl}s means {expiries_per_hour:,.0f} stampede windows per hour.","Lengthen TTL, add SWR/early refresh, or pre-warm before expiry.")
    if err>0 and not s["serve_stale_on_error"] and swr==0:
        add("CS007","high","Origin error propagates to the whole herd",f"At {err:.0%} origin errors ~{errored_per_expiry:,.0f} requests error per expiry.","Serve stale on error (bounded) and negative-cache failures briefly.")
    if err>0 and float(s["negative_cache_seconds"])==0:
        add("CS008","medium","No negative caching","Failed/empty lookups hit origin on every request.","Cache misses/errors for a few seconds.")
    if s["coalescing"]!="none" and float(s["lock_timeout_ms"])==0:
        add("CS009","medium","Coalescing lock has no timeout","A hung recompute makes every waiter hang with it.","Bound lock wait; on timeout serve stale or fail fast.")
    if not s["early_refresh"] and herd_per_key>100 and swr==0:
        add("CS010","medium","No early / probabilistic refresh","The key is guaranteed to be missing while it is most popular.","XFetch-style early refresh or refresh-ahead before TTL.")
    if recompute>1 and s["coalescing"]=="none":
        add("CS011","high","Slow recompute widens the herd",f"Recompute {s['recompute_ms']}ms at {per_key_rps:,.0f} rps/key = {herd_per_key:,.0f} duplicate loads.","Speed up recompute, precompute, or coalesce; herd size is rps x recompute time.")
    # Score
    penalty=sum({"critical":35,"high":18,"medium":8,"low":3}[f.severity] for f in findings)
    if overload>3: penalty+=15
    score=max(0,100-penalty)
    grade="A" if score>=90 else "B" if score>=75 else "C" if score>=60 else "D" if score>=40 else "F"
    verdict="PASS" if score>=75 and overload<=1 else "REVIEW" if score>=40 else "BLOCK"
    return dict(scenario={k:s[k] for k in DEFAULTS},herd_per_key=round(herd_per_key,1),
      duplicate_loads_per_expiry=round(duplicate_loads,1),peak_origin_rps=round(peak_origin_rps,1),
      origin_capacity_rps=cap,overload_x=round(overload,2),recompute_stretch_x=round(stretch,2),
      effective_recompute_ms=round(effective_recompute_ms,1),user_wait_ms=round(user_wait_ms,1),
      expiries_per_hour=round(expiries_per_hour,1),expiry_spread_seconds=round(spread_s,2),
      errored_per_expiry=round(errored_per_expiry,1),score=score,grade=grade,verdict=verdict,
      findings=[asdict(f) for f in findings])

def what_if(raw):
    s=normalize(raw); rows=[]
    variants=[("as configured",{}),("+ shared coalescing",{"coalescing":"shared","lock_timeout_ms":2000}),
      ("+ stale-while-revalidate",{"stale_while_revalidate_seconds":60}),
      ("+ TTL jitter 20%",{"ttl_jitter_pct":20}),
      ("all fixes",{"coalescing":"shared","lock_timeout_ms":2000,"stale_while_revalidate_seconds":60,
        "ttl_jitter_pct":20,"early_refresh":True,"serve_stale_on_error":True,"negative_cache_seconds":5})]
    for name,over in variants:
        r=simulate({**s,**over})
        rows.append(dict(variant=name,duplicate_loads=r["duplicate_loads_per_expiry"],
          peak_origin_rps=r["peak_origin_rps"],overload_x=r["overload_x"],score=r["score"],verdict=r["verdict"]))
    return rows

SCAN_RULES=[
 ("CS101","high",r"(cache\.get|redis\.get|getCache)\b(?![\s\S]{0,200}(lock|singleflight|coalesc|mutex))","Cache read with no visible coalescing/lock nearby","Wrap miss path in single-flight per key."),
 ("CS102","medium",r"(setex|expire|ttl\s*=|max-age=)\s*\(?\s*\d+\b","Fixed TTL with no jitter visible","Add random jitter to TTL."),
 ("CS103","high",r"cache\.(delete|flush|clear)\s*\(","Cache invalidation that can cold-start hot keys","Warm after invalidation; prefer SWR over delete."),
 ("CS104","medium",r"(fetch|query|SELECT)[\s\S]{0,120}cache\.set","Origin load then cache set with no lock (stampede shape)","Coalesce concurrent misses before loading."),
]
def scan(path):
    p=Path(path); files=[p] if p.is_file() else [f for f in p.rglob("*") if f.suffix in (".py",".js",".ts",".go",".rb",".php",".java",".cs") and f.is_file()]
    out=[]
    for f in files:
        try: text=f.read_text(errors="ignore")
        except OSError: continue
        for code,sev,pat,title,fix in SCAN_RULES:
            for m in re.finditer(pat,text,re.I):
                line=text[:m.start()].count("\n")+1
                out.append(dict(code=code,severity=sev,title=title,fix=fix,file=str(f),line=line))
                break
    return out
