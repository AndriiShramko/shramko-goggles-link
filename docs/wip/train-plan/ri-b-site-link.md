# RI-B site: hand out a GitHub link after the form, list every version, stop storing the file

Work in the site repo `C:/dev/shramko-drony-bydgoszcz`, new worktree on branch `ri-b-site-link` cut from
the site's `main` after the train-1 site branch (`t1-c-texts`) and the near-term "site versions" lane
(below) are deployed. Never inside the main checkout. Read `00-common.md` first (contracts 11, 15-18).
Layer 3 of the RI decision: the site hands out only a link to the immutable release in
`AndriiShramko/shramko-goggles-link-downloads`; the server neither stores nor serves the file. The
e-mail form stays mandatory in front of every version (`EMAIL_OPTIONAL = false`, pinned by a test).
Nothing is deployed by the lane; the lead deploys with `deploy/deploy.sh` after review.
Revised 2026-12-02 after `ri-review.md` (see `ri-review-response.md`): the site is the only clickable
route to the files; the residual bypass and the rollback threshold are written in `00-common.md`
"Accepted residuals of RI" (R1), and our own tools' downloads never count as leakage (stage 5).
The code of stages 1-6 can be written and tested before the first CI release exists (fixtures); only
the deploy waits for it and for trial check T12 (`ri-d-trial-run.md`).

Owner requirement R39 (2026-12-01 ~22:15): the user can choose a version; previous versions stay
downloadable (a new version may fail for someone the previous one worked for). Each version carries a
short honest note of which goggles protections it lacks, and a `withdrawn` flag for a version we pull.

## Who does what in the same files (designed together with m-b)

| Lane | When | Does |
|---|---|---|
| site versions (near-term, NOT started by this plan; the lead opens it right after 1.3.0) | after 1.3.0 deploy | schema 2 below with `delivery: "server"` only: version list for `windows-x64`, "Previous versions" block, per-version signed link, files of all listed versions on the server behind the form |
| ri-b (this lane) | after "site versions" is deployed and the first CI release exists (ri-a stage 5) | `delivery: "github"`: link to the downloads repo through a server redirect, server copies removed, counts, rollback, verify-live |
| m-b | after ri-b is deployed | adds `macos-*` platforms (each with its own version list and `testedBy` per version), the platform picker, platform in admin and CSV; its stages 1-2 shrink to "add platforms to the existing schema 2" |

If ri-b starts before "site versions" exists, ri-b does that lane's work first as its stage 1 (same
shape, same tests).

## The release file, schema 2 (amends contract 11; the shape every lane uses)

```
{"product": "Shramko Goggles Link", "schema": 2, "linkTtlMinutes": 30, "maxDownloadsPerLink": 5,
 "platforms": {
  "windows-x64": {
   "namePattern": "ShramkoGogglesLink-Setup-{version}.exe",
   "versions": [
    {"version": "1.4.0", "date": "2026-12-20", "bytes": 53600000, "sha256": "<64 hex>",
     "delivery": "github",
     "url": "https://github.com/AndriiShramko/shramko-goggles-link-downloads/releases/download/windows-x64-v1.4.0/ShramkoGogglesLink-Setup-1.4.0.exe",
     "tag": "windows-x64-v1.4.0", "build": "ci", "signed": false,
     "lacks": {"en": "", "pl": "", "uk": "", "ru": ""},
     "withdrawn": false, "withdrawnWhy": null},
    {"version": "1.3.0", "date": "2026-12-02", "bytes": 53544240, "sha256": "cbd33fde...a8676",
     "delivery": "server", "url": null, "tag": null, "build": "laptop", "signed": false,
     "lacks": {"en": "<one sentence>", "pl": "...", "uk": "...", "ru": "..."},
     "withdrawn": false, "withdrawnWhy": null},
    {"version": "1.2.0", "...": "...",
     "lacks": {"en": "No goggles model check before writing, no dm-verity check of /vendor, no heat pause, ..."},
     "withdrawn": false, "withdrawnWhy": null}]}}}
```

