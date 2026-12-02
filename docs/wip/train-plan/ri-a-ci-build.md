# RI-A release integrity: Windows installer built in GitHub Actions from a tag, published by hash

Line RI ("release integrity") protects the ready-made packages from being swapped. Decision of
2026-12-01 (vault note "Shramko Goggles Link — проект поездов (01.12)", sections "Защита готовых пакетов
от подмены" and "Готовые пакеты и поезд M"): seven layers; this lane owns layers 1 and 2 and the build
side of layer 5. Lanes: `ri-a-ci-build` (this file), `ri-b-site-link` (site), `ri-c-watch-sign`
(watchdog, SignPath, server audit, layer 7 handed to T3), `ri-d-trial-run` (full rehearsal of the
chain on throwaway repositories before the first real release). Read `00-common.md` first (contracts
15-18, "Owner's hands for RI", "Accepted residuals of RI").

Revised 2026-12-02 after the review `ri-review.md` (HOLD); the finding-by-finding answer is
`ri-review-response.md`. Since that revision: there is NO clickable route from the main repo (README,
`docs/VERIFY.md`) to the downloads repo or its Releases; verification is by hash and attestation
against the main repo only. Agents work with the machine user's token, never with an owner token
(stage 3).

Fixed, not reopened here: the e-mail form before download stays mandatory; no ready-made file ever in
the main repo's Releases; 1.3.0 ships by today's scheme (laptop build, file on the server behind a
signed link); RI starts right after 1.3.0 is merged into `main`.

Branch `ri-a-ci-build` from `main` after 1.3.0 is merged (worktree `C:/dev/ggl-wt/ri-a`). The
downloads repo `AndriiShramko/shramko-goggles-link-downloads` (new, public) gets its files from this
lane too (stage 5); the lead creates it (release order RI, step 1).

## What exists (origin/train-1, 2026-12-01)

| What | Where |
|---|---|
| Laptop build: PyInstaller onefile from `__version__`, prints bytes and SHA-256 | `scripts/build_onefile.ps1` (whole file, ~35 lines) |
| Spec: bundles ffmpeg (env `SHRAMKO_FFMPEG`), adb + 2 DLLs (env `SHRAMKO_ADB_DIR`, default `C:\dev\_tools\platform-tools`), `goggles-mods/dist`; `upx=False`, `strip=False` | `packaging/ShramkoGogglesLink-Setup.spec` (lines 10-20 env, 42-48 binaries/datas) |
| ffmpeg pin as text: gyan.dev 9.1 essentials, `ffmpeg.exe` SHA-256 `ed8f66cb...62bc07`, 110590976 bytes (taken from the 1.2.0 installer) | `packaging/licenses/ffmpeg-SOURCE.txt` |
| adb: platform-tools, licence text only, no version or hash pinned | `packaging/licenses/PLATFORM-TOOLS-NOTICE.txt` |
| libusb on Windows: NOT bundled; pyusb's libusb0 backend loads the DLL of the DJI driver on the user's PC (`libusb0_device.dll`, `libusb0_dji.dll`, `libusb0.dll`) | `orchestrator/goggles_usb.py` `libusb0_dlls` (84) |
| Receiver files and their hashes, both committed | `goggles-mods/dist/*`, `goggles-mods/dist/SHA256SUMS.txt`; built by `goggles-mods/build.sh` (NDK, not in CI) |
| CI today: gates only, `permissions: contents: read`, actions pinned by tag (`@v4`, `@v5`), not by SHA | `.github/workflows/ci.yml` |
| CODEOWNERS: one line `* @AndriiShramko` | `.github/CODEOWNERS` |
| Laptop build Python: Microsoft Store Python 3.11 with user-site PyInstaller 6.x (ENV.md cost note) | `C:/dev/ggl-wt/ENV.md` |
| Release chain by hand (lead): build on laptop -> `set_release.py` -> `deploy.sh --sync-files` | `~/.claude/skills/goggles/references/release.md` sections 2-4 |

## External facts this lane relies on (fetched 2026-12-01)

- Immutable releases: once published, the assets cannot be modified or deleted and the tag cannot be
  moved or deleted while the release exists; a deleted immutable release's tag name cannot be reused;
  publishing creates a release attestation (tag, commit, assets). Title, notes, pre-release and latest
  flags stay editable. Recommended: create a draft, attach all assets, then publish.
  https://docs.github.com/en/code-security/supply-chain-security/understanding-your-software-supply-chain/immutable-releases
- Enabled per repository in Settings > Releases "Enable release immutability"; applies only to future
  releases. https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/establish-provenance-and-integrity/prevent-release-changes
- `gh release verify <tag>` and `gh release verify-asset <tag> <file>` check a release and a local
  file against it. https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/secure-your-dependencies/verify-release-integrity
- Artifact attestations: job needs `id-token: write` and `attestations: write`; the current docs show
  `uses: actions/attest@v4` with `subject-path` (the older `actions/attest-build-provenance` repo still
  exists; whether it is now a wrapper of `actions/attest` is not confirmed: the lane pins whichever the
  docs name on the day, by commit SHA). Public repos sign through the Sigstore public-good instance;
  attestations alone give SLSA v1.0 Build Level 2.
  https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations ,
  https://docs.github.com/en/actions/concepts/security/artifact-attestations
- `gh attestation verify <file> -R owner/repo` with `--signer-workflow`, `--cert-identity`,
  `--source-ref`, `--deny-self-hosted-runners`. https://cli.github.com/manual/gh_attestation_verify
- Release objects have `immutable` (boolean); release assets have `download_count` and `digest`
  (string or null). https://docs.github.com/en/rest/releases/releases , https://docs.github.com/en/rest/releases/assets
  The exact `digest` format (expected `sha256:<hex>`) is not confirmed: the lane reads it from the first
  real release and pins it in a test.
- SignPath (OSS): the signing request must come from a GitHub workflow whose jobs all ran on
  GitHub-hosted runners; the unsigned file must first be uploaded as a workflow artifact
  (`actions/upload-artifact`, then `signpath/github-action-submit-signing-request` with
  `github-artifact-id`, `secrets.SIGNPATH_API_TOKEN`, `signing-policy-slug`, `wait-for-completion`).
  https://docs.signpath.io/trusted-build-systems/github . Every release needs manual approval for
  signing; upstream OSS binaries (ffmpeg, adb) may be inside a signed package but must not be signed
  with our certificate; SignPath Foundation is the publisher shown. https://signpath.org/terms
- Environments (https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments):
  a job that references an environment with required reviewers waits BEFORE it starts; deployment
  branch/tag rules match the run's `GITHUB_REF`; "Prevent self-review" stops the user who triggered
  the run from approving it; pending deployments can be approved through REST
  (`POST /repos/{o}/{r}/actions/runs/{id}/pending_deployments`) by any listed reviewer's token.
- A `workflow_dispatch` run uses the workflow file and code of the ref it is dispatched on
  (`gh workflow run <file> --ref <ref>`); dispatched on a tag, `GITHUB_REF` = `refs/tags/<tag>`.
- PyInstaller documents `SOURCE_DATE_EPOCH` (PE timestamp) and `PYTHONHASHSEED`
  (pyinstaller.org/en/stable/advanced-topics.html).
- Not confirmed (each is a check in the trial run, `ri-d-trial-run.md`): whether a workflow in one
  public repo can download another public repo's run artifacts with its own `GITHUB_TOKEN` (stage 5
  makes the read-only token the default path anyway); whether a job skipped by `if:` still asks the
  environment's reviewer; whether "require review from Code Owners" applies when the required approval
  count is 0; which repo-settings endpoints answer without admin rights; whether HEAD on an asset URL
  raises `download_count`; the asset `digest` format; whether PyInstaller 6.x builds are
  byte-reproducible with `SOURCE_DATE_EPOCH` (stage 6 assumes they are not).

