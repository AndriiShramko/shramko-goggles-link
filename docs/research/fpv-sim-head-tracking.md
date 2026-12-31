# Which FPV simulators accept head tracking?

Research for [issue #35](https://github.com/AndriiShramko/shramko-goggles-link/issues/35), sources checked 2026-12-20. Read-only work: public sources only, no commands run on any goggles, and no game installed or launched.

Shramko Goggles Link reads the head pose from the DJI goggles' gyro and forwards it to [opentrack](https://github.com/opentrack/opentrack) on UDP port 4242 (`eyepiece-pc/eyepiece_pc.py`, described in [AGENTS.md](../../AGENTS.md)). opentrack then drives a simulator by emulating the TrackIR and FreeTrack protocols. A simulator can therefore use this head tracking when it **reads TrackIR or FreeTrack** (directly or through opentrack), or when it has **its own head-look**. This report answers, for the simulators named in #35, which of those is true.

## The table

| Simulator | Head tracking | How | Source (checked 2026-12-20) |
|---|---|---|---|
| **Liftoff** (Steam 410340) | **No** — TrackIR announced as *planned*, not shown as shipped | No TrackIR/FreeTrack/opentrack input and no own head-look found in the sources checked. The developers' Steam post says TrackIR support is "planned"; no TrackIR appears in the patch notes checked through Milestone 1.7.0 (2026-02-10) or the Liftoff 2.0 update | [Steam Community "Head tracking in VR"](https://steamcommunity.com/app/410340/discussions/0/3815167348906560895/) (developer: "We have support planned for integrating TrackIR"); [SteamDB patch 1.7.0](https://steamdb.info/patchnotes/21850975/) |
| **VelociDrone** | **No** | The official desktop manual documents no head-tracking, TrackIR, FreeTrack, opentrack or head-look option; the camera is switched with keyboard shortcuts (F, S, Space/P, arrow keys) and only static "Camera angle" / "Camera Field of View" settings exist | [VelociDrone desktop manual](https://www.velocidrone.com/desktop_manual) |
| **Uncrashed** (Steam 1682970) | **Not confirmed** | No reliable source found that confirms or denies TrackIR/FreeTrack/opentrack or an own head-look; absent from every compatibility list below; the Steam store description does not mention head tracking | [Uncrashed Steam Community hub](https://steamcommunity.com/app/1682970/discussions/) (no head-tracking thread surfaced) |
| **DRL Simulator** (Steam 641780) | **Not confirmed** | No reliable source found either way; absent from every compatibility list below | [DRL Simulator Steam Community hub](https://steamcommunity.com/app/641780/) (no head-tracking thread surfaced) |
| **TRYP FPV** (Steam 1881200) | **Not confirmed** | No reliable source found either way; absent from every compatibility list below; the Steam store description does not list head tracking | [TRYP FPV Steam store page](https://store.steampowered.com/app/1881200/TRYP_FPV_Drone_Racer_Simulator/) |
| **Tiny Whoop GO** (PC, Steam) | **No** (controller only) | The official site lists only "requires gamepad or RC controller" and mentions no head tracking, TrackIR, FreeTrack or opentrack; opentrack compatibility was not confirmed | [Tiny Whoop GO official site](https://www.tinywhoopgo.com/) |
| **Orqa FPV.SkyDive** (Steam 1278060) | **Yes — own mechanism** | Uses the head-tracker hardware built into Orqa goggles: a PPM signal leaves the goggles' head-tracker port over a 3.5 mm cable into an OpenTX radio's trainer port and is mapped to output channels (CH5–CH7) for the camera. The manual documents only this Orqa-hardware path and does not mention TrackIR/FreeTrack/opentrack, so whether the program's opentrack feed drives it is not confirmed | [Orqa "Headtracker Setup Manual"](https://orqafpv.freshdesk.com/support/solutions/articles/48001214399-headtracker-setup-manual) (last modified 2022-05-02) |
| **ShramkoGSFPV** (browser, MIT) | **Yes — own mechanism** | A dedicated "Goggles gyro" camera setting: the DJI goggles' gyro drives the camera, fed by the companion tool Shramko Goggles Link. Per its README it does **not** use TrackIR/FreeTrack/opentrack. Goggles 3: works; Integra: picture without head tracking; Goggles 2 / N3: beta, unverified | [ShramkoGSFPV GitHub README](https://github.com/AndriiShramko/ShramkoGSFPV) |

## None of these sims is on a standard head-tracking list

A useful negative result: **none of the eight appears on any of the maintained TrackIR / FreeTrack / opentrack compatibility lists** checked on 2026-12-20:

- [LookPilot — 784 games with head tracking](https://lookpilot.app/games-with-head-tracking) (TrackIR/FreeTrack protocol)
- [opentrack `facetracknoir supported games.csv`](https://github.com/opentrack/opentrack/blob/master/settings/facetracknoir%20supported%20games.csv) (880 entries)
- [PiHead Tracker — supported games](https://piheadtracker.com/en/games) (99 games with head tracking in the game's own settings)
- [Wikipedia — List of games compatible with FreeTrack](https://en.wikipedia.org/wiki/List_of_games_compatible_with_FreeTrack)
- [Wikipedia — List of TrackIR Enhanced games](https://en.wikipedia.org/wiki/List_of_TrackIR_Enhanced_games)

These lists are dominated by mainstream combat-flight, racing and truck sims; the niche FPV-drone-sim niche is essentially uncovered by all of them. That is consistent with the per-sim findings: head tracking is not a documented feature of these FPV sims.

## What this means for the goggles-link head-tracking feed

The program's feed goes to opentrack, which speaks TrackIR/FreeTrack. Of the eight sims:

- **Two have their own head tracking that does not use opentrack** — Orqa FPV.SkyDive (Orqa goggles' own head-tracker hardware, PPM into the radio) and ShramkoGSFPV (the DJI goggles' gyro through Shramko Goggles Link). For ShramkoGSFPV the integration is already dedicated; for Orqa it is tied to Orqa hardware, not to DJI goggles.
- **Two are documented as having none** — VelociDrone (official manual) and Tiny Whoop GO (official site lists a controller only).
- **One has TrackIR planned but not shown as shipped** — Liftoff.
- **Three could not be confirmed** — Uncrashed, DRL Simulator, TRYP FPV.

So, from public sources, **none of the eight is confirmed to read TrackIR/FreeTrack and ride the opentrack feed today**. Whether opentrack's other output modes (virtual joystick / mouse–keyboard) could drive the "not confirmed" three was not tested here and is left open.

## What could not be confirmed

- **Uncrashed, DRL Simulator, TRYP FPV** — no reliable source (official manual, Steam guide, or community post) was found that confirms or denies head tracking for any of the three. They are absent from every compatibility list above. Marked "not confirmed" rather than guessed, per the issue.
- **Orqa FPV.SkyDive's TrackIR/FreeTrack support** — the Orqa manual documents only the Orqa-goggles-hardware head-tracker path (PPM into the radio). Whether the sim also reads TrackIR/FreeTrack/opentrack on a PC, for a user without Orqa goggles, could not be confirmed from any source found.
- **Liftoff's planned TrackIR** — the developers' "planned" statement is undated in the thread found; whether it shipped after the patch notes checked (through Milestone 1.7.0, 2026-02-10, and the Liftoff 2.0 update) is not established.
- **opentrack's non-TrackIR outputs** for these sims — opentrack can also output a virtual joystick or mouse/keyboard; whether any of the eight accepts that as head-look was not tested.
- **Other platforms** — Tiny Whoop GO and Orqa FPV.SkyDive also exist outside Steam (mobile / browser); only the PC/Steam picture was checked here.
- **Undocumented in-game options** — a sim could carry a head-look option that no source documents; absence from a source is not proof of absence in the game.

## Findings

| # | Finding | Evidence |
|---|---------|----------|
| 1 | The goggles-link head-tracking feed reaches a sim only through opentrack's TrackIR/FreeTrack emulation, or through a sim's own head-look | [AGENTS.md](../../AGENTS.md) (`eyepiece_pc.py`: head pose → opentrack UDP 4242); opentrack docs |
| 2 | None of the eight named sims appears on any of the five maintained TrackIR/FreeTrack/opentrack compatibility lists checked | the five lists above |
| 3 | Orqa FPV.SkyDive and ShramkoGSFPV have their own head tracking, independent of TrackIR/opentrack | Orqa manual; ShramkoGSFPV README |
| 4 | VelociDrone (official manual) and Tiny Whoop GO (official site) document no head tracking | velocidrone.com/desktop_manual; tinywhoopgo.com |
| 5 | Liftoff's TrackIR is "planned" per the developers but not shown as shipped in the patch notes checked | Steam Community; SteamDB 1.7.0 |
| 6 | Uncrashed, DRL Simulator and TRYP FPV have no findable reliable source either way | multiple searches, 2026-12-20 |