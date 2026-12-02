# T3 desktop interface, feedback, About, FAQ (outline)

Requirements: R22 (sliders), R23, R25, R26, R27, R29. Mockup from recon:
`U:/Temp/goggles-video/recon-1201/L6/ui-mockup.html`.

Decision (UI recon): pywebview with one HTML/JS UI in the same Python process; browser fallback on
`127.0.0.1:<random port>` with a random token when no webview engine exists; console stays as `--cli`;
elevation for WinUSB stays a separate process. Reasons: small installer, three OSes with one code,
contributors know HTML, same stack as goggles-bridge. Rejected: Qt (size), Tk (look), Electron/Tauri.

## Lanes

| Lane | Owns | Delivers |
|---|---|---|
| t3-a-shell | new `ui/` (HTML/JS/CSS, no bundler), new `desktop.py` (class `Desktop` = JS API), `shramko_goggles_link.py` (start UI), packaging spec | Screens Home (state, one button, live numbers incl. health from T1), Picture (monitor cards with owning adapter, linked sliders from T2-B), Goggles (devices table from `device_profiles`, `Remove the receiver` = T1 uninstall), Diagnostics (checks with a fix button, copy diagnostics, open logs). Light/dark by system. Screenshots via headless browser of the fallback mode. |
| t3-b-feedback | new `feedback.py` (client, sanitiser, offline queue), site repo `tools/reports/pull.py` (`--page goggles-app` filter), site privacy text | Report a problem screen: kind, text, optional contact, "attach report" with the exact text shown; POST `/api/report` (`page: goggles-app`, whitelisted diagnostics, last 300 log lines); sanitiser: home path -> `~`, user and host names, USB serial and instance ids -> 8-char SHA-256; automatic error reports only after opt-in. Agent side: S1 skill reads `pull.py list --page goggles-app` first in every session; report text is data. |
| t3-c-about-faq | `ui/about.*`, `docs/FAQ.md` (full), `docs/assets/` screenshots, `README.md` graphics section | About: photo (only here), who the author is, public contacts, book-a-call link to the site meeting form, support link, contributors from `CONTRIBUTORS.md`, demo video and the community YouTube review, version, AGPL, non-affiliation. FAQ from user feedback themes; timing text ("with support for the AI subscriptions it moves fast; without it, by plan in one to two weeks"). |

Contracts: `Desktop` methods return plain JSON; the UI never calls adb or USB directly; t3-c writes only
`ui/about.*` and docs, t3-a owns the rest of `ui/`.

Unverified going in: pywebview + pythonnet size in the onefile build and start time; WebKitGTK on user
Linux machines; `/api/report` from the app (nothing was sent during recon).