## Stages

1. **Pinned inputs** (by spec). New `packaging/windows/deps.lock` (JSON): per input `url`, `sha256`
   of the download, and `files` with the SHA-256 of each extracted file used:
   - ffmpeg: the gyan.dev 9.1 essentials archive at a versioned URL (the lane finds it: the
     `GyanD/codexffmpeg` release of 9.1 or the gyan.dev versioned link), `ffmpeg.exe` SHA-256 must equal
     `ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07` (the file shipped in 1.2.0 and
     1.3.0). If no downloadable archive yields that exact file: stop and write it in Status; a different
     ffmpeg needs a new licence check (configure line without `--enable-nonfree`) and the lead's line.
   - platform-tools: the versioned Google zip `platform-tools_r<ver>-win.zip` (the version the laptop
     has: `adb version` in `C:/dev/_tools/platform-tools`), hashes of `adb.exe`, `AdbWinApi.dll`,
     `AdbWinUsbApi.dll`.
   - Python: exact version (`3.11.x` as on the laptop, or the newest 3.11/3.13 the 1.3.0 build passed
     G7 with) installed by `actions/setup-python` pinned by SHA; the job records `sys.version` and the
     SHA-256 of `python.exe` in the manifest (the interpreter comes from GitHub's tool cache: trusted,
     recorded, not pinned by hash; said in the threat model).
   - Python packages: new `packaging/windows/requirements-build.txt` with exact versions and
     `--hash=sha256:` for every wheel (PyInstaller, pyinstaller-hooks-contrib, altgraph, pefile,
     pywin32-ctypes, packaging, setuptools, pyusb, Pillow), installed with `pip install --require-hashes
     --no-deps --only-binary :all:`.
   - libusb: none in the package (the DJI driver's DLL on the user's PC). The test pins that.
   New `scripts/fetch_deps.py`: downloads each entry into `installer-out/deps/`, checks archive and file
   hashes, extracts only the listed files, and checks `goggles-mods/dist` against `SHA256SUMS.txt`
   (every listed file matches, no unlisted file in `dist/`). Exit 1 on any mismatch, nothing left half
   extracted. Prints the env lines for the spec (`SHRAMKO_FFMPEG`, `SHRAMKO_ADB_DIR`).
   Ready: `tests/test_deps_lock.py`: every hash in `deps.lock` and `requirements-build.txt` is 64-hex;
   `fetch_deps.py --offline <dir>` on a local fake archive with one flipped byte -> exit 1, `deps/` empty;
   `dist/` with a flipped byte or an extra file -> exit 1; the spec's `binaries` contain no `libusb*`.