Rules (the near-term lane implements them now; RI only adds the `github` value and its fields):
- Required per version: `version`, `date` (YYYY-MM-DD), `bytes`, `sha256`, `delivery`, `lacks` (four
  languages, each at most 240 characters, empty string = nothing known missing), `withdrawn`. The file
  name is `namePattern` with the version. Optional and ignored by a reader that does not know them:
  `url`, `tag`, `build`, `signed`, `testedBy` (m-b).
- `delivery`: `"server"` (file in `$BASE/files/`, today's path) or `"github"` (RI). A reader that does
  not know a value skips that version with one log line; the near-term reader knows only `server`.
- `github` needs `url` matching exactly
  `^https://github\.com/AndriiShramko/shramko-goggles-link-downloads/releases/download/<platform>-v<version>/<name>$`
  and `tag` = `<platform>-v<version>` (contract 18); any other host or path -> the version is not offered.
- Main button = the highest non-withdrawn version (semver order, not list order). Others = "Previous
  versions". A withdrawn version is listed with `withdrawnWhy` (four languages) and never gets a link.
- Schema 1 is still read (top-level fields = one `windows-x64` version with `delivery: "server"` and
  empty `lacks`).
- The `lacks` note is written by the lead from the release notes and the train plans; never "safe",
  only what is missing (example source for 1.2.0: t1-a's list of guards that 1.3.0 added).

## What exists (site `t1-c-texts`, 2026-12-01)

| What | Where |
|---|---|
| Release reader (schema 1, one version), validation, cache by stat | `api/server.py` `goggles_release` (1606) |
| File check before any link: size every call, SHA-256 once | `api/server.py` `installer_state` (1635) |
| Signed link `lead.exp.sig` (HMAC, not bound to a file name) | `make_dl_token` (1662), `check_dl_token` |
| Offer returned with the lead answer | `download_offer` (1678) |
| Per-link cap and `downloads.jsonl` | `_dl_counts` (1694), `record_download` (1705) |
| File route via nginx `X-Accel-Redirect`; old link `/go/dl-goggles` -> form | handler `_dl` (2452), `_go` (2555) |
| Release tool | `tools/goggles/set_release.py` `measure` (24), `main` (33) |
| Files on the hub: `$BASE/files/` mounted read-only into `drony-web` and `drony-api` | `deploy/README.md` (32, 148-175), `deploy/deploy.sh --sync-files` |
| Live check of the gate: doors closed without a lead, four pages show name/version/SHA-256, real browser form -> link -> HEAD/GET size and SHA-256 | `web/scripts/verify-live.mjs` block 6 (377-~440) |
| Server tests | `api/tests/gate.py`, `api/tests/smoke.py` |

## Stages

1. **Schema 2 reader with `github` delivery** (think). `goggles_release()` returns
   `{ttl, cap, platforms: {pid: {name_pattern, versions: [..validated..]}}}`; the rules above, each
   refusal one log line naming platform, version and field. `installer_state` applies only to
   `server` versions; a `github` version is offered without any local file.
   Ready: `api/tests/release_schema.py` (new or extended): schema 1 -> one server version; a `github`
   version whose `url` points at another repo, another host, `http:`, another tag or a name not matching
   `namePattern` -> not offered; withdrawn -> listed, no link; two versions -> main = highest
   non-withdrawn even when the list is out of order; `lacks` missing a language -> not offered.
2. **set_release.py from the official record** (by spec). New modes:
   `--from-official windows-x64 1.4.0`: reads `official.json` (contract 15) from the downloads repo
   through the REST API, reads the release `windows-x64-v1.4.0`, refuses unless `immutable` is true and
   the asset `digest` equals the `official.json` hash, then writes that version entry with
   `delivery: "github"`, `url`, `tag`, `build: "ci"`, `signed`; `--lacks <json file>` sets the note;
   `--withdraw <platform> <version> --why <json file>`; `--deliver server|github <platform> <version>`
   (rollback, stage 6); `--check` validates every version (server ones: file present, size, SHA-256;
   github ones: the release by `tag` answers through the REST API with `immutable: true`, an asset of
   that exact name, its `digest` equal to the entry and the asset URL equal to `url`; this catches a
   wrong-but-valid tag before deploy (m7) and never touches the asset itself, so it adds nothing to
   `download_count`, M7). A local file path for a `github` version is refused: the hash comes from the
   official record, never from the laptop. The allowed downloads repo is
   `AndriiShramko/shramko-goggles-link-downloads`; the env override `GOGGLES_DOWNLOADS_REPO` exists only
   for the local trial (T12) and the production compose never sets it (a test reads the compose file).
   Ready: `tools/goggles/test_set_release.py` with a fake GitHub API (local HTTP server, fixtures):
   `immutable: false` -> exit 1, JSON unchanged; digest != official hash -> 1; good -> the entry equals
   the expected dict; `--withdraw` keeps the entry and sets the flag; the plain Windows call of today
   (path + version) still writes a `server` version.
3. **Link through the server, file from GitHub** (by spec). The lead form gains `version` (default the
   main one; m-b later adds `platform`). The answer `download` carries the main version and the list of
   previous non-withdrawn versions of that platform, each with version, date, bytes, sha256, `lacks` in
   the lead's language and its own signed link; one form submit opens every version of one platform
   (the form is still in front of all of them; another platform = another submit, m-b).
   The token binds the file: `lead.exp.sig` with the signature over `lead.exp.<file name>`, so a link
   for 1.3.0 never fetches 1.4.0. `/dl/<name>?t=` for a `github` version: valid token -> `record_download`
   (same cap, ranged continuations not counted, `delivery`, `version` and `test` = the lead is a test
   lead, logged) -> 302 to the exact
   `url` from the release file; HEAD answers the same 302 without counting. For `server` versions the
   route works as today. `/go/dl-goggles` keeps sending everyone to the form.
   Ready: `api/tests/gate.py` cases: token for 1.3.0 used on the 1.4.0 name -> form; github version ->
   302 with `Location` equal to the JSON `url` byte for byte and one line in `downloads.jsonl`; sixth
   start -> form `used`; withdrawn version with a valid token -> form; no file is opened for a github
   version (the test removes `FILES_DIR`); empty e-mail -> refused.
4. **Page** (think). `GogglesPage.astro`, `goggles.ts`, `i18n/{en,pl,ru,uk}.ts` goggles block:
   main button for the newest version (name, version, date, size, SHA-256, "verify" link to
   `docs/VERIFY.md` of the main repo); "Previous versions" block (collapsed): per version date, size,
   SHA-256, the `lacks` sentence, and its link only after the form; withdrawn versions with the reason,
   no link. Before the form the HTML contains no `/dl/` link and no `shramko-goggles-link-downloads`
   URL (less leakage past the form). SignPath terms (https://signpath.org/terms) want the policy and
   privacy text "on download pages"; our download page is this page, and the text sits on it BEFORE
   the form (a form-gated page would otherwise hide it): always the privacy sentence of ri-c stage 3
   ("This program will not transfer any information to other networked systems unless specifically
   requested by the user or the person installing or operating it") and a link to
   `docs/CODE_SIGNING.md` of the main repo; when the main version has `signed: true` also "Free code
   signing provided by SignPath.io, certificate by SignPath Foundation". When it is unsigned: one line
   that Windows SmartScreen may warn and how to check the hash instead (the M8 fallback).
   Ready: the site build passes; the page test checks four languages: the block lists every
   non-withdrawn version from the JSON with its hash and note, `required` on the e-mail input, no
   downloads-repo URL, no `github.com/.../releases` URL and no `/dl/` link in the static HTML, the
   privacy sentence and the policy link present always and outside the form, the SignPath line present
   only when signed, the SmartScreen line only when unsigned.
5. **Counts and leakage** (by spec). Admin view per platform and version: leads, started downloads
   (server 302s from `downloads.jsonl`), and the GitHub `download_count` of the asset (REST, no token,
   read by the server at most once an hour and cached; a failed read shows "unknown", never 0).
   Leakage estimate per version = GitHub count minus ALL server 302 starts (real and test leads:
   the watchdog and `verify-live` fetch a GitHub asset only by a full GET through a `/dl/` link, so each
   of their downloads has its own server start and cancels out, M7) minus tool downloads recorded in
   `data/tool-downloads.jsonl` (`set_release.py --deliver server` writes one line per asset fetch).
   Neither the watchdog nor `verify-live` sends HEAD or GET to an asset host directly (whether HEAD
   counts is trial check T12; until it is known, never). Shown with the period and the three inputs.
   CSV gains `version` (and later m-b's `platform`) at the end; old columns keep their order; test
   leads are not in the CSV.
   Test leads (header `X-Drony-Test`, about 96 a day from the watchdog) and their `downloads.jsonl`
   lines are purged after 7 days by the same daily job that keeps the counts: the count of test starts
   per version and day is kept as a number, the e-mails are not (m3).
   Ready: `gate.py` admin case with a fake GitHub count: the row shows GitHub count, real starts, test
   starts, tool downloads and the difference; a test start lowers the leakage by one; API failure ->
   "unknown"; a test lead older than 7 days is gone and its day count stays.
6. **Rollback to server delivery** (by spec). `set_release.py --deliver server windows-x64 <version>`
   downloads the asset from the immutable release, checks its SHA-256 against the entry, copies it to
   `installer/` and flips that version to `server`; `deploy.sh --sync-files` puts it on the hub. Layers
   1, 2, 4, 5 stay. Rule (lead decides, owner told in one line): flip when, over 28 days after the
   switch, the leakage of stage 5 (GitHub count minus all server starts minus tool downloads) is more
   than 50% of the real server starts and more than 100 downloads.
   What rollback does and does not do (said plainly, M6): it stops NEW versions from going to GitHub
   and sends the site's links of the flipped version to the server copy. Every version already
   published stays public in the downloads repo forever (immutable release, R39), so rollback cannot
   close the leak it measures; it caps it at the versions published so far. The rest of the bypass is
   accepted residual R1 in `00-common.md`.
   Ready: `test_set_release.py`: rollback with a fake asset whose hash differs -> exit 1, nothing
   flipped; good -> entry `server`, file in `installer/` with the hash.
7. **Server stops storing, migration, live check** (by spec). `deploy/README.md` "A new installer
   version" rewritten for `--from-official`; `deploy.sh --sync-files` keeps only files of `server`
   versions in `$BASE/files/` (copies of switched versions stay 30 days for a fast rollback, then go).
   Old links: signed links live 30 minutes, so nothing old survives the switch except `/go/dl-goggles`
   and `/dl/<name>` without a token, which keep landing on the form; letters link the page, not files.
   `verify-live.mjs` block 6: for every listed version the offer is present; HEAD on each `/dl/` link
   -> 302 with `Location` = the JSON `url` (HEAD on our server only, never followed to GitHub); the
   newest version fetched in full by GET through its `/dl/` link (so it has a server start, stage 5):
   bytes and SHA-256 equal the JSON; withdrawn versions have no link; the doors-closed checks stay; the
   page before the form has no downloads-repo URL.
   Deploy timing (m7): links issued in the 30 minutes before the ri-b deploy stop working (the token
   now binds the file name); the lead deploys at the night low, the form answers an old token with
   "link expired, submit again" (today's behaviour), and `set_release.py --check` (stage 2) runs
   before every deploy.
   Ready: `node web/scripts/verify-live.mjs --only=gate` green after the lead's deploy.

## Negative control

`python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/shramko-drony-bydgoszcz --ref <site main> --files api/server.py tools/goggles/set_release.py -- python -X utf8 api/tests/gate.py`
must print `NEG OK` (the old server serves the file itself and accepts a token for any file name).

## Live gate items for the lead

0. Before deploy: trial check T12 of `ri-d-trial-run.md` green.
1. After deploy: four languages show the main button and "Previous versions" with hashes and notes;
   form -> link -> browser lands on the GitHub asset; file SHA-256 = JSON = `official.json`.
2. A previous version downloads the same way; a withdrawn one has no link.
3. `$BASE/files/` holds only `server` versions (and switched copies younger than 30 days).

## Needs the owner or a contributor

Nothing. The rollback threshold is the lead's call.

## Status
- [ ] 1 schema 2 reader + github  - [ ] 2 set_release from official  - [ ] 3 link via server redirect  - [ ] 4 page with versions  - [ ] 5 counts  - [ ] 6 rollback  - [ ] 7 storage, migration, verify-live

## Cost notes
