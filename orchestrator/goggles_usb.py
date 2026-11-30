"""USB transport for the DJI Goggles 3 DUML link (macOS, libusb-1.0 through PyUSB).

The one thing this module has to do on a stock (not yet enabled) pair of goggles is to send a
short DUML command over the bulk interface MI_04 (endpoints 0x04 OUT / 0x85 IN). macOS attaches no
driver of its own to that vendor interface, so libusb reaches it directly - there is no driver to
install or swap.

detect()  - read-only handshake, returns model + firmware (does NOT change state)
enable()  - run the adb-enable plan (temporary root; the goggles re-enumerate)

DUML handshake/enable flow ported from grom-labs/toolya cli/src/usb.rs (AGPL-3.0).
"""
import time

import duml

DRAIN_MS = 200
HS_MS = 300
SCAN_MS = 150
ENABLE_WAIT_MS = 5000
EP_OUT = 0x04
EP_IN = 0x85
DUML_MI = 4


class NotConnected(RuntimeError):
    """The goggles are not on USB at all."""


class UsbBusy(RuntimeError):
    """Another program (DJI Assistant 2, usually) holds the DUML interface."""


class UsbGone(RuntimeError):
    """The device went away mid-transfer - what a successful enable looks like."""


class UsbTimeout(RuntimeError):
    """A transfer timed out (nothing to send/receive right now) - NOT a disconnect."""


# A libusb-1.0 timeout arrives as a USBTimeoutError with backend code -7 (LIBUSB_ERROR_TIMEOUT),
# errno 60 on macOS (110 on Linux) and the text "Operation timed out". All of them are recognised,
# so a quiet read is never taken for a disconnect.
def _is_timeout(e):
    import usb.core
    tt = getattr(usb.core, 'USBTimeoutError', None)
    if tt is not None and isinstance(e, tt):
        return True
    if getattr(e, 'errno', None) in (110, 60):
        return True
    if getattr(e, 'backend_error_code', None) in (-116, -7):
        return True
    msg = str(e).lower()
    return 'timeout' in msg or 'timed out' in msg


class UsbLink:
    """One claimed bulk interface of the goggles."""
    kind = 'libusb1'

    def __init__(self, dev, iface, ep_out, ep_in):
        self.dev, self.iface, self.ep_out, self.ep_in = dev, iface, ep_out, ep_in
        self.label = 'libusb-1.0 iface %d' % iface

    def open(self):
        import usb.core
        import usb.util
        try:
            usb.util.claim_interface(self.dev, self.iface)
        except usb.core.USBError as e:
            s = str(e).lower()
            if 'in use' in s or 'busy' in s or 'denied' in s:
                raise UsbBusy(str(e).strip())
            raise

    def close(self):
        import usb.core
        import usb.util
        try:
            usb.util.release_interface(self.dev, self.iface)
        except (usb.core.USBError, OSError):
            pass

    def write(self, data, timeout_ms=500):
        import usb.core
        try:
            self.dev.write(self.ep_out, data, timeout=timeout_ms)
        except usb.core.USBError as e:
            if _is_timeout(e):
                # A write timeout means the packet did not go out - not that the device vanished
                # (otherwise the enable step would falsely report success).
                raise UsbTimeout(str(e).strip())
            raise UsbGone(str(e).strip())

    def read(self, length=65536, timeout_ms=HS_MS):
        import usb.core
        try:
            return bytes(self.dev.read(self.ep_in, length, timeout=timeout_ms))
        except usb.core.USBError as e:
            if _is_timeout(e):
                return b''          # nothing to read yet - normal, not a disconnect
            raise UsbGone(str(e).strip())


