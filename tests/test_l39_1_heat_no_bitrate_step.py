"""L39-1 (owner's hybrid laptop, RTX 3070 Laptop, Liftoff running, NVENC, 1.8.1 and lane/182-b006 alike): the
RTX read 95-96 C before and after both heat steps, each step restarted the encoder (a ~1.5 s freeze on the goggles)
and the second one only cut the bitrate x0.75 (30 Mbit/s set -> 10-14 Mbit/s real at 30 captured pictures).
Heat steps only to a level with fewer pictures (M1: heat is relieved by fewer frames, not by bitrate)."""
from test_step_policy import run


def test_steady_heat_steps_the_fps_once_and_never_the_bitrate():
    changes, plan = run(300, lambda t, f: f, lambda t, f: 96)
    assert changes == [(3, 50, 50)]
    assert (plan.fps, plan.mbit) == (50, 50)


def test_heat_at_a_60_hz_capture_rate_steps_to_50_once():
    changes, _ = run(200, lambda t, f: f, lambda t, f: 96, fps=60, mbit=30)
    assert changes == [(3, 50, 30)]


def test_heat_at_50_fps_makes_no_step():
    assert run(200, lambda t, f: f, lambda t, f: 96, fps=50, mbit=30)[0] == []

