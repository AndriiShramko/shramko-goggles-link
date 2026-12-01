# RI-A release integrity: Windows installer built in GitHub Actions from a tag, published by hash

Line RI ("release integrity") protects the ready-made packages from being swapped. Decision of
2026-12-01 (vault note "Shramko Goggles Link — проект поездов (01.12)", sections "Защита готовых пакетов
от подмены" and "Готовые пакеты и поезд M"): seven layers; this lane owns layers 1 and 2 and the build
side of layer 5. Lanes: `ri-a-ci-build` (this file), `ri-b-site-link` (site), `ri-c-watch-sign`
(watchdog, SignPath, server audit, layer 7 handed to T3). Read `00-common.md` first (contracts 15-18).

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
- Not confirmed: whether a workflow in one public repo can download another public repo's run
  artifacts with its own `GITHUB_TOKEN` (stage 5 has a fallback); whether PyInstaller 6.x builds are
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
   Triggers: `push: tags: ['v*.*.*']` and `workflow_dispatch` with input `tag` (rebuild = new
   candidate). First step refuses unless the tag's commit is an ancestor of `origin/main` and
   `__version__` equals the tag. `runs-on: windows-2022` (GitHub-hosted only: SignPath OSS requires it,
   and `gh attestation verify --deny-self-hosted-runners` checks it). Top-level `permissions: {}`; the
   build job gets `contents: read`, `id-token: write`, `attestations: write`; no `pull_request*`
   triggers; every `uses:` pinned to a 40-hex SHA; `actions/checkout` with `persist-credentials: false`.
   Steps: checkout tag -> setup-python -> `pip install --require-hashes` -> `fetch_deps.py` ->
   `build_onefile.ps1` -> on the built exe `--version` and `--selfcheck` (no USB on the runner: the
   USB-free path the integrator of train 1 used) -> G1, G3, G4 from the source tree -> SHA-256 ->
   sign (stage 4, skipped while the repo variable `SIGNING` is not `on`) -> attest the FINAL exe
   (after signing: the attestation must name the published bytes) -> upload artifact
   `rc-windows-<version>-<run_number>` with the exe and `rc-manifest.json` (contract 17), retention 30
   days. The job summary prints file, bytes, SHA-256, signed yes/no, attestation URL. No release, no
   upload anywhere else, no secret except `SIGNPATH_API_TOKEN` in stage 4.
   `build_onefile.ps1` gains `-DepsDir` (defaults to today's env behaviour, so the laptop build is
   unchanged).
   Ready: `tests/test_workflow_rules.py` (m-a's test if merged, else created here and m-a extends it):
   for `release-windows.yml` all of: pinned SHAs, top-level `permissions: {}`, no `pull_request*`, no
   `secrets.` other than `SIGNPATH_API_TOKEN`, `id-token: write` only in the build job, the attest step
   after the sign step, `runs-on` never `self-hosted`. A dry run on a test tag in a fork or a throwaway
   tag `v0.0.0-ri` (lead pushes) produces the artifact; the summary SHA-256 equals `certutil -hashfile`
   of the downloaded exe; `gh attestation verify <exe> -R AndriiShramko/shramko-goggles-link
   --signer-workflow AndriiShramko/shramko-goggles-link/.github/workflows/release-windows.yml
   --deny-self-hosted-runners` passes, and fails on a copy with one byte changed.
3. **Who may change the build** (by spec, settings are a lead checklist, files are the lane's).
   CODEOWNERS (lead pre-commit, see 00-common): `@AndriiShramko` on `.github/**`, `packaging/**`,
   `scripts/build_onefile.ps1`, `scripts/fetch_deps.py`, `goggles-mods/dist/**`. G6 (`scan_injection.py`)
   reports any diff touching those paths as a hard notice needing the lead's sign-off line (the m-a rule,
   extended by these paths; whoever lands first writes it, the other adds paths). Repo settings, written
   as `docs/release/SETTINGS.md` (new) with the reason per line, checked by the lead before each release:
   ruleset on `main` (PR required, code-owner review, no force push, no deletion); tag ruleset on `v*`
   (creation, update, deletion restricted, bypass only the repo admin); "require approval for fork PR
   workflows (all outside contributors)"; Actions "allow GitHub Actions to create and approve pull
   requests" off; environment `sign` holding `SIGNPATH_API_TOKEN`, deployment limited to tags `v*`.
   Ready: `scripts/check_repo_settings.py --repo <owner/name>` (read-only REST calls with `GH_TOKEN`)
   prints one line per setting and exits 1 when one is missing; `tests/test_repo_settings.py` runs it on
   committed JSON fixtures (one good, one per missing setting -> 1).
4. **Signing in the workflow** (think, waits for the SignPath approval; ri-c stage 3 applies). After
   the unsigned exe is uploaded as an artifact: `signpath/github-action-submit-signing-request` (pinned
   SHA) with `github-artifact-id`, `wait-for-completion: true`, output to `signed/`. Then on the signed
   exe: `Get-AuthenticodeSignature` status `Valid`, signer subject contains `SignPath Foundation`,
   `--version` again, `--selfcheck` again. `packaging/version_info.txt`: product name `Shramko Goggles
   Link` and product version = `__version__` (SignPath metadata restriction; check it already holds).
   ffmpeg.exe and adb.exe are not signed by us (SignPath rule) and stay byte-identical to the pins.
   The job runs in environment `sign`. While `SIGNING` is off the manifest says `signed: false` and the
   site shows no signing text.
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
      repo has no outside collaborators and no `pull_request*` triggers). `workflow_dispatch` inputs:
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
      Transport if cross-repo artifact download with `GITHUB_TOKEN` is refused (not confirmed): a
      fine-grained token with only `actions: read` on the main repo, secret `MAIN_ACTIONS_READ` in the
      downloads repo's environment `publish` (read-only, so leaking it swaps nothing); second fallback:
      the lead uploads the candidate to the draft from the laptop and the same job verifies the draft's
      asset before publishing. In every path the attestation check, not the transport, is the guard.
   Ready: `tests/test_publish_rules.py` (in the downloads repo, plain asserts) on `publish.yml`:
   pinned SHAs, `contents: write` only in the publish job, the verify step before the release step,
   no `pull_request*`; `scripts/publish_check.py` (the job's refusals, unit-tested on fixtures): hash
   != input -> 1; report without the PASS line for this hash -> 1; attestation from another workflow or
   ref -> 1 (fixture JSON of `gh attestation verify --format json`); all good -> 0. Live: the first
   real publication reads back `immutable: true`.
6. **Laptop vs CI build** (think, a record, not a publication gate). `scripts/compare_builds.py a.exe
   b.exe` unpacks both with PyInstaller's archive reader and prints per entry: identical / differs /
   only in one. Expected and said plainly: the two exe hashes WILL differ (PE timestamp, the CArchive
   and PYZ compression of pyc files with build-time data, the bootloader from the PyInstaller wheel vs the
   laptop's, Store Python 3.11 on the laptop vs the setup-python build). What must be identical: ffmpeg,
   adb and its DLLs, every `goggles-mods/dist` file, the list of bundled modules. The lane tries
   `SOURCE_DATE_EPOCH` and `PYTHONHASHSEED=0` on two CI runs of the same tag and records whether the exe
   hashes match (not confirmed beforehand; no claim of reproducibility on the site unless they do).
   Ready: the report for the first CI tag vs the laptop build of the same tag is committed in
   `docs/release/compare-<version>.md`; `tests/test_compare_builds.py` on two tiny fake archives.
7. **How to verify, for users and for the lead** (by spec). `docs/VERIFY.md` (new): `certutil -hashfile
   <exe> SHA256`; `gh release verify-asset <tag> <exe> -R AndriiShramko/shramko-goggles-link-downloads`;
   `gh attestation verify` with the exact flags; the signature (Properties > Digital Signatures, signer
   SignPath Foundation, once signing is on); what a mismatch means and where to report it (SECURITY.md).
   The README section "Download" links it (lead edit; README is not in this lane).
   Ready: `tests/test_verify_doc.py`: the doc names the downloads repo, `--signer-workflow` with the
   workflow path, and contains no `curl | sh`.

## Threat model after RI (short)

| Step | Who could swap what | After RI |
|---|---|---|
| Source | anyone with push to `main` or a merged malicious PR | code-owner review on `main`, G6 hard notices on build paths, fork workflows need approval. Not covered: a malicious change the owner approves. |
| Build inputs | compromised download of ffmpeg/adb/wheels | SHA-256 pins, `--require-hashes`. Not covered: the pinned ffmpeg/adb binaries themselves (we trust gyan.dev and Google as of the pin); Python from GitHub's tool cache (recorded, not pinned); `goggles-mods/dist` is committed binary, its SHA256SUMS sits in the same repo, so it only detects corruption, not a malicious commit (rebuild of dist in CI: later, needs the NDK). |
| Build | the laptop (malware, wrong tree) | build moves to GitHub-hosted runners; attestation names repo, workflow, tag, commit. Not covered: GitHub itself. |
| Workflow file | anyone editing `release-windows.yml` | CODEOWNERS + rulesets + tag ruleset + G6; attestation pins the signer workflow path. Not covered: the owner account itself (session or token theft on the laptop defeats layers 1-2; MFA required, also a SignPath condition). |
| Candidate -> publication | swap between G8 and publish | publish checks hash = G8 hash = attested hash. |
| Published file | swap on the downloads repo | immutable release: assets and tag locked; release attestation. Not covered: a NEW release with a new tag made with the owner's account; the watchdog (ri-c) reports any site entry not in `official.json`, and `official.json` entries are cross-checked against immutable digests. |
| Site and server | swap the file, the hash on the page, or the link | server no longer has the file (ri-b); link must be the official GitHub URL; watchdog every 15 min compares pages and form answer (ri-c). Not covered: a server attacker who cloaks (honest answers to GitHub runner IPs or the test header, a fake link to real users); a user who does not check the signature or the hash. SignPath signature (users see the publisher) and layer 7 narrow this. |
| User's copy | a repackaged exe from a third-party site | signature missing or other publisher; layer 7 "Verify this copy" (T3). |

## Negative control

`python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/shramko-goggles-link --ref <RI base> --files scripts/fetch_deps.py packaging/ShramkoGogglesLink-Setup.spec -- python -X utf8 -m pytest -q tests/test_deps_lock.py`
must print `NEG OK` (no `fetch_deps.py` on the base; each test also asserts the refusal, so a stub
that always exits 0 fails). Same for `scripts/publish_check.py` with `tests/test_publish_rules.py` in
the downloads repo (`--repo` = its clone, `--ref` = its first commit).

## Live gate items (lead)

1. First CI candidate (next Windows version after 1.3.0): `rc_fetch.py` -> `CANDIDATE OK`; G8 on that
   exe with the PASS line; `publish.yml` -> release `windows-x64-v<version>` shows "Immutable";
   `gh release verify-asset` passes on the laptop; an attempt to delete the asset through the API is
   refused (read the error, do not retry).
2. A one-byte-changed copy fails `gh attestation verify` and `gh release verify-asset`.

## Needs the owner or a contributor

Nothing in this lane except what ri-c lists (SignPath approval per release once signing is on).

## Status
- [ ] 1 pinned inputs  - [ ] 2 build workflow  - [ ] 3 who may change it  - [ ] 4 signing step  - [ ] 5 G8 on candidate + publish by hash  - [ ] 6 laptop vs CI compare  - [ ] 7 VERIFY.md

## Cost notes
