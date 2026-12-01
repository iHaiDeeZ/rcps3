"""audiosim.py: a model of RPCS3's cellAudio pacing + SoundTouch time stretching + the PS4 output thread, to compare
stretch controllers for a game whose sound arrives slower than real time and in bursts (Dead Space 3 on the base
PS4, v03.01: ~19 fps, ~70% of the blocks, 50-130 short output grains per 10 s, speed changed ~33 times per 10 s
between 0.5 and 1.0).

python -B audiosim.py
"""
import random

US = 1
BLOCK = 256                 # samples per cellAudio block
RATE = 48000
BLOCK_US = BLOCK * 1_000_000 // RATE        # 5333
DESIRED_US = 50_000 + BLOCK_US // 2         # desired_duration_adjusted
SEQ_US, SEEK_US, OVL_US = 40_000, 15_000, 8_000   # SoundTouch settings of audio_resampler.cpp


class Stretch:
    """SoundTouch's TDStretch in coarse form: input piles up until a sequence (+seek window +overlap) is there, then
    one sequence of output appears at once; each sequence consumes SEQ*tempo of input."""
    def __init__(self, seq=SEQ_US, seek=SEEK_US, ovl=OVL_US):
        self.seq_us, self.need_us = seq, seq + seek + ovl
        self.inp = 0.0      # input samples not processed
        self.out = 0.0      # output samples ready
        self.tempo = 1.0

    def put(self, n):
        self.inp += n
        need = self.need_us * RATE / 1e6
        seq = self.seq_us * RATE / 1e6
        while self.inp >= need:
            self.inp -= seq * self.tempo
            self.out += seq

    def take(self, n):
        got = min(n, self.out)
        self.out -= got
        return got


def run(controller, seconds=30, game_rate=0.69, fps=19.6, seed=1, include_unprocessed=False, target_us=DESIRED_US, seq=(SEQ_US, SEEK_US, OVL_US)):
    random.seed(seed)
    st = Stretch(*seq)
    ring = 0.0                       # output ring (samples), what the PS4 output thread reads
    ring_cap = 1.0 * RATE
    fill_sum_ms = 0.0
    fill_n = 0
    fill_max = 0.0
    t = 0
    step = 250                       # us
    game_avail = 0.0                 # blocks the game has written and cellAudio not yet taken
    next_frame = 0
    frame_us = 1_000_000 / (fps(0) if callable(fps) else fps)
    last_period = 0
    dyn_period = BLOCK_US
    waiting_since = None
    grain_t = 0
    short = grains = 0
    short_late = 0
    warm_us = (seconds - 10) * 1_000_000
    changes = 0
    mixed = 0
    ctl = {"wait_us": 0, "t": 0, "sum": 0.0, "n": 0, "rate_hist": [], "mixed_at": 0, "ratio": 1.0, "fill_ema": None}
    lo = 1.0
    while t < seconds * 1_000_000:
        # the game writes its sound once a frame: the blocks for the time its frame covered, at its pace
        if t >= next_frame:
            gr = game_rate(t) if callable(game_rate) else game_rate
            fr = fps(t) if callable(fps) else fps
            frame_us = 1_000_000 / fr
            game_avail += gr * frame_us / BLOCK_US * random.uniform(0.85, 1.15)
            game_avail = min(game_avail, 32)
            next_frame += frame_us * random.uniform(0.8, 1.2)
        # output thread: a 256-frame grain every 5.33 ms
        if t >= grain_t:
            # SoundTouch output into the ring as room allows (process_resampled_data)
            moved = st.take(ring_cap - ring)
            ring += moved
            grains += 1
            if ring < BLOCK:
                short += 1
                if t >= warm_us: short_late += 1
                ring = 0
            else:
                ring -= BLOCK
            grain_t += BLOCK_US
        # cellAudio thread, once a pass
        enq = ring + st.out + (st.inp if include_unprocessed else 0)
        enq_us = enq * 1e6 / RATE
        if t >= warm_us:
            fill_sum_ms += enq_us / 1000; fill_n += 1; fill_max = max(fill_max, enq_us / 1000)
        fill = enq_us / target_us
        new_ratio = controller(ctl, t, fill, mixed, st.tempo)
        if new_ratio != st.tempo:
            changes += 1
            st.tempo = new_ratio
        lo = min(lo, st.tempo)
        rate = enq_us / target_us
        if rate >= 1:
            dyn_period = BLOCK_US * 1.2 - (BLOCK_US * 0.2) / rate
        else:
            dyn_period = BLOCK_US / 2 + (BLOCK_US / 2) * rate * rate
        since = t - last_period
        if since >= dyn_period:
            if game_avail >= 1:
                game_avail -= 1
                st.put(BLOCK)
                mixed += 1
                last_period = t
            else:
                ctl["wait_us"] += step
            if game_avail < 1 and since > dyn_period + 8 * BLOCK_US:
                last_period = t      # skipped: time moves on, nothing played
        t += step
    return {"buf_ms": round(fill_sum_ms / max(fill_n, 1)), "buf_max": round(fill_max), "last10": short_late, "short/10s": round(short * 10 / seconds, 1), "changes/10s": round(changes * 10 / seconds, 1),
            "slowest": round(lo, 2), "mixed/10s": round(mixed * 10 / seconds)}


