# FAQ

Unofficial project, not affiliated with or endorsed by DJI. Not legal advice. Details: [SECURITY.md](../SECURITY.md), [warnings.md](warnings.md).

## Safety

### What does the program change on my goggles?
On DJI Goggles 3: service mode, root ADB, SELinux permissive and an injected `dji_glasses` service (all in memory, until power-off), and receiver files in `/vendor/natartos/` and `/data/local/tmp/` (until `--uninstall`). `/system` is never touched; `/vendor` is remounted read-only after each write.

### What goes away after a reboot, and what does not?
A power-cycle ends debugging, SELinux permissive and the injected service. The receiver files stay until you run `--uninstall`. A WinUSB driver set up on your PC stays until `--restore-usb`.

### Can it brick my goggles? What do I do if something goes wrong?
We cannot rule it out and we cannot repair goggles. Recovery order: power-cycle the goggles; `--uninstall`; reflash with DJI Assistant 2; contact DJI support.

### Does a DJI update still work?
Unknown. Whether an OTA update installs with our folder present has not been verified. Run `--uninstall` first.

### Does it void my warranty?
It may affect the DJI warranty, DJI Care Refresh or your DJI account. Your statutory consumer rights against the seller are not changed by this text.

### Can the goggles overheat?
Long sessions heat them. The program pauses the picture when the goggles report high temperature; the effect of the pause on temperature is not yet measured. If the temperature cannot be read, the program says so and does not pause.

### Other risks?
Battery drain, panel burn-in from static images, no goggles menu or anti-fog while streaming, and root ADB open on the USB link while the program runs. Do not use it to fly a real aircraft.

### Which goggles work?
DJI Goggles 3 is verified. Other models are experimental or refused.
