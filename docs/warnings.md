# Warnings: what can go wrong, and the risks you accept

An honest list. Read it before you run Shramko Goggles Link on your own goggles. Unofficial project, not affiliated with or endorsed by DJI. Not legal advice.

## What stays and how to remove it

- **Until power-off:** service mode, root ADB (open to anything on the USB link) and the injected `dji_glasses` service. Power-cycling the goggles ends them.
- **While the program runs:** SELinux permissive, the injected `dji_glasses` and the receiver. The program undoes them when it stops and at `--uninstall`; when the window is closed or the PC goes away (killed, asleep, crashed, cable pulled), a watchdog on the goggles undoes them by itself (at once on the program's stop request, else after 20 s without a PC connection). When SELinux cannot be set back safely the recovery steps are printed (or logged on the goggles) and it stays permissive until power-off.
- **Older versions (before this change):** closing the window or losing the link left the goggles frozen until power-off. Power-cycle the goggles after using an older version. One user reported goggles that did not power on until a charger was connected (cause unknown): if yours do not power on, connect a charger.
- **Until `--uninstall`:** receiver files in `/vendor/natartos/` and `/data/local/tmp/`.
- **Never touched:** `/system`. `/vendor` is remounted read-only after each write.
- **On the PC:** a WinUSB driver on one interface if no DJI driver was present (undo with `--restore-usb`).
- **Recovery order:** power-cycle; `--uninstall`; reflash with DJI Assistant 2; DJI support.
- **Unknown:** whether a DJI OTA update installs with our folder present. Uninstall first.

## Goggles modification risk

- It may affect your DJI warranty, DJI Care Refresh or your DJI account. The risk is yours to accept.
- A bug, an unknown firmware, a cable pulled at the wrong moment or a DJI update can make the goggles misbehave or refuse an update. We cannot repair your goggles.
- Never modify the deploy steps to write to `/system`.
- Goggles binaries are cross-compiled from upstream sources; check `goggles-mods/dist/SHA256SUMS.txt`.

## Hardware and health

- **Heat.** Long sessions heat the goggles. The Goggles 3 firmware we tested does not report its temperature, so there is no heat pause (the program says so once when the picture starts). Take breaks and stop if the goggles feel hot.
- **Battery** drains during streaming. The program cannot read the battery level on this firmware and does not pause for a low battery.
- **Burn-in.** Static images can wear the panels.
- **Menus.** The goggles' own menu and anti-fog may be unavailable while streaming.
- **Health.** Stop on discomfort, eye strain, dizziness or nausea. Never fly a real aircraft with this tool: it shows your PC screen, not a live drone feed.

## Hardware and software limits

- **DJI Goggles 3 is the verified model.** Integra and other models are experimental or refused. Two devices with the same USB VID:PID on one PC are not supported.
- **Encoder.** A hardware encoder is used when one is found; a software x264 encoder exists as a fallback.
- **DJI Assistant 2** must be closed while the program runs; the program sets up the USB driver it needs.
- **Exact 1080p and timing.** The panel has no scaler and the decoder is strict (one reference frame, one slice, Annex-B).

## The installer and Windows SmartScreen

- The installer is not code-signed; SmartScreen may warn. Choose **More info, Run anyway**.
- Check the SHA-256 on the download page: `certutil -hashfile <installer>.exe SHA256`.
- It is distributed only from the project's own site (<https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/>).

## Unpredictable

DJI firmware or driver updates, antivirus software and GPU driver changes can break a working setup. Open an issue with goggles model, firmware, GPU and the log.