def old_ctl(ctl, t, fill, mixed, ratio):
    """v02.39 audio-smooth-stretch: 250 ms average fill, -10% under 0.25, -5% under 0.55, +5% over 0.9"""
    ctl["sum"] += fill
    ctl["n"] += 1
    if t - ctl["t"] < 250_000:
        return ratio
    f = ctl["sum"] / ctl["n"]
    ctl["sum"], ctl["n"], ctl["t"] = 0.0, 0, t
    r = ratio
    if f < 0.25:
        r -= 0.10
    elif f < 0.55:
        r -= 0.05
    elif f > 0.90:
        r += 0.05
    return round(min(max(r, 0.4), 1.0), 2)


def new_ctl(ctl, t, fill, mixed, ratio):
    """the game's measured pace over the last 2 s (blocks it delivered / blocks real time asks for) as the speed, plus
    a correction from the 1 s average fill toward 70% of the target; 2% steps at most every 250 ms"""
    e = ctl["fill_ema"]
    ctl["fill_ema"] = fill if e is None else e + (fill - e) * 0.002   # ~0.5 s at 4 passes/ms... (per 250 us pass)
    if t - ctl["t"] < 250_000:
        return ratio
    ctl["t"] = t
    hist = ctl["rate_hist"]
    hist.append((t, mixed))
    while len(hist) > 9:
        hist.pop(0)
    if len(hist) < 2:
        return ratio
    (t0, m0), (t1, m1) = hist[0], hist[-1]
    pace = (m1 - m0) * BLOCK_US / max(t1 - t0, 1)
    want = pace + 0.5 * (ctl["fill_ema"] - 0.7)
    want = min(max(want, 0.4), 1.0)
    if abs(want - ratio) < 0.02:
        return ratio
    r = ratio + max(min(want - ratio, 0.05), -0.05)
    return round(min(max(r, 0.4), 1.0), 3)


def pace_ctl(ctl, t, fill, mixed, ratio):
    """the game's pace when cellAudio had to wait for it (minus 4%), else a slow climb toward full speed; the 1 s
    average fill keeps the buffer from running dry or full"""
    e = ctl["fill_ema"]
    ctl["fill_ema"] = fill if e is None else e + (fill - e) * 0.002
    if t - ctl["t"] < 250_000:
        return ratio
    ctl["t"] = t
    hist = ctl["rate_hist"]
    hist.append((t, mixed, ctl["wait_us"]))
    while len(hist) > 5:
        hist.pop(0)
    if len(hist) < 2:
        return ratio
    (t0, m0, w0), (t1, m1, w1) = hist[0], hist[-1]
    span = max(t1 - t0, 1)
    pace = (m1 - m0) * BLOCK_US / span
    waited = (w1 - w0) / span
    if waited > 0.05:
        want = pace - 0.04
    else:
        want = ratio + 0.02
    f = ctl["fill_ema"]
    if f < 0.3:
        want -= 0.03
    elif f > 1.5:
        want += 0.03
    want = min(max(want, 0.4), 1.0)
    if abs(want - ratio) < 0.01:
        return ratio
    r = ratio + max(min(want - ratio, 0.05), -0.05)
    return round(min(max(r, 0.4), 1.0), 3)


if __name__ == "__main__":
    games = (("Dead Space 3 (19.6 fps, 69%)", 0.69, 19.6), ("full speed (60 fps, 100%)", 1.0, 60),
             ("Tekken 6-like (36 of 60, 60%)", 0.6, 36), ("slight (28 of 30, 93%)", 0.93, 28), ("30 fps game at 30", 1.0, 30))
    variants = (
        ("now: old ctl, seq 40/15/8, 50 ms", dict(controller=old_ctl)),
        ("PACE ctl, seq 40, 50 ms", dict(controller=pace_ctl)),
        ("PACE ctl, seq 20/10/8, 50 ms", dict(controller=pace_ctl, seq=(20_000, 10_000, 8_000))),
        ("PACE ctl, +unproc fill", dict(controller=pace_ctl, include_unprocessed=True)),
        ("old ctl, seq 20/10/8, 100 ms", dict(controller=old_ctl, seq=(20_000, 10_000, 8_000), target_us=100_000)),
        ("new ctl, seq 20/10/8, 100 ms", dict(controller=new_ctl, seq=(20_000, 10_000, 8_000), target_us=100_000)),
    )
    for gname, rate, fps in games:
        print(gname)
        for vname, kw in variants:
            res = [run(game_rate=rate, fps=fps, seed=s, **kw) for s in (1, 2, 3)]
            avg = {k: round(sum(r[k] for r in res) / 3, 2) for k in res[0]}
            print("  %-40s short %6.1f  changes %5.1f  slowest %.2f" % (vname, avg["short/10s"], avg["changes/10s"], avg["slowest"]))
