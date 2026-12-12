# Issue #305: Analog receiver download button for the download page (prepared, NOT LIVE)

Status: **NOT LIVE. Do not publish this on the site yet.** Publish it only together
with the Shramko Goggles Link release that carries
[#301](https://github.com/AndriiShramko/shramko-goggles-link/pull/301) (the in-app
Analog receiver button). At the time of writing #301 is still open and the current
release (1.6.9) does not have that button, so the copy below keeps saying so.
When that release ships, the owner drops the "not in 1.6.9 yet" wording, keeps the
alpha and bench-only labels, and deploys the site change in the site repository
(the download page itself lives outside this repo, at
<https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/>; this repo holds no site
sources, only this prepared copy and the matching flagged lines in README.md and
docs/ecosystem.md).

## What #301 adds (checked 2026-12-12 on the open PR)

- A box in the Analog FPV panel ("Try it now, in this window" in #301; issue #305
  calls it the "Analog receiver" button): after a consent summary and a risk
  checkbox it downloads the sibling project's pinned one-click release
  `v0.3.1-alpha-oneclick`, checks its SHA-256, and runs that package's own
  launcher, with a status line and Stop in the drawer.
- Goggles 2, Integra and N3 never reach Start there (panel says "not yet").
- Checked on a real Goggles 3 (firmware 01.00.1400, no drone) by the PR author,
  including the corrected Stop; the window click-through itself is covered by the
  PR's tests, not by a hand click. #301 still needs the owner's merge and release.

## Exact copy for the download page (English; translate for pl/uk/ru by the site lane)

Line (publish from the #301 release on, without the bracketed not-yet clause):

> **Analog receiver (alpha, bench only, not for flying).** Already have Shramko
> Goggles Link? Open it and press **Analog receiver** in the Analog FPV panel:
> the app downloads the one-click package, checks it, and runs it for you, so
> there is no separate download to find. [Not in 1.6.9 yet: this button arrives
> with the release carrying #301.] No app yet? Take the same package straight
> from its release below.

Button (for people who land on the page without the app):

> [Download the Analog receiver one-click package (alpha) →](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/latest)

Notes for whoever turns this on:

- `releases/latest` resolved to `v0.3.1-alpha-oneclick` when this was prepared
  (SHA-256 of the zip `9198c795008b288470b5d296d4908bb473a560d2c83a6346d66b5bd1bd1200d9`).
  Re-check at activation: if the analog project has published a newer one-click
  release, update the site link and the version named here together with the pin
  inside #301 (a SHA-256 constant in its code), never the site link alone.
- Keep the honest limits next to the button: alpha, bench only, not for flying,
  DJI Goggles 3 on firmware 01.00.1400, NTSC analog camera. The release page
  itself carries the full list (cable, power, SAFETY.md / DISCLAIMER.md in the zip).
- Do not call the in-app button by a name the shipped release does not use. #301's
  drawer box is titled "Try it now, in this window"; if the shipped label differs,
  copy the shipped label into the line above at activation.

## Already done in this repo (stays honest before the release)

- README.md, under the download line: the same line and release link, flagged
  "alpha, not in 1.6.9 yet" and naming #301, so merging this before #301 does not
  promise a button that is not there. Same link again on the Shramko Analog FPV
  Link bullet in "Related open projects".
- docs/ecosystem.md, Site row: the button recorded as proposed/prepared, not live,
  pointing here.
- tests/test_305_analog_site_note.py pins the link, the alpha/bench labels, the
  "not in 1.6.9 yet" flag and this NOT LIVE marker; at activation, update that
  test together with the README wording.

## Not verified

- The live site page (it is in the site repository, not this one): no site file was
  changed here, and the button above is prepared copy, not a deployed button.
- Which exact in-app label the shipped release carries (see the note above).
- pl/uk/ru translations of the copy (site lane, as with the phone page).
