# Our projects for DJI goggles: one map

Shramko Goggles Link is not one program but a family of open projects for DJI goggles. This page lists all of them,
shows which platform can do what, and proposes where every app shows "Our projects for DJI goggles" and "Build it
with us", with the same names everywhere. The same list as data, for every app to read, is
[ui/ecosystem.json](https://github.com/AndriiShramko/shramko-goggles-link-mobile/blob/main/ui/ecosystem.json) in the
phone apps' repository (format in its `ui/README.md`).

Status words mean the same in every project: *released* (available), *beta*, *alpha*, *experimental*, *in
development*, *research*, *prototype*, *not supported yet*. Nothing is called "works" before a check on real goggles.

## The projects

| Project | What | Platforms | Status | How to join |
|---|---|---|---|---|
| [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link) ([download page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/)) | Your computer's screen in DJI Goggles 3 or Integra over the USB cable: any simulator, 360 videos, head tracking on Goggles 3 | Windows; Mac (Goggles 3); Linux (Goggles 3) | Windows released; Mac beta; Linux experimental; Goggles 2 experimental; N3 beta (PC screen on firmware 01.00.0900) | [CONTRIBUTING.md](../CONTRIBUTING.md) |
| [Shramko Goggles Link Mobile](https://github.com/AndriiShramko/shramko-goggles-link-mobile) ([page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/phone/)) | Your phone's screen in DJI Goggles 3 or Integra: "Shramko Goggles Link for Android" and "for iPhone" | Android, iPhone | Prototype: does not stream yet | Its umbrella task ([AndriiShramko/shramko-goggles-link-mobile#1](https://github.com/AndriiShramko/shramko-goggles-link-mobile/issues/1)) |
| [Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link) | Analog 5.8 GHz FPV in DJI Goggles 3, software first | Goggles 3 | Alpha: on the bench, not for flying | [Start here: pick a task](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28) |
| [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV) ([play](https://gsfpv.flyreelstudio.eu/en/)) | Our free FPV drone simulator in the browser; fly it in your goggles with Shramko Goggles Link | Web | Released | [On GitHub](https://github.com/AndriiShramko/ShramkoGSFPV) |
| [Goggles to a PC or phone](goggles-to-device/PLAN.md) | The goggles' picture on a PC or a phone; a first recorder script for Windows, not tried on goggles yet | Windows; Android and iPhone planned | Research | [#229](https://github.com/AndriiShramko/shramko-goggles-link/issues/229), [#280](https://github.com/AndriiShramko/shramko-goggles-link/issues/280) |
| [vista-goggles-relay](https://github.com/EklavyaSehraway/vista-goggles-relay) (community project by EklavyaSehraway) | Vista / Air Unit picture on Goggles 3 through DJI FPV Goggles V1 and a Mac, using this program's receiver | Mac | Experimental; not live-verified (we have not run it on our own goggles) | Its repository; coordination in [#285](https://github.com/AndriiShramko/shramko-goggles-link/issues/285) |
| [Discord: Shramko Team FPV Toolbox](https://discord.gg/rRDyyAXRv5) | One server for all these projects: ask, show your flight, meet pilots and builders | any | Open | Join the server |

### Vista / Air Unit relay (#285): the exact path, its limits, safety, licensing

[vista-goggles-relay](https://github.com/EklavyaSehraway/vista-goggles-relay) is an experimental community project by
EklavyaSehraway, licensed AGPL-3.0. It reuses this program's
receiver for the Goggles 3 side; all credit for the relay goes to its author. **Not live-verified:** we have not run
it on our own goggles, so nothing here claims how well it works.

The path, exactly: Vista or DJI Air Unit, by radio, to **DJI FPV Goggles V1**, then by USB to **a Mac**, then by USB
to **DJI Goggles 3**. The Goggles 3 do not receive the Vista / Air Unit radio; the V1 goggles do, and the Mac relays
the picture. Two USB cables, both to the Mac; there is no direct V1 to Goggles 3 cable. Not for Goggles 2 or
Goggles Integra.

| Host | Relay |
|---|---|
| Mac | Experimental, the author's build; not live-verified by us |
| Windows | Not there yet: subtask R1 in [#285](https://github.com/AndriiShramko/shramko-goggles-link/issues/285), in development |
| Linux | Not there yet: subtask R2 in [#285](https://github.com/AndriiShramko/shramko-goggles-link/issues/285), in development |

Work on the subtasks (R1 Windows port, R2 Linux port, R3 Mac polish, R4 docs in the relay's own README) goes to the
author's repository once the author welcomes outside help, recorded in #285. Until then, comment in #285 with the
subtask and your setup (OS, which goggles you have), and do not open issues or pull requests in the author's
repository yet. That is why no person or pull request is named for a subtask here yet.

Safety rules for every subtask (from #285; anything that changes what is sent to either pair of goggles goes through
a separate goggles-safety review):

- Nothing writes to `/system`; no reboot, no `setprop`, no `setenforce`.
- No third-party prebuilt binaries on the goggles; test only with the program from the website or your own build
  from source.
- Never run a launcher or the relay just to see its options: read the code (`argparse`, `main()`).
- Address each device by its USB bus name, never by plugging order.
- "Works" is true only after a check on real goggles; otherwise write "not live-verified".
- Remove serial numbers and tokens from every log you post.

Licensing: the relay is AGPL-3.0 and reuses this program's receiver; this program is AGPL-3.0-or-later.

## What each platform can do

Rows are where you run something, columns are what you want in or from the goggles. "Via B" means the phone is
mirrored to a computer that runs Shramko Goggles Link (way B of the phone apps).

| | PC screen to goggles | 360 video | Simulator in goggles | Analog FPV | Stream from goggles | Phone to goggles |
|---|---|---|---|---|---|---|
| **Windows** | released (Goggles 3, Integra; Goggles 2 experimental) | released (1.5.0) | released | alpha, through Shramko Analog FPV Link (panel in the window) | research (recorder script) | via B: Android with scrcpy, iPhone with an AirPlay receiver; not tested by us |
| **Mac** | beta (Goggles 3) | not listed for the Mac app | beta, as any screen content | not listed | research | via B: iPhone with the Mac's AirPlay Receiver, Android with scrcpy; not tested by us |
| **Linux** | experimental (Goggles 3, not run by us) | not listed | experimental, as any screen content | not listed | research | via B: Android with scrcpy, iPhone with UxPlay; not tested by us |
| **Android** | — | — | — | — | research (#229) | prototype (Shramko Goggles Link for Android); cable route is research |
| **iPhone** | — | — | — | — | research (#229) | prototype (Shramko Goggles Link for iPhone); through a computer first, cable is research |

N3: in beta since 1.7.2: the PC screen starts from the window on firmware 01.00.0900; try it on yours and press Report a problem in either case, also when it works. Mac and Linux: not yet.

## Where "Our projects" and "Build it with us" sit in each app (proposal)

Two names, the same in every app, site page and README, translated with the app's own strings:

- **Our projects for DJI goggles**: the list above, read from `ecosystem.json`, each card with its status and a
  "how to join" link.
- **Build it with us**: the contributor levels (`level: 20$-chat`, `agent-100`, `agent-200`, `pro`) with tasks,
  the "Give this to your AI agent" idea, and the credit (CONTRIBUTORS.md, the Community tab).

| App | Existing today | Proposed |
|---|---|---|
| Windows program (`gui/ui/`) | Community tab with "Join us — no programming needed" (the feed's `join` list, English only); "Being built now" list (fixed HTML + `gui/community.py` `LINKS`); Analog panel | A section "Our projects for DJI goggles" in the Community tab, read from `ecosystem.json` published on `update-feed` (needs a release: `gui.community.validate()` drops unknown feed keys, so a separate file and a reader are needed: [AndriiShramko/shramko-goggles-link#288](https://github.com/AndriiShramko/shramko-goggles-link/issues/288)); "Being built now" becomes the projects with status in development / research / prototype; the Community tab's join block is titled "Build it with us" |
| Mac app (`mac-app/`) | People sheet with a fixed "Join in" grid (`PeopleSheet.swift`), links as a fixed enum (`ProjectLink.swift`) | The same two sections: "Our projects for DJI goggles" from `ecosystem.json`, "Join in" renamed "Build it with us"; a new Mac build |
| Phone apps (`ui/` of the mobile repository) | Tabs "Projects" (`#/projects`, title "Our projects for DJI goggles", cards from `ecosystem.json`) and "Build" (`#/build`, title "Build it with us", the four levels): prototype | Keep; the native apps read the published `ecosystem.json` instead of the bundled copy when online |
| Site (`drony-bydgoszcz.flyreelstudio.eu`) | `GogglesFamily` row "three open-source tools" at the foot of the goggles and analog pages; analog teaser on the goggles page | A fourth card for the phone apps; the phone page `/en/dji-goggles/phone/`; the same two headings on the goggles, analog and phone pages; an "Analog receiver" download button on the goggles download page (alpha, bench only, leading through the program's Analog FPV panel and the analog release list, not to the old v0.3.1; the app itself has no such button, [#301](https://github.com/AndriiShramko/shramko-goggles-link/pull/301) was closed without merge): prepared, not live, in [docs/wip/305-analog-receiver-site.md](wip/305-analog-receiver-site.md) |
| READMEs | Main: "Related open projects (the Shramko FPV family)", "Build it with us: the team"; mobile: "Part of one ecosystem", "Build it with us" | Main README's family list links this map; every repository of the family has both sections with these names |

Rules for every place: one feature per screen; new things labelled honestly (prototype, research, experimental); the
site links carry the program's UTM tags only on our own hosts (`gui/links.py`).
