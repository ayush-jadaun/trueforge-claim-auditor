from claimaudit import cache_backend


def test_run_cost_prices_cached_tokens_at_cached_rate_and_skips_unpriced(monkeypatch):
    monkeypatch.setenv("CACHE_PRICES_USD", '{"m1":{"input":2,"output":4,"cached":1},"m2":{"input":1,"output":1}}')
    monkeypatch.setenv("USD_INR_RATE", "100")
    a = {"model": "m1", "tokens_in": 1_000_000, "tokens_out": 500_000, "tokens_cached": 400_000}
    # 600k fresh x $2 + 400k cached x $1 + 500k out x $4 = $3.60 -> Rs 360
    assert cache_backend.run_cost_inr([a]) == 360
    assert cache_backend.run_cost_inr([a, {"model": "m2", "tokens_in": 1_000_000, "tokens_out": 0}]) == 460
    assert cache_backend.run_cost_inr([a, {"model": "unpriced", "tokens_in": 10, "tokens_out": 1}]) is None
    assert cache_backend.run_cost_inr([]) is None
    monkeypatch.delenv("CACHE_PRICES_USD")
    assert cache_backend.run_cost_inr([a]) is None
