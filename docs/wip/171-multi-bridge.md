# Lane 171-multi-bridge (GAP 2): the Goggles 2 / Integra path opens the chosen device beside other DJI devices

Base: train-171 b4197d3. Brief: `U:/Temp/goggles-video/g8-171/multi/lane-171-multi-common.md`.
Report: `U:/Temp/goggles-video/g8-171/multi/171-multi-bridge-report.md`.

## Design (no _upstream edit)
- Upstream `ControlUsb.__init__` calls its module-global `select_control_device(devices)` on the PyUSB backend list,
  then claims interface 4 of the one device it returns. We already swapped that global for the call (D5); now
  `ControlOpener` (`control_opener(up, write_size, bus_name)`) swaps in `device_selector(up, bus_name)` when the
  open is "by name": only the MI_04 (ff/43/01) nodes are asked for their USB name with goggles_usb's libusb0 matcher
  `_node_bus_name` (standard GET_DESCRIPTOR string requests, bounded by SCAN_S), every node not taken is let go
  (`usb.util.dispose_resources`, no claim), and upstream's own selector gets `[the one node]`.
- `check_one_device(pnp, bus_name, port, choice)`: one DJI device = D5 as before (no string request at all);
  several and no choice = `choose_text` ("choose one with --goggles <name>", the window rewrites it to "choose them
  on the Goggles screen"); several and a choice = exactly one PnP device answers to it (full bus name or the part
  before '-', as `winpnp.pick_device`) and it is the pick -> `CHOSEN`; none = gone (no attempt); two or more = refused.
- `check_pick()` runs before every open (transport_factory, ask_model_first, --bridge-probe): sets the opener's
  `by_name`; an opener without it (custom) with several devices is refused (fail closed).
- Backend side: two control interfaces reporting the chosen name, or any control interface whose name could not be
  read (even beside one that reports it, A1 of the check) = DeviceRefused, every node let go, nothing claimed; all
  others answering other names = upstream's DeviceNotFoundError (wait, no attempt). Upstream's selector raising after
  the pick (LinkSpeedError, RuntimeError) lets the picked node go (R2).
- After the open the identity reply decides as before: only ZV900 / ZV901 go on; ZV902 = Goggles3Answered, any other
  = IdentityRefused, the link is closed.
- The choice: `goggles_choice(argv)` = `--goggles` value, else `winpnp.SELECT['bus_name']`, else `SHRAMKO_GOGGLES`.

## Status
- [x] Step 1 (75d2ef0): chosen-device opener + check, tests `tests/test_bridge_chosen_device.py` (20), NEG OK on b4197d3 (20 failed); tests/test_bridge_*.py + test_goggles3_hand_over.py 466 passed, ruff clean
- [x] Step 2: panel lane requests for shramko_goggles_link.py: `C:/dev/ggl-wt/171-multi-panel/docs/wip/171-multi-panel.md` did not exist at the end of this worker (14.12): no request taken. A later worker reads it again.

- [x] Step 3 fix round of U:/Temp/goggles-video/g8-171/multi/171-multi-bridge-check.md (f9c40d3): A1 major (by_bus_name refuses on any unread control interface), R2 (handle let go when upstream's selector raises), R3 (gone text names the device, not "no DJI device"); tests: adversary 4 + 2 new in test_bridge_chosen_device.py; adv + chosen + one_device 43 passed; NEG OK on b4197d3 and on 6297be5 (6 failed each), ruff clean. R4 not done: no production code sets winpnp.SELECT['port'] (only tests), so a port-only choice cannot happen today. R5 = request below. R6 informational.

## Requests to other lanes / the lead
- Panel lane 171-multi-panel (gui/, R5 of the check): choose_text, same_name_text, unread_name_text, no_pick_text of orchestrator/bridge_goggles2.py reach the window in English in every language (no en.json key). gui/texts.py rewrites choose_text to "choose them on the Goggles screen" (plural for one device): needs keys in en.json + shell.html + every translation, and the rewrite in singular.
- Lead (docs, after G8 live): docs/FAQ.md:75 and docs/STATUS.md:195 say the bridge path needs "only one DJI device on USB"; with this lane it needs one only when no device is chosen (--goggles / the selected row).

## Not verified
- Live: the Integra's MI_04 libusb0 node reporting `e3t-<SN>` as a string through upstream's backend, and the Goggles 3
  stock-mode MI_04 answering string requests in time (no live run in this lane; the lead's G8).

## Cost notes
- 14.12 worker 2 (fix round): 14 replies. Most turns: finding the probe/retry message sites and the test rig shape (Phys, factory_for, run_bridge probe); a grep over gui/ with a long-line file (shell.html) blew one reply's output - grep gui/ with -l or exclude shell.html. The check naming the exact fix line saved the design work.
- 14.12 reviewer/adversary: HOLD on A1 (by_bus_name goes on with one name hit beside an unread control interface; tests/test_171_multi_bridge_adv.py, 4 fail; fix `if unread:`), see U:/Temp/goggles-video/g8-171/multi/171-multi-bridge-check.md. Most turns: tracing upstream ControlUsb, goggles_usb._node_bus_name and the hand_over chain; a diff-local note "hit + unread = ?" in the report would have pointed at it at once.
- 14.12 worker 1: most turns went to reading the D5 code, upstream ControlUsb and the old grep test that banned string reads; the brief naming upstream usb_transport.py ~130-155 and tests/test_bridge_one_device.py grep pin up front would have saved ~3 turns.
