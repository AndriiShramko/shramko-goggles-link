"""Goggles clock against the PC clock from EP_PING / EP_PONG probes.

A probe is (t_pc, t_dev, t_pc_recv): PC time at send, goggles time in the PONG, PC time at arrival.
Queueing delay only ever adds to the round trip, so the probes with the lowest RTT carry the least
asymmetric delay. The fit uses only the lowest-RTT 10 % (at least MIN_BEST) and is linear in time
(offset + drift). Error of one probe is at most RTT/2; with the best probes about RTT_min/2.
A fit over all probes is biased by the queueing delay and is wrong by design.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""

BEST_FRACTION = 0.10
MIN_BEST = 5


class ClockFit:
    """offset(t_pc) = t_dev - t_pc (microseconds) at PC time t_pc, linear in t_pc."""

    def __init__(self, mean_x, mean_y, slope, n_used, n_all, rtt_min_us, resid_max_us):
        self.mean_x, self.mean_y, self.slope = mean_x, mean_y, slope
        self.n_used, self.n_all = n_used, n_all
        self.rtt_min_us, self.resid_max_us = rtt_min_us, resid_max_us

    def offset(self, t_pc):
        return self.mean_y + self.slope * (t_pc - self.mean_x)

    @property
    def drift_ppm(self):
        return self.slope * 1e6


def _linear(points):
    n = len(points)
    mx = sum(x for x, _ in points) / n
    my = sum(y for _, y in points) / n
    sxx = sum((x - mx) ** 2 for x, _ in points)
    slope = sum((x - mx) * (y - my) for x, y in points) / sxx if sxx > 0 else 0.0
    return mx, my, slope


def fit_clock(probes, best_fraction=BEST_FRACTION, min_best=MIN_BEST):
    """Fit from probes; None when fewer than min_best probes exist."""
    probes = list(probes)
    if len(probes) < min_best:
        return None
    ranked = sorted(probes, key=lambda p: p[2] - p[0])
    best = ranked[:max(min_best, int(len(ranked) * best_fraction))]
    pts = [((p[0] + p[2]) / 2, p[1] - (p[0] + p[2]) / 2) for p in best]
    mx, my, slope = _linear(pts)
    resid = max(abs(y - (my + slope * (x - mx))) for x, y in pts)
    rtt_min = ranked[0][2] - ranked[0][0]
    return ClockFit(mx, my, slope, len(best), len(probes), rtt_min, resid)


def fit_clock_naive(probes):
    """The wrong fit (all probes). Kept only so a test can prove the difference."""
    return fit_clock(probes, best_fraction=1.0)
