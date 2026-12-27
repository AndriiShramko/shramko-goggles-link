# Lane 1101-integra-nodriver (B-009)

An Integra (Windows calls it `e3t`) on a PC without any USB driver for it did not start in 1.8.7 to 1.10.0: the program
set up WinUSB only for goggles whose USB name says the model.

- [x] Launcher: `bridge_setup_driver(dev, chosen, choice)`, `_bridge_settled`, `_bridge_link_there`. Only MI_04, only when
  it has no driver at all, only `e3t` or a named Goggles 2 / Integra, only the one chosen device (`check_one_device`).
- [x] Bridge: `no_driver`, `NO_USB_DRIVER_TEXT`, `NOTHING_CHANGED_TEXT`, `USB_BACK_LATE_TEXT`. `BridgeOpener` already opens
  WinUSB on MI_04 through `goggles_usb.WinUsbLink` (out 0x04, in 0x85, as goggles-bridge's own link): no new class.
- [x] Window texts: 3 new keys and the last sentence of `py.home.e3t_nodriver` in 15 languages (14 machine translations).
- [x] Tests: `tests/test_b009_integra_no_driver.py`, `tests/test_b009_texts.py`; negative control against a7ba3e9d.
- [ ] Live check on an Integra (below). Nothing here ran against goggles.
- [ ] Lead's decision, pinned by `tests/test_e3t_window.py`, not changed here: Home has no Start for an `e3t` without a
  driver (its line now points to the Goggles screen), and for an `e3t` on WinUSB Home's Start runs the Goggles 3 session,
  which refuses an Integra. After this lane's setup every Integra is in that second state. Proposal: `gui/home.py`
  `e3t_on_usb()` gives the `bridge` path for WinUSB and for no driver too; it asks the model first and hands a Goggles 3
  over.

## Live check

1. Device Manager: uninstall the Integra's MI_04 without "delete the driver software", then see that it has no driver. If
   Windows puts DJI's driver back by itself, the check needs a PC or a virtual machine that never had it.
2. Goggles on More > DJI Virtual Flight, window, Goggles screen, Start. Expect one question from Windows; answer No.
   Expect the text "Press Start again and click Yes", MI_04 still without a driver.
3. Start again, Yes. Expect the picture in the goggles without a replug, and "bridge path: the control interface has no
   driver" once in the run log.
4. Stop, Start on the Goggles screen: no question, the picture. Pull the cable during the picture and plug it into the same
   port: the picture comes back.
5. `--restore-usb`, replug: DJI's driver is back, Start works as in 1.10.0 with no question.

## Cost notes

Most turns went to reading: the launcher, `winpnp`, `goggles_usb` and the window's text tables. Existing bridge rigs that
list an MI_04 without its `service` cost one more test run; `no_driver()` treats that as "not read".
