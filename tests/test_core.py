
import json, sys
sys.path.insert(0,"src")
from cache_stampede_lab.core import simulate, what_if, scan
from cache_stampede_lab.cli import main, PRESETS
def test_bad_blocks(): r=simulate(PRESETS["bad"]); assert r["verdict"]=="BLOCK" and r["score"]<40, r
def test_good_passes(): r=simulate(PRESETS["good"]); assert r["verdict"]=="PASS" and r["duplicate_loads_per_expiry"]<=50, r
def test_herd_math(): r=simulate(dict(requests_per_second=3000,hot_keys=1,recompute_ms=400)); assert r["herd_per_key"]==1200
def test_coalescing_collapses(): 
    a=simulate(PRESETS["bad"]); b=simulate({**PRESETS["bad"],"coalescing":"shared"})
    assert b["duplicate_loads_per_expiry"]<a["duplicate_loads_per_expiry"]/10
def test_process_coalescing_limited_by_instances():
    r=simulate(dict(requests_per_second=3000,hot_keys=1,recompute_ms=400,instances=10,coalescing="process"))
    assert r["duplicate_loads_per_expiry"]==10
def test_swr_user_wait_low(): r=simulate({**PRESETS["bad"],"stale_while_revalidate_seconds":60}); assert r["user_wait_ms"]<=1
def test_jitter_spreads(): 
    a=simulate(PRESETS["bad"]); b=simulate({**PRESETS["bad"],"ttl_jitter_pct":20})
    assert b["duplicate_loads_per_expiry"]<a["duplicate_loads_per_expiry"] and b["expiry_spread_seconds"]>0
def test_what_if_all_fixes_best():
    rows=what_if(PRESETS["bad"]); assert rows[-1]["duplicate_loads"]<rows[0]["duplicate_loads"] and rows[-1]["score"]>=rows[0]["score"]
def test_unknown_fields_never_echoed():
    r=simulate({**PRESETS["good"],"api_key":"SECRET-DUMMY-123"}); assert "SECRET-DUMMY-123" not in json.dumps(r)
def test_invalid_coalescing():
    try: simulate({"coalescing":"magic"}); assert False
    except ValueError: pass
def test_deterministic(): assert simulate(PRESETS["bad"])==simulate(PRESETS["bad"])
def test_cli_presets(capsys=None):
    assert main(["preset","good"])==0; assert main(["preset","bad"])==1
def test_scan_flags(tmp_path=None):
    import tempfile, pathlib
    d=pathlib.Path(tempfile.mkdtemp()); (d/"a.py").write_text("v=cache.get(k)\ncache.set(k,fetch(),ttl=60)\n")
    assert scan(d)
def test_error_stale_fallback():
    a=simulate({**PRESETS["bad"]}); b=simulate({**PRESETS["bad"],"serve_stale_on_error":True})
    assert a["errored_per_expiry"]>0 and b["errored_per_expiry"]==0
