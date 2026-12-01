import math, random
import audiosim as A
BLOCK_US = A.BLOCK_US
def make(k=0.03, mid=2.0, dead=0.03, tau_ms=125, step=0.05, window=9, dry=0.25):
    alpha = 0.25 / tau_ms   # per 250 us pass
    def ctl(c, t, fill, mixed, ratio):
        e = c["fill_ema"]
        c["fill_ema"] = fill if e is None else e + (fill - e) * alpha
        f2 = c.get("fast")
        c["fast"] = fill if f2 is None else f2 + (fill - f2) * 0.002
        if t - c["t"] < 250_000:
            return ratio
        c["t"] = t
        h = c["rate_hist"]
        h.append((t, mixed, c["wait_us"]))
        while len(h) > window:
            h.pop(0)
        if len(h) < 3:
            return ratio
        (t0, m0, w0), (t1, m1, w1) = h[0], h[-1]
        span = max(t1 - t0, 1)
        pace = (m1 - m0) * BLOCK_US / span
        waited = (w1 - w0) / span
        f = c["fill_ema"]
        want = ratio
        if waited > 0.05:
            target = pace + min(max((f - mid) * k, -0.05), 0.04)
            if abs(target - ratio) >= dead:
                want = target
        elif f > 1.8:
            want = ratio + 0.01
        if c["fast"] < dry:
            want = min(want, ratio - 0.03)
        want = min(max(want, 0.4), 1.0)
        if want == ratio:
            return ratio
        return round(min(max(ratio + max(min(want - ratio, step), -step), 0.4), 1.0), 3)
    return ctl
def wander(base, amp, period_s, fps_base):
    r = lambda t: base * (1 + amp * math.sin(t / 1e6 * 2 * math.pi / period_s) + amp * 0.5 * math.sin(t / 1e6 * 2 * math.pi / (period_s * 0.37)))
    return r, (lambda t: fps_base * r(t) / base)
games = (("DS3 72% wandering 8%/7s", *wander(0.72, 0.08, 7, 21)), ("DS3 69% wandering 5%/4s", *wander(0.69, 0.05, 4, 19.6)), ("steady 52% 14fps", 0.52, 14), ("T6 60% 36", 0.6, 36), ("full 60", 1.0, 60),
         ("69% then full", lambda t: 0.69 if t < 30e6 else 1.0, lambda t: 19.6 if t < 30e6 else 30))
vs = (("old v02.39", None), ("a33 (tau125 step.05)", dict()), ("tau 1 s", dict(tau_ms=1000)), ("tau 1 s step .02", dict(tau_ms=1000, step=0.02)),
      ("tau 2 s step .02 dead .04", dict(tau_ms=2000, step=0.02, dead=0.04)), ("tau 1s step.02 mid2.5", dict(tau_ms=1000, step=0.02, mid=2.5)),
      ("tau1s step.02 win5", dict(tau_ms=1000, step=0.02, window=5)), ("tau1s step.02 mid3 k.02", dict(tau_ms=1000, step=0.02, mid=3.0, k=0.02)))
for g, rate, fps in games:
    print(g)
    for name, kw in vs:
        ctl = (lambda: A.old_ctl) if kw is None else (lambda: make(**kw))
        res = [A.run(ctl(), game_rate=rate, fps=fps, seed=s, seconds=60) for s in (1, 2)]
        print("  %-26s short/10s %5.1f last10 %5.1f  changes %5.1f  buffer %4d ms (max %4d)" % (name, sum(r["short/10s"] for r in res) / 2, sum(r["last10"] for r in res) / 2, sum(r["changes/10s"] for r in res) / 2, res[0]["buf_ms"], res[0]["buf_max"]))