2. **Build workflow** (think). New `.github/workflows/release-windows.yml` in the main repo.
   Triggers: `push: tags: ['v*.*.*']` and `workflow_dispatch` WITHOUT inputs. A rebuild of the same
   version (new candidate, new run number) is `gh workflow run release-windows.yml --ref v<version>`:
   dispatched on the tag, so the workflow file, the code and `GITHUB_REF` all come from the tag, never
   from `main` (a dispatch on a branch is refused by the first step). `actions/checkout` with
   `fetch-depth: 0` and `persist-credentials: false`. First step (`scripts/rc_guard.py`, tested)
   refuses unless `GITHUB_REF == refs/tags/v<__version__>` exactly AND the tag's commit is an ancestor
   of `origin/main`. `runs-on: windows-2022` (GitHub-hosted only: SignPath OSS requires it, and
   `gh attestation verify --deny-self-hosted-runners` checks it). Top-level `permissions: {}`; no
   `pull_request*` triggers; every `uses:` pinned to a 40-hex SHA; no `actions/cache`, no
   `cache:` input on `setup-python` (tag runs would read caches written by `main` runs). Env
   `SOURCE_DATE_EPOCH` = the tag commit's time and `PYTHONHASHSEED=0` on every run.
   Three jobs (the lead's decision of 01.12; reviewers in stage 3):
   - `build` (no environment, no secret, `contents: read` only): checkout tag -> setup-python ->
     `pip install --require-hashes` -> `fetch_deps.py` -> `build_onefile.ps1` -> on the built exe
     `--version` and `--selfcheck` (no USB on the runner: the USB-free path the integrator of train 1
     used) -> G1, G3, G4 from the source tree -> SHA-256 -> upload artifact `unsigned-<version>`
     (retention 1 day).
   - `sign` (environment `sign`, `needs: build`, `if: vars.SIGNING == 'on'`): stage 4. While signing
     is off the job is skipped and asks nobody (to be confirmed in the trial run, ri-d check T6).
   - `attest` (`needs: [build, sign]`, runs when `build` succeeded and `sign` succeeded or was
     skipped; `contents: read`, `id-token: write`, `attestations: write`, the only job with them):
     takes the signed exe when `sign` ran, else the unsigned one; attests that FINAL exe (the
     attestation must name the published bytes); uploads artifact `rc-windows-<version>-<run_number>`
     with the exe and `rc-manifest.json` (contract 17), retention 7 days (the candidate is visible to
     any signed-in GitHub user while it exists: accepted residual R2 in `00-common.md`; `rc_fetch.py
     --cleanup` deletes it after publication). The job summary prints file, bytes, SHA-256, signed
     yes/no, attestation URL.
   No release, no upload anywhere else, no secret except `SIGNPATH_API_TOKEN` in `sign`.
   `build_onefile.ps1` gains `-DepsDir` (defaults to today's env behaviour, so the laptop build is
   unchanged).
   Ready: `tests/test_workflow_rules.py` (m-a's test if merged, else created here and m-a extends it):
   for `release-windows.yml` all of: pinned SHAs, top-level `permissions: {}`, no `pull_request*`,
   `workflow_dispatch` has no `inputs`, `fetch-depth: 0`, no `actions/cache` and no `cache:` key, no
   `secrets.` other than `SIGNPATH_API_TOKEN` and that one only in `sign`, `id-token: write` only in
   `attest`, `attest` needs `sign`, `sign` has `environment: sign`, `build` has no environment,
   `runs-on` never `self-hosted`, `SOURCE_DATE_EPOCH` and `PYTHONHASHSEED` set.
   `tests/test_rc_guard.py`: `refs/heads/main` -> 1; `refs/tags/v1.4.0` with `__version__` 1.4.1 ->
   1; a tag on a commit not in `main` -> 1; good -> 0. The live dry run is the trial run
   (`ri-d-trial-run.md`), not a tag in the real repo.
3. **Who may change, approve and publish the build** (by spec, settings are a lead checklist, files
   are the lane's).
   Accounts (answers M3 and M4 of the review). GitHub does not let an author approve his own PR, so
   code-owner review cannot work while agents open PRs as `AndriiShramko`. Decision: a machine user
   `shramko-ggl-bot` (one free machine account per person is allowed by GitHub's terms) is the only
   account agents use for GitHub. It is a collaborator (write) on the main repo and the downloads repo;
   on a personal-account repo a collaborator has no admin rights: it cannot change settings, rulesets
   or environments, cannot bypass rulesets and is not a reviewer of any environment. Its token (classic
   PAT `repo` + `workflow`, the only kind that reaches another user's repos; stored in the vault's
   sensitive-data note) is what `gh` uses on the agents' machine; the owner's own `gh` token is removed
   from that machine after the one-time setup (00-common release order step 2). The bot opens PRs,
   merges them, pushes `v*` tags, dispatches `publish.yml`. The owner approves in his own browser only;
   agents never click an approval, even where they could reach his session.
   Default if the bot account is not created: rulesets without any approval count (PR required, no
   force push, no deletion), G6 hard notice + the lead's sign-off line are the control on build paths,
   environment approvals stay with the owner; layer 1 is then not owner-enforced and `SETTINGS.md`
   says so (accepted residual R3).
   CODEOWNERS (lead pre-commit, see 00-common): `@AndriiShramko` on `.github/**`, `packaging/**`,
   `scripts/build_onefile.ps1`, `scripts/fetch_deps.py`, `scripts/rc_guard.py`, `goggles-mods/dist/**`.
   G6 (`scan_injection.py`) reports any diff touching those paths as a hard notice needing the lead's
   sign-off line (the m-a rule, extended by these paths; whoever lands first writes it, the other adds
   paths). Settings, written as `docs/release/SETTINGS.md` (new) with the reason per line:
   - main repo: ruleset on `main`: PR required, required approvals 0, "require review from Code
     Owners" on (so only PRs touching the build paths above wait for the owner's approval; other PRs
     merge on the lead's sign-off; whether code-owner review applies with 0 approvals is trial check
     T7, fallback: approvals 1 and the owner approves every PR, counted in "Owner's hands"), no force
     push, no deletion, bypass list empty; tag ruleset on `v*`: no update, no deletion, creation
     allowed to writers (a tag alone publishes nothing: `rc_guard.py` demands a commit in `main`, and
     `main` changes only through the ruleset above); "require approval for fork PR workflows (all
     outside contributors)"; Actions "allow GitHub Actions to create and approve pull requests" off;
     environment `sign`: holds `SIGNPATH_API_TOKEN`, required reviewer `AndriiShramko`, "Prevent
     self-review" ON (runs are triggered by the bot, so the owner may approve; a run triggered with the
     owner's own token can never be approved, which is the point: one stolen owner token cannot both
     start and approve), deployment limited to tags `v*`.
   - downloads repo: release immutability on; ruleset on `main`: no force push, no deletion (no PR
     requirement: `publish.yml` commits `official.json` with `GITHUB_TOKEN`); tag ruleset `*-v*`: no
     update, no deletion; environment `publish`: required reviewer `AndriiShramko`, "Prevent
     self-review" ON, deployment limited to branch `main`, holds `MAIN_ACTIONS_READ`; collaborators:
     only the bot; Actions secrets `WATCH_TG_TOKEN`, `WATCH_TG_CHAT` present (names only).
   Ready: `scripts/check_repo_settings.py --repo <owner/name> --profile main|downloads` (read-only REST
   calls with `GH_TOKEN`) prints one line per setting: `ok`, `MISSING`, or `unreadable` (the endpoint
   needs admin rights; trial check T8 lists which). Exit 1 on any `MISSING`; `unreadable` is exit 0
   only for settings that have a behavioural proof named in the line (immutability: every release
   reads `immutable: true`, checked by `publish.yml` and every watcher run; fork-PR approval: covered
   by "no `pull_request*` trigger" in the workflow test). It runs on BOTH repos: by the lead before
   each release, and daily inside the watchdog (ri-c stage 1f) with the downloads repo's
   `GITHUB_TOKEN` (readable settings only), so a changed setting alerts instead of being assumed.
   `tests/test_repo_settings.py` runs it on committed JSON fixtures (one good per profile, one per
   missing setting -> 1, one `unreadable` without a behavioural proof -> 1).
4. **Signing in the workflow** (think, waits for the SignPath approval; ri-c stage 3 applies). After
   the unsigned exe is uploaded as an artifact: `signpath/github-action-submit-signing-request` (pinned
   SHA) with `github-artifact-id`, `wait-for-completion: true`, output to `signed/`. Then on the signed
   exe: `Get-AuthenticodeSignature` status `Valid`, signer subject contains `SignPath Foundation`,
   `--version` again, `--selfcheck` again. `packaging/version_info.txt`: product name `Shramko Goggles
   Link` and product version = `__version__` (SignPath metadata restriction; check it already holds).
   ffmpeg.exe and adb.exe are not signed by us (SignPath rule) and stay byte-identical to the pins.
   The job runs in environment `sign`. While `SIGNING` is off the manifest says `signed: false` and the
   site shows no signing text.
   Nothing in RI depends on SignPath granting the project (its terms ask for "a certain verifiable
   reputation" for executables, ri-c stage 3): the whole chain, the trial run and every release work
   with `SIGNING` off. Fallback, said in ri-c stage 3: unsigned + attestation + layer 7 + the
   SmartScreen note on the page; a paid certificate only by the owner's money decision.
   Ready: `test_workflow_rules.py`: sign step in environment `sign`, `wait-for-completion: true`,
   attest step after it; `tests/test_manifest.py`: a manifest with `signed: true` and no `signer` field
   is refused by `scripts/rc_manifest.py --check`.
5. **G8 on the candidate, then publication of that hash** (think). The live gate runs on the very bytes
   that get published, same rule as m-c for Mac:
   1. `scripts/rc_fetch.py --run <id>` (lead's laptop; `gh run download`): downloads the artifact,
      checks the manifest hash, runs `gh attestation verify ... --signer-workflow ... --source-ref
      refs/tags/v<version> --deny-self-hosted-runners`, prints `CANDIDATE OK sha256=<hex>`.
   2. G8 on that exe (lead, `C:/dev/.goggles-lock`, device-safety rules). The report
      `docs/wip/g8/<version>.md` ends with the line `G8 PASS sha256=<hex> run=<id>`.
   3. Publication in the downloads repo: new `publish.yml` there (this lane writes it; the downloads
      repo has no collaborator except the bot and no `pull_request*` triggers). The bot dispatches it;
      the publish job runs in environment `publish` (required reviewer `AndriiShramko`, prevent
      self-review on, stage 3), so it waits for the owner's click before it starts.
      The source repo and the target are not hard-coded: target = `github.repository`, source = repo
      variable `MAIN_REPO` (default `AndriiShramko/shramko-goggles-link`), signer workflow =
      `<MAIN_REPO>/.github/workflows/release-windows.yml`; so the same file runs unchanged in the trial
      repos (`ri-d-trial-run.md`). `workflow_dispatch` inputs:
      `platform`, `version`, `source_run_id`, `sha256`, `g8_report` (URL of the committed report).
      Pull model, no write token into another repo: the job downloads the artifact from the main repo's
      run, refuses unless the file's SHA-256 equals the input AND the G8 report at that URL carries the
      `G8 PASS sha256=<same>` line AND `gh attestation verify` passes with the main repo's
      signer workflow and tag (and, when signed, `Get-AuthenticodeSignature` is `Valid`). Then: draft
      release with tag `<platform>-v<version>` (contract 18) on the downloads repo's `main`, assets = the
      exe, `SHA256SUMS`, `rc-manifest.json`, the attestation bundle (`gh attestation download`); notes
      with the hash and the verify commands; publish; read the release back: `immutable: true`, asset
      `digest` equals the hash, else fail loudly. Last step: append the entry to `official.json`
      (contract 15) and commit it with `GITHUB_TOKEN` (`contents: write`, only this job).
      Every published release stays forever (R39: previous versions stay downloadable): no workflow
      or person deletes a release in the downloads repo; a pulled version is marked in its release
      notes ("Withdrawn: <why>", notes stay editable on an immutable release) and with `withdrawn:
      true` in `official.json` (lead commit), its asset stays for verification.
      Transport, default path: a read-only fine-grained token of the bot (public repositories,
      read-only; it can read any public repo's artifacts and write nothing), secret
      `MAIN_ACTIONS_READ` in the downloads repo's environment `publish`; leaking it swaps nothing. The
      trial run (check T5) also tries the job's own `GITHUB_TOKEN`; only if that works is the secret
      dropped. Second fallback: the lead uploads the candidate to the draft from the laptop and the
      same job verifies the draft's asset before publishing. In every path the attestation check, not
      the transport, is the guard.
      After the release reads back immutable, the lead runs `rc_fetch.py --cleanup --run <id>`
      (deletes the candidate artifact in the main repo with the bot token, `actions: write` is part of
      write access), so the candidate is not left as a second public copy.
   Ready: `tests/test_publish_rules.py` (in the downloads repo, plain asserts) on `publish.yml`:
   pinned SHAs, `contents: write` only in the publish job, the publish job has `environment: publish`,
   no repo name hard-coded (target `github.repository`, source `vars.MAIN_REPO`), the verify step
   before the release step, no `pull_request*`, no `actions/cache`; `scripts/publish_check.py` (the job's refusals, unit-tested on fixtures): hash
   != input -> 1; report without the PASS line for this hash -> 1; attestation from another workflow or
   ref -> 1 (fixture JSON of `gh attestation verify --format json`); all good -> 0. Live: the first
   real publication reads back `immutable: true`.
6. **Laptop vs CI build** (think, a record, not a publication gate). `scripts/compare_builds.py a.exe
   b.exe` unpacks both with PyInstaller's archive reader and prints per entry: identical / differs /
   only in one. Expected and said plainly: the two exe hashes WILL differ (PE timestamp, the CArchive
   and PYZ compression of pyc files with build-time data, the bootloader from the PyInstaller wheel vs the
   laptop's, Store Python 3.11 on the laptop vs the setup-python build). What must be identical: ffmpeg,
   adb and its DLLs, every `goggles-mods/dist` file, the list of bundled modules. The lane tries
   two CI runs of the same tag (both always set `SOURCE_DATE_EPOCH` and `PYTHONHASHSEED=0`, stage 2)
   and records whether the exe hashes match (not confirmed beforehand; no claim of reproducibility on
   the site unless they do).
   Ready: the report for the first CI tag vs the laptop build of the same tag is committed in
   `docs/release/compare-<version>.md`; `tests/test_compare_builds.py` on two tiny fake archives.
7. **How to verify, for users and for the lead** (by spec). Rule of the lead (02.12): verification is
   by hash and attestation, with no clickable route to the files. `docs/VERIFY.md` (new) for a file the
   user already has: `certutil -hashfile <exe> SHA256` compared with the hash shown on the site page
   (the page lists every version's hash before the form); `gh attestation verify <exe> -R
   AndriiShramko/shramko-goggles-link --signer-workflow
   AndriiShramko/shramko-goggles-link/.github/workflows/release-windows.yml --deny-self-hosted-runners`
   (attestations live in the main repo, so no other repo is named); the signature (Properties > Digital
   Signatures, signer SignPath Foundation, once signing is on); what a mismatch means and where to
   report it (SECURITY.md). It does NOT name or link the downloads repo, its Releases or any asset URL,
   and gives no `gh release` command. `gh release verify-asset` is documented only in the downloads
   repo's own README (for people already there).
   README "Download" (lead edit; README is not in this lane) links only the site page, and the line
   "how to verify a file you downloaded" links `docs/VERIFY.md`.
   Ready: `tests/test_verify_doc.py`: `VERIFY.md` contains `certutil -hashfile`, `gh attestation
   verify` with `-R AndriiShramko/shramko-goggles-link` and `--signer-workflow` with the workflow path,
   no `curl | sh`, and no occurrence of `shramko-goggles-link-downloads`, `/releases` or `gh release`;
   `README.md` contains no `shramko-goggles-link-downloads` and no `/releases/download/` (the test fails
   if a later README edit adds a route).

## Threat model after RI (short)

| Step | Who could swap what | After RI |
|---|---|---|
| Source | anyone with push to `main` or a merged malicious PR | code-owner review on `main`, G6 hard notices on build paths, fork workflows need approval. Not covered: a malicious change the owner approves. |
| Build inputs | compromised download of ffmpeg/adb/wheels | SHA-256 pins, `--require-hashes`. Not covered: the pinned ffmpeg/adb binaries themselves (we trust gyan.dev and Google as of the pin); Python from GitHub's tool cache (recorded, not pinned); `goggles-mods/dist` is committed binary, its SHA256SUMS sits in the same repo, so it only detects corruption, not a malicious commit (rebuild of dist in CI: later, needs the NDK). |
| Build | the laptop (malware, wrong tree) | build moves to GitHub-hosted runners; attestation names repo, workflow, tag, commit. Not covered: GitHub itself. |
| Workflow file | anyone editing `release-windows.yml` | CODEOWNERS (owner approval on build paths, PRs come from the bot) + rulesets + tag ruleset + G6; a rebuild runs the workflow file of the tag, not of `main`; attestation pins the signer workflow path; the watchdog alerts on every new `v*` tag and every run of `release-windows.yml` (ri-c 1f). |
| Stolen token | the agents' token (bot) | write only: can open/merge non-build PRs and push tags, cannot approve an environment, change settings or bypass rulesets; publication still needs the owner's click. |
| Stolen token | an owner token | can change settings and approve, but cannot approve a run it started itself (prevent self-review); every new release, every commit to `official.json`, `watch/**` or `.github/**` of the downloads repo and every readable settings change alerts (ri-c 1f); the Monday alive message lists the official hashes and the watcher's own code hash, and a second watcher runs from a pinned copy outside GitHub (ri-c 2). Not covered silently: nothing; not covered at all: a thief holding the owner's logged-in browser session for long enough (residual R4 in 00-common). |
| Candidate -> publication | swap between G8 and publish | publish checks hash = G8 hash = attested hash; the owner's click on env `publish` starts the job. |
| Published file | swap on the downloads repo | immutable release: assets and tag locked; release attestation. A NEW release with a new tag is possible only through `publish.yml` with the owner's click, or with an owner token; either way the watchdog alerts on every new release, and the site and `official.json` are cross-checked against immutable digests. |
| Site and server | swap the file, the hash on the page, or the link | server no longer has the file (ri-b); link must be the official GitHub URL; watchdog every 15 min compares pages and form answer (ri-c). Not covered: a server attacker who cloaks (honest answers to GitHub runner IPs or the test header, a fake link to real users); a user who does not check the signature or the hash. SignPath signature (users see the publisher) and layer 7 narrow this. |
| User's copy | a repackaged exe from a third-party site | signature missing or other publisher; layer 7 "Verify this copy" (T3). |

## Negative control

`python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/shramko-goggles-link --ref <RI base> --files scripts/fetch_deps.py packaging/ShramkoGogglesLink-Setup.spec -- python -X utf8 -m pytest -q tests/test_deps_lock.py`
must print `NEG OK` (no `fetch_deps.py` on the base; each test also asserts the refusal, so a stub
that always exits 0 fails). Same for `scripts/publish_check.py` with `tests/test_publish_rules.py` in
the downloads repo (`--repo` = its clone, `--ref` = its first commit).

## Live gate items (lead)

0. The trial run `ri-d-trial-run.md` is green on the merged RI code (every check T1-T12 has a line in
   its report). No real `v*` tag is pushed for a CI release before that.
1. First CI candidate (next Windows version after 1.3.0): `rc_fetch.py` -> `CANDIDATE OK`; G8 on that
   exe with the PASS line; `publish.yml` -> release `windows-x64-v<version>` shows "Immutable";
   `gh release verify-asset` passes on the laptop; an attempt to delete the asset through the API is
   refused (read the error, do not retry).
2. A one-byte-changed copy fails `gh attestation verify` and `gh release verify-asset`.

## Needs the owner or a contributor

Only what `00-common.md` "Owner's hands for RI" lists (the single list; nothing is asked from this
file directly): the bot account, approvals of env `publish` (and `sign` once signing is on),
code-owner approvals of build-path PRs.

## Accepted residuals

See `00-common.md` "Accepted residuals of RI" (R1 form bypass and the rollback threshold, R2 the
candidate artifact, R3 no bot account, R4 owner browser session).

## Status
- [ ] 1 pinned inputs  - [ ] 2 build workflow  - [ ] 3 who may change it  - [ ] 4 signing step  - [ ] 5 G8 on candidate + publish by hash  - [ ] 6 laptop vs CI compare  - [ ] 7 VERIFY.md

## Cost notes
