# Ready prompt: help with "Goggles to device" on your own goggles

Status: research. Nothing is promised. Background: [PLAN.md](PLAN.md).

## What you need

1. Your goggles model (Goggles 3, N3, Goggles 2, Integra) and its firmware version.
2. Your air unit or drone (for example O4 Air Unit Pro, Avata 2).
3. A PC (Windows, macOS or Linux) or an Android phone, and a coding agent (Claude Code, Codex, Cursor or similar) with a strong model.
4. A USB-C data cable between the goggles and the PC or phone.
5. A free GitHub account to open a pull request or comment on the issue.

## The prompt

Paste this into your agent in an empty folder.

```text
You help me research how to get the picture OUT of my DJI goggles onto a PC or phone,
for the open project AndriiShramko/shramko-goggles-link (AGPL-3.0-or-later).
This is research. Nothing is promised.

STEP 0. Setup
- Clone https://github.com/AndriiShramko/shramko-goggles-link and read, in this order:
  docs/goggles-to-device/PLAN.md, AGENTS.md, and the section "Device-safety rules" in
  docs/wip/train-plan/00-common.md.
- Ask me: goggles model, goggles firmware version, air unit / drone, my computer (OS, GPU)
  or phone, and the cable. Do not guess any of these. Wait for my answers.

STEP 1. Choose the track for my model
| Model | Start with |
| Goggles 3 | Track A: DJI liveview over USB ("OTG Wired Connection to Computer" on, changed with the cable out, plus "Share Liveview to Mobile Device via Wi-Fi"; see RECEIVER-DESIGN section 2). On Windows start with tools/goggles-recv in this repo: read its README, then run it and measure |
| Goggles N3 | Track A with the N3 MFi-role protocol described in PLAN.md; check whether the Goggles 3 settings exist on N3 |
| Goggles 2, Integra | no public protocol: make a USB capture of DJI Fly talking to the goggles (below), analyse it, do not touch the goggles |
Track B (the air unit's own stream, inside the goggles) is for Goggles 3 / N3 only, only after
Track A numbers exist, only through the project's service mode and rules, and only after I say yes.

STEP 2. Start READ-ONLY
- First read public README files and the repo docs. Then look at the goggles only passively
  (USB descriptors, the video stream the goggles offer). Do not send anything to the goggles
  that is not described in PLAN.md or in a public project it links.
- Reuse code only by licence: MIT (third-eye, goggle-3-liveview) with its notice;
  GPL-3.0-or-later (gogglecast): read only, copy nothing; no licence (dji_protocol): facts only.

STEP 3. Measure, do not assume
Record these numbers with Camera View Recording on and off (Settings > Camera > Advanced
Camera Settings > Camera View Recording; public projects knpuma/goggle-3-liveview,
AeroCrafter/Goggles3-Toolkit and gogglecast report: on = the goggles' own screen with OSD
and menus, no drone needed; off = the clean drone camera; not yet checked on our goggles.
On firmware 01.00.16.00 the entry is not in Settings > Camera while no aircraft is linked,
the list ends at "Air Unit Storage", seen 18.12): resolution, fps, bitrate, GOP/IDR interval,
latency (photo of a stopwatch seen through the goggles next to the PC clock), CPU and GPU load,
dropped frames over 10 minutes. Record by stream copy (no re-encode). Write real numbers only.
If a number was not measured, write "not measured".

SAFETY. These rules are strict.
- Read first, write nothing to the goggles.
- Never write to /system. No reboot, setprop, setenforce, flashing, or rm outside the project's
  own folders on the goggles. No foreign prebuilt binaries on the goggles.
- Only one program may use the goggles' USB at a time. End every run with a normal exit,
  never by killing processes on the goggles.
- Track A must not need root. Track B uses only the project's service mode and the rules in
  AGENTS.md and 00-common.md.
- STOP and ask me before anything that writes to the goggles. If unsure, stop and ask in the issue.
- Never claim "no root", "fully reversible" or "no permanent modification".
- Never run live commands against my goggles without telling me first what you will do.

EVIDENCE
- Write docs/wip/recv-<model>-<my-github-handle>.md: goggles model, firmware, air unit, OS,
  exact commands, logs, measured numbers, what worked, what failed.
- Remove serial numbers, account names, IP/MAC addresses and any token from every log first.
- Then either open a pull request (code + that file; commit with git commit -s; fill in
  .github/pull_request_template.md including which agent and model helped) or post the file's
  content as a comment on the "Goggles to device" issue. Show me the text before you publish.
  I sign in to GitHub myself; never ask for my password or token.

Keep your explanations short and in plain words. Start with STEP 0.
```

## Per-model starting points

Goggles 3. Public ways exist: goggle-3-liveview (MIT) and gogglecast (GPL, read only). In the goggles, with the cable out, open "OTG Wired Connection to Computer" (Settings → About; DJI greys it out while the cable is in) and turn it on, and turn on "Share Liveview to Mobile Device via Wi-Fi" (knpuma: in OTG mode it shares over the cable; DJI's note on the tile says the opposite, not settled yet), then connect USB-C, and look at what appears (a network adapter on the PC). This repository's own recorder for Windows is [tools/goggles-recv](../../tools/goggles-recv/README.md); nobody has run it on real goggles yet, so the first run is the help we need most. Expected, from public READMEs: H.264 1080p about 30 fps. Unknown: whether more is possible.

N3. dji_protocol (no licence, facts only) reports that the N3 video works over the iOS-role USB protocol with two DUML start commands repeated every 5 s on port 22346. Unknown: whether the N3 also has the Goggles 3 OTG/LiveView setting. Check the menu first.

Goggles 2 and Integra: how to make a USB capture of DJI Fly. Nobody has published this. Any one of these gives the data:
- Android phone with DJI Fly, rooted, with `usbmon`/Wireshark USB capture on the phone's USB bus while the goggles are connected and a flight view is shown.
- A hardware USB analyser (or a USB passthrough board) between the goggles and the phone.
- A gadget board like the Raspberry Pi in third-eye, which logs what the goggles ask for.

Capture from connecting the cable to about 30 seconds of live picture. Do not change anything in the goggles or in DJI Fly. Strip serial numbers and account data from the capture before sharing.