class Goggles:
    def __init__(self, links, iface_summary=(), adb_mode=False, driver='', n_devices=0):
        self.links = links
        self.pipes = links                  # old name, kept for callers
        self.iface_summary = list(iface_summary)
        self.adb_mode = adb_mode
        self.driver = driver                # human-readable: what carries the link
        self.devices = [None] * n_devices

    @classmethod
    def open(cls):
        """Find the DUML link. Raises NotConnected when the goggles are not on USB."""
        import usb.core
        import macusb
        wanted = {(p.ep_out, p.ep_in | 0x80) for p in duml.enable_plan()['ports']}
        devices = list(usb.core.find(find_all=True, idVendor=duml.VID, idProduct=duml.PID,
                                     backend=macusb.libusb_backend()) or [])
        if not devices:
            raise NotConnected('goggles not found (VID 0x2CA3 PID 0x0020) - plugged in?')
        links, summary, adb = [], [], False
        for dev in devices:
            for intf in dev.get_active_configuration():
                addrs = {ep.bEndpointAddress for ep in intf}
                summary.append('%d %02x/%02x/%02x' % (intf.bInterfaceNumber, intf.bInterfaceClass,
                                                       intf.bInterfaceSubClass, intf.bInterfaceProtocol))
                if (intf.bInterfaceClass, intf.bInterfaceSubClass, intf.bInterfaceProtocol) == (0xFF, 0x42, 0x01):
                    adb = True
                for ep_out, ep_in in wanted:
                    if ep_out in addrs and ep_in in addrs:
                        links.append(UsbLink(dev, intf.bInterfaceNumber, ep_out, ep_in))
        return cls(links, summary, adb_mode=adb, driver='libusb-1.0', n_devices=len(devices))

    # ---- low level -------------------------------------------------------
    def _drain(self, link):
        for _ in range(15):
            if not link.read(65536, DRAIN_MS):
                break

    def _handshake(self, link, plan):
        blob = bytearray()
        for i, pkt in enumerate(plan['handshake']):
            try:
                link.write(pkt)
            except (UsbGone, UsbTimeout):
                break
            time.sleep(0.05 if i < plan['init_count'] else 0.06)
            data = link.read(65536, HS_MS)
            if data:
                blob.extend(data)
                if plan['expect'] in blob:
                    return bytes(blob)
        for _ in range(20):
            data = link.read(65536, HS_MS)
            if data:
                blob.extend(data)
                if plan['expect'] in blob:
                    return bytes(blob)
        return bytes(blob)

    def _each_open_link(self):
        """Yield every link that could be opened. Raises UsbBusy when all of them are held elsewhere."""
        busy, opened = None, 0
        for link in self.links:
            try:
                link.open()
            except UsbBusy as e:
                busy = e
                continue
            except Exception:  # noqa: BLE001
                continue
            opened += 1
            try:
                yield link
            finally:
                link.close()
        if not opened and busy is not None:
            raise busy

    # ---- public ----------------------------------------------------------
    def detect(self):
        """Read-only: handshake each link, return dict(model, device_id, firmware)."""
        plan = duml.enable_plan()
        if self.adb_mode:
            return dict(model=None, device_id=None, firmware=None, adb=True,
                        note='ADB already enabled (Android interface present)')
        last = dict(model=None, device_id=None, firmware=None, adb=False, note=None)
        best = -1
        for link in self._each_open_link():
            try:
                self._drain(link)
                blob = self._handshake(link, plan)
            except UsbGone:
                continue
            if len(blob) > best:        # remember the most-answering link, for diagnostics
                best = len(blob)
                last['raw_len'] = len(blob)
                last['iface'] = link.iface
                last['ep'] = hex(link.ep_out)
            dev_id, fw = duml.parse_version(blob)
            if dev_id or fw:
                last = dict(model=duml.model_name(dev_id), device_id=dev_id, firmware=fw,
                            adb=False, iface=link.iface, ep=hex(link.ep_out),
                            handshake_ok=plan['expect'] in blob, raw_len=len(blob))
                if plan['expect'] in blob:
                    return last
        return last

    def enable(self, log=print):
        """Run the adb-enable plan on the live DUML link. Returns True on success."""
        plan = duml.enable_plan()
        for link in self._each_open_link():
            try:
                self._drain(link)
                blob = self._handshake(link, plan)
            except UsbGone:
                continue
            if plan['expect'] not in blob:
                log('%s: no answer to the handshake' % link.label)
                continue
            dev_id, fw = duml.parse_version(blob)
            log('handshake ok (%s) device %s fw %s' % (link.label, dev_id, fw))
            return self._run_enable(link, plan, log)
        raise RuntimeError('the goggles did not answer on USB (%s)' % ('; '.join(self.iface_summary) or self.driver))

    def _run_enable(self, link, plan, log):
        time.sleep(0.2)
        try:
            self._drain(link)
        except UsbGone:
            return True
        log('enabling service mode (cmd_id 0x64)...')
        if self._send_and_wait(link, plan['enable'], ENABLE_WAIT_MS, log):
            return True
        log('cmd_id 0x64 did not switch - scanning 0x60-0x6F...')
        for pkt in plan['candidates']:
            cid = pkt[10]
            try:
                link.write(pkt)
            except UsbTimeout:
                continue
            except UsbGone:
                log('service mode enabled by cmd_id 0x%02x' % cid)
                return True
            for _ in range(8):
                try:
                    r = link.read(1024, SCAN_MS)
                except UsbGone:
                    log('service mode enabled by cmd_id 0x%02x' % cid)
                    return True
                if r and len(r) >= 11 and r[8] == 0xC0 and r[10] == cid:
                    break
                if not r:
                    break
            time.sleep(0.2)
        return False

    def _send_and_wait(self, link, pkt, wait_ms, log):
        try:
            link.write(pkt)
        except UsbTimeout:
            return False
        except UsbGone:
            log('service mode enabled by cmd_id 0x%02x' % pkt[10])
            return True
        deadline = time.monotonic() + wait_ms / 1000.0
        while time.monotonic() < deadline:
            try:
                link.read(1024, SCAN_MS)
            except UsbGone:
                log('service mode enabled by cmd_id 0x%02x' % pkt[10])
                return True
        return False


if __name__ == '__main__':
    g = Goggles.open()
    print('driver:', g.driver)
    print('interfaces seen:')
    for s in g.iface_summary:
        print('  iface', s)
    print('duml links:', [lk.label for lk in g.links])
    print('detect:', g.detect())
