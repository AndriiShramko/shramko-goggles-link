# lane/181-recv — Mac transport (RNDIS over libusb)

Worker: Mac transport. Files owned: `gui/recv/usbnet.py`, `tests/test_recv_usbnet.py`, this file.

## Status

- [x] `gui/recv/usbnet.py`: `UsbRndisLink` (pyusb, VID 2CA3 PID 0020, claims RNDIS comm + data interfaces only,
      INITIALIZE / QUERY OID_802_3_PERMANENT_ADDRESS / SET packet filter through `rndis_session.RndisSession`,
      SEND_ENCAPSULATED_COMMAND / GET_ENCAPSULATED_RESPONSE + RESPONSE_AVAILABLE on the interrupt endpoint,
      bulk reader thread that queues each transfer before it is handled, status thread answering device KEEPALIVE,
      HALT + release on close), `Ipv4Host` (random locally administered MAC, 192.168.60.1, ARP reply and resolve
      with retry/timeout, UDP send with checksum, IPv4 header checksum verified, fragments dropped and counted,
      everything else ignored and counted), `UsbUdpSocket` (sendto/recvfrom/settimeout/close/getsockname plus
      connect/send/recv, which recv.py's loop actually calls), `open_usb_udp_socket(local_port)`.
- [x] `tests/test_recv_usbnet.py`: 14 tests with a fake pyusb device (control answered by rndis.py codecs, endpoints
      as queues, pretend goggles ARP/UDP stack, real LiveProtocol handshake).
- [x] Run: `pytest tests/test_recv_usbnet.py tests/test_goggles_recv*.py tests/test_rndis*.py -q` -> 436 passed,
      1 skipped. `ruff check gui/recv/usbnet.py tests/test_recv_usbnet.py` -> All checks passed.
- [x] Negative controls (scratchpad script mutates one piece of usbnet.py, runs that group, restores; plus
      neg_control.py with usbnet.py absent at HEAD -> collection error, NEG OK):
  - NEG OK control (no packet-filter SET; no QUERY)
  - NEG OK never claims non-RNDIS interfaces (claim every interface)
  - NEG OK close (no release; no HALT)
  - NEG OK device keepalive (not answered)
  - NEG OK ARP reply (no reply) / ARP resolve (no retry)
  - NEG OK safety: only the goggles as peer (any peer allowed)
  - NEG OK UDP round trip (bad UDP checksum on send; datagram dropped while ARP resolves)
  - NEG OK IDR burst of 45 (no reader thread; rx queue of 8; short-packet pad not recognised)
  - NEG OK malformed counted (FramingError raised; IPv4 header checksum not verified)
  - NEG OK fragments (delivered instead of dropped)
  - NEG OK link end (USB read error not reported -> socket.timeout instead of OSError)
- NOT VERIFIED: not run on a Mac with real goggles (no Mac, no goggles allowed in this lane). Real descriptors are
  from #263 (interfaces 0 E0/01/03, 1 0A/00/00); endpoint addresses, whether the goggles send RESPONSE_AVAILABLE,
  their MaxTransferSize and packing of several PACKET messages per transfer are unknown.
- [x] Mac relay in CI (lane/181-recv-macndk): macos.yml relay step prints the runner's NDKs and installs exactly
      `ndk;26.3.11579264` with `$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager` (`yes |` licenses, set +e, judged by
      the NDK folder, continue-on-error, timeout 20 min, only exit 0); build.sh hashes with sha256sum or
      `shasum -a 256`. New `tests/test_mac_relay_ndk.py` 4 passed; `-k "mac or relay or recv"` 605 passed, 14 skipped;
      NEG OK (sdkmanager --install line removed: 1 failed; neg_control vs 1248e2c1: 3 failed); step body under
      `bash -eo pipefail` with fake SDKs (no sdkmanager / install fails / build fails) exits 0; build.sh on Windows
      -> f1024aa0..., "matches RELAY_SHA256". Not verified on the runner yet (download, darwin clang byte-identity).
- [x] Relay pin for Windows and Mac (18.12): CI run 50328072604 built 2a3f7c1b... on macos-15 arm64 and Intel, Windows
      gave f1024aa0... only because its clang adds its own ident to .comment (code identical). build.sh now passes
      `-fno-ident`, RELAY_SHA256 = 2a3f7c1b...; build.sh on Windows -> 2a3f7c1b..., "matches RELAY_SHA256".
      tests/test_mac_relay_ndk.py +2 (flags, pin read the same by build.sh/build_app.sh/spec), NEG OK x2.
      `-k "mac or relay or recv or spec or bundle"`: 683 passed, 2 skipped, 1 failed — test_bridge_bundle
      ::test_spec_bundles_only_the_manifest_files_under_goggles_bridge, NameError `re` in the exec'd spec at
      line 25 (ffmpeg_pin); fails the same on 69a0e1bc, packaging/ untouched here: not this change.

Open for others:
- Wiring (session worker): on `sys.platform == 'darwin'` and `recv._link_address(...) is None`, use
  `open_usb_udp_socket(LOCAL_PORT)`, `connect((GOGGLES_HOST, GOGGLES_PORT))`, `settimeout(0.25)`.
- Bundling (lead): `usbnet.py` imports `rndis`, `rndis_framing`, `rndis_session` from `tools/goggles-recv/`
  (sys.path fallback from the repo layout). A frozen Mac app must ship those three files or move them into
  `gui/recv/` the way `live_protocol.py` was moved.

## Decisions

- QUERY is done outside `RndisSession` (it has no QUERY support): `rndis.pack_query` / `unpack_query_complete`
  with its own RequestId range (0x40000001...), while the session is INITIALIZED with nothing outstanding. A
  non-success QUERY status is not fatal; a timeout is.
- Our MAC is random and locally administered (the task), not the device-reported permanent address; that address is
  kept in `link.device_mac` for diagnostics. Packet filter = DIRECTED|ALL_MULTICAST|BROADCAST|PROMISCUOUS (0x2D, as
  Linux rndis_host), so the device does not filter frames for a MAC it did not report.
- No `set_configuration()` and no touching of other interfaces: the active configuration is read only. Kernel driver
  detach only on the two RNDIS interfaces, only if one is active (Linux), re-attached on close.
- Control exchange waits up to 0.5 s for RESPONSE_AVAILABLE, then polls GET_ENCAPSULATED_RESPONSE anyway (Linux
  rndis_host does the same); one zero byte or a stall means "nothing yet"; overall timeout 10 s (USB mapping).
- Bulk framing per transfer (Linux behaviour): a tail is carried to the next read only when the transfer filled the
  whole 16 KiB read buffer; a tail of fewer than 8 zero bytes is the short-packet pad; anything else counts as
  malformed. On FramingError the whole messages before the bad header are kept.
- Outgoing frames are padded to 60 bytes; a message that is a multiple of wMaxPacketSize gets one zero byte (Linux
  rndis_host, no ZLP on macOS libusb).
- UDP checksum is computed on send (legal to leave 0, but some stacks drop it); not verified on receive (USB has
  its own CRC; costs CPU per video packet). IPv4 header checksum is verified.
- sendto never blocks on ARP: up to 3 datagrams wait for the answer, then go out; after 3 s without an answer they
  are dropped and counted (a real stack behaves alike). `resolve()` is the blocking form.
- Only 192.168.60.2 is a peer (ARP and UDP); anything else raises PermissionError before a frame is built.
- HALT is sent on close (Linux does on unbind); errors are swallowed.
- Did not create `gui/recv/__init__.py` (the other worker owns it; it existed by the time the module was written).

## Cost notes

- 2026-12-18 Mac worker: most turns went to reading the inputs (rndis_session.py alone is 777 lines) before writing;
  the module and the 14 tests passed on the first run. A one-paragraph API summary of rndis_session (what it does not
  cover: QUERY) in docs/agent-map.md would have saved one large read.
- 2026-12-18 macndk worker: most turns went to text-test regexes tripping on echo lines that quote the command
  ("sdkmanager --install exit"); a shared helper in tests that returns one workflow step's code without comments and
  echo strings would have saved two runs.
- 2026-12-18 macndk pin worker: one wasted turn on a neg_control run whose -k selected no test (exit 5 read as
  NEG OK); neg_control should treat pytest exit 5 as NEG BAD.
- Status 18.12 review fixes C (lane/181-fixC, d58c0406): gl_receive.py uses the core's gui/recv source.py and share_switch.py (no copies), so the relay rm at close and the menu check reach the Mac (pinned in test_gl_receive ServiceMode). Item 2: ReceiveTab asks before the first Start of an app session (confirmationDialog like MainView's uninstall one; service mode until power-off, share tile back off at Stop if the app switched it, ggl_lvrelay copied to /data/local/tmp and deleted at Stop; German in de.lproj); ReceiveConsent in GogglesLinkCore builds the arguments with --consent-service-mode; gl_receive.py refuses a start without it (Consent tests 3, NEG OK on the old gl_receive.py). Swift not built here (macOS CI only): ReceiveStreamTests.receiveConsent added, unverified until CI.
- Status 18.12 review fixes D (lane/181-fixD), item 7: the Mac app is not shipped without the pinned goggles-side relay. New mac-app/scripts/check_relay.sh (relay at "$RES/upstream/tools/goggles-recv/lvrelay/dist/ggl_lvrelay", the layout build_app.sh copies to; shasum -a 256 = RELAY_SHA256 read with build_app.sh's sed from the app's own gui/recv/source.py; pin must be 64 hex; one ERROR line otherwise); check_app.sh runs it before the signature check, so the release step "Check the app from the zip" fails the app job. build_app.sh still builds without the relay but its WARNINGs say NOT shippable. macos.yml relay step: no continue-on-error, no NDK r26d or a failed build.sh -> exit 1; new step "Negative control - the check fails on an app whose goggles-side relay is changed or missing" (appends a byte, then deletes the relay in a ditto copy; requires failure and greps the relay ERROR line, which proves the relay check and not the signature). package job: PyInstaller CLI, goggles_link_mac imports no gui.recv and the .spec bundles none, so no Goggles -> Mac there; left as is. Tests: test_mac_relay_required.py (new, 14: 5 text checks, 9 runs of check_relay.sh in Git Bash on fake app folders) + test_mac_relay_ndk.py (old never-fails test replaced): 20 passed; NEG OK for each of macos.yml, check_app.sh, build_app.sh, check_relay.sh reverted to 13aedb8a; -k "mac or relay or workflow" 324 passed, 3 skipped. Not verified here (macOS CI only): check_app.sh as a whole on a real app, the NDK step failing, the new negative-control step.
- 2026-12-18 fixD worker: most turns were small regex fixes in the text tests (a greedy pattern over backslash-continued echo lines); a shared helper in tests that returns one workflow step's or script's code (comments and echo strings dropped, continuations joined) would have saved a run.
