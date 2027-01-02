# -*- coding: utf-8 -*-
"""The phone page (clients/web/index.html) keeps trying the stream until the picture plays.

Issue #466: if the phone opens the viewer before the stream runs on the PC, the page used to
say "stream not available" and never try again. Now, after an error, it loads the same
playlist again every few seconds, keeps the message on screen while it waits, allows only
one retry to wait at a time, and stops retrying once the picture plays. A playlist from
another computer is still refused, and that refusal is not retried.

The page's script runs in Node (no browser) against a small fake video element and fake
timers, so no goggles, no PC server and no network are involved.
"""
import json
import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "clients", "web")
HREF = "http://192.168.1.23:8080/"

# A fake video element, fake timers and a driver. The page script runs in a new vm context
# with these globals; "error" and "playing" fire the page's listeners, "advance:<ms>" runs
# the timeouts that are due (intervals are ignored: the playback-rate poll is not under test).
_HARNESS = r"""
const vm = require("vm");
function makeRun(page, href, steps) {
  let now = 0, nextId = 1;
  const timers = new Map();
  const listeners = {};
  const sets = [];
  const video = {
    paused: false, seeking: false, currentTime: 0, playbackRate: 1,
    buffered: { length: 0, end() { return 0; } },
    _src: "",
    get src() { return this._src; },
    set src(v) { this._src = v; sets.push(v); },
    addEventListener(t, f) { (listeners[t] = listeners[t] || []).push(f); },
    play() { return undefined; },
  };
  const waiting = { hidden: false, textContent: "waiting for a key picture" };
  const doc = {
    getElementById(id) { return id === "v" ? video : (id === "waiting" ? waiting : null); },
    addEventListener() {},
  };
  const ctx = {
    document: doc,
    location: { href: href, search: new URL(href).search },
    URL: URL, URLSearchParams: URLSearchParams,
    setTimeout(fn, ms) { const id = nextId++; timers.set(id, { due: now + ms, fn: fn }); return id; },
    clearTimeout(id) { timers.delete(id); },
    setInterval() { return 0; },
    clearInterval() {},
  };
  vm.runInNewContext(page, ctx);
  const snap = (step) => ({ step: step, sets: sets.slice(), waitingHidden: waiting.hidden,
                            waitingText: waiting.textContent, pending: timers.size });
  const log = [snap("start")];
  for (const step of steps) {
    if (step === "error" || step === "playing") {
      for (const f of (listeners[step] || [])) { f(); }
    } else if (step.startsWith("advance:")) {
      const target = now + Number(step.slice("advance:".length));
      for (;;) {
        let next = null;
        for (const [id, t] of timers) {
          if (t.due <= target && (next === null || t.due < timers.get(next).due)) { next = id; }
        }
        if (next === null) { break; }
        const t = timers.get(next);
        timers.delete(next);
        now = t.due;
        t.fn();
      }
      now = target;
    } else {
      throw new Error("unknown step " + step);
    }
    log.push(snap(step));
  }
  return log;
}
"""


def _page_script():
    with open(os.path.join(WEB, "index.html"), encoding="utf-8") as fh:
        page = fh.read()
    m = re.search(r"<script>(.*?)</script>", page, re.S)
    assert m, "index.html must keep its viewer script inline"
    return m.group(1)


def _run(steps, href=HREF):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed: the page script needs a JS engine to run")
    script = "const page = %s;\nconst HREF = %s;\nconst STEPS = %s;\n%s\n" % (
        json.dumps(_page_script()), json.dumps(href), json.dumps(steps), _HARNESS)
    script += "console.log(JSON.stringify(makeRun(page, HREF, STEPS)));"
    res = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def test_after_an_error_the_same_stream_is_tried_again_and_the_message_stays():
    log = _run(["error", "advance:10000"])
    err = log[1]
    assert err["waitingHidden"] is False
    assert err["waitingText"].startswith("stream not available")
    after = log[2]
    assert len(after["sets"]) == 2, "the page did not try the stream again after an error"
    assert after["sets"] == ["/stream/live.m3u8", "/stream/live.m3u8"]
    assert after["waitingHidden"] is False
    assert after["waitingText"].startswith("stream not available")


def test_only_one_retry_waits_at_a_time():
    log = _run(["error", "error", "error"])
    assert log[1]["pending"] == 1
    assert log[2]["pending"] == 1, "a second error scheduled another retry"
    assert log[3]["pending"] == 1


def test_the_retries_go_on_until_the_picture_plays_and_then_stop():
    log = _run(["error", "advance:3000", "error", "advance:3000", "playing", "advance:60000"])
    assert len(log[2]["sets"]) == 2  # first retry ran
    assert log[3]["pending"] == 1  # second error: one retry waiting again
    assert len(log[4]["sets"]) == 3, "the second retry did not happen"
    playing = log[5]
    assert playing["waitingHidden"] is True
    assert playing["pending"] == 0, "a retry is still waiting once the picture plays"
    assert len(log[6]["sets"]) == 3, "the page kept retrying while the picture played"


def test_no_retry_is_scheduled_when_the_picture_plays():
    log = _run(["error", "playing", "advance:60000"])
    assert log[2]["pending"] == 0
    assert len(log[3]["sets"]) == 1
    assert log[3]["waitingHidden"] is True


def test_a_refused_playlist_from_another_computer_is_not_retried():
    log = _run(["error", "advance:60000"], href=HREF + "?src=http://evil.example/x.m3u8")
    assert log[0]["waitingText"].startswith("refused")
    assert log[-1]["sets"] == []
    assert log[-1]["pending"] == 0
