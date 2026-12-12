# Tasks for streaming developers (NVENC/AMF/QSV, capture, decoders)

You know video encoders, screen capture or decoders and want to help pilots see their PC screen in their DJI
goggles. These are open tasks of that kind. Each was free when this page was written: no assignee, no open pull
request on it, nobody had written "I'll take this". Before you start, open the issue, check that this is still true
and write "I'll take this" there, so two people don't do the same thing. The first task takes about an hour with an
AI chat.

How to send work, sign off (`git commit -s`) and get credited: [CONTRIBUTING.md](../../CONTRIBUTING.md).

The encoder rules are strict (see [docs/ARCHITECTURE.md](../ARCHITECTURE.md), encoder requirements): 1080p exact,
one reference picture per frame (the SPS may allow up to 2, as our `-refs 1` NVENC stream does), no B-frames,
Annex-B with an access unit delimiter, `frame_num` as our encoders write it (8 bits, measured 2026-12-12). A change to them must be
re-checked on live goggles. These tasks are research and test reports: no commands on goggles other than running the
released program, and no latency or speed number in our texts unless it was measured on goggles.

## 1. Laptops with NVIDIA + Intel graphics: why NVENC fails with ddagrab (about an hour)

**Why pilots need it:** on many gaming laptops the desktop is drawn by the Intel chip, and the program can end up on
a slower encoder than the NVIDIA card could give (#3).

**Level:** `level: 20$-chat` · **Issue:** [#29](https://github.com/AndriiShramko/shramko-goggles-link/issues/29)

### Prompt for your AI agent

```
Answer issue #29 of https://github.com/AndriiShramko/shramko-goggles-link from public sources. Give a
link for every claim, say clearly what you could not confirm, and do not run any commands on goggles.
For each option give the exact ffmpeg command. Then compare each option with what the program does
today: read the ddagrab commands in eyepiece-pc/eyepiece_pc.py (the single -filter_complex graph, the
hwdownload path and dda_device) and say which options it already uses. Finish with a short table of
findings.
```

### Done when

- [ ] A comment in #29 (or a pull request adding `docs/research/hybrid-laptop-nvenc.md`) with the options ranked,
      the exact ffmpeg command for each and a link for each claim.
- [ ] Each option says whether `eyepiece-pc/eyepiece_pc.py` already uses it (the ddagrab commands there).
- [ ] Frame rates appear only where you ran the command yourself (`-f null -`, no goggles needed), with the laptop
      model; everything else is in a "not confirmed" list.

## 2. A home method to measure PC-screen-to-goggles latency

**Why pilots need it:** we do not quote a latency number because we have not measured it end to end; a method
anyone with goggles can repeat would change that.

**Level:** `level: 20$-chat` · **Issue:** [#34](https://github.com/AndriiShramko/shramko-goggles-link/issues/34)

### Prompt for your AI agent

```
Answer issue #34 of https://github.com/AndriiShramko/shramko-goggles-link from public sources: proven
home methods to measure the delay from a PC screen to DJI goggles (phone slow-motion video of a PC
timer and the eyepiece side by side, LED + photodiode with a microcontroller, open-source latency
testers), their accuracy, and what frame rate and how many samples give a trustworthy number. Give
a link for every claim, say clearly what you could not confirm, and do not run any commands on
goggles. Finish with a short how-to.
```

### Done when

- [ ] A comment in #34 with a short how-to, the expected error of each method and a link for each claim.
- [ ] The how-to says which frame rate and how many samples it needs, and why.
- [ ] Measured numbers appear only if you measured them on your own goggles, with the raw numbers and how you
      measured; this task does not put a latency number into the README or the program.

## 3. Intel Quick Sync (`h264_qsv`) on a real Intel PC

**Why pilots need it:** laptops with Intel graphics only, and Intel Arc cards, get the `h264_qsv` encoder, which has
never run on real Intel hardware in our tests.

**Level:** `level: 20$-chat` (test on your goggles) · **Issue:** [#37](https://github.com/AndriiShramko/shramko-goggles-link/issues/37)

### Prompt for your AI agent

```
Turn my notes and this log into a short test report for issue #37 of
https://github.com/AndriiShramko/shramko-goggles-link: goggles model and firmware, OS and version,
graphics card, which encoder the program chose, fps, how long it ran, what I saw in the goggles and
what went wrong. If I also ran eyepiece-pc/selftest.py, add its output. Remove serial numbers and
personal paths.
```

### Done when

- [ ] A comment in #37 with the report (the issue's test report template: chosen encoder, fps, how long it ran) and
      the log attached; the program was the released one from the website or your own build from these sources.
- [ ] Optional, without goggles, from a source checkout: the output of
      `python eyepiece-pc/selftest.py --encoder h264_qsv` (a loopback check: the real sender, a fake receiver and an
      ffmpeg decode) is in the same comment.
- [ ] If the encoder failed: the error lines from the log are quoted as they are.

## More

The `level: pro` list and the lanes people are on now: [CONTRIBUTING.md](../../CONTRIBUTING.md#start-here-contribute-with-your-ai-agent).
Tasks for USB and goggles-firmware people: [for-dji-goggle-hackers.md](for-dji-goggle-hackers.md).
