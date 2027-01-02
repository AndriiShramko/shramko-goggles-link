"""`--region WxH+X+Y`: one part of the monitor instead of the whole of it (#41).

The string is the one of the Linux x11grab option (eyepiece_pc `--region`): size, then the offset from the monitor's
top-left corner, in the monitor's real pixels. This file holds the parser, the check against the monitor and the edit
of the grabber's source in goggles-bridge's ffmpeg command. Used by the Goggles 2 / Integra path (bridge_goggles2);
nothing here talks to goggles or starts a program.

The check has to be ours: FFmpeg's ddagrab does not refuse a rectangle that leaves the monitor, it makes it smaller
without a word (vsrc_ddagrab.c, config_props), and the person would see another part than the one asked for.

Part of Shramko Goggles Link, AGPL-3.0-or-later.
"""
import re
from collections import namedtuple

FLAG = '--region'
FORM = re.compile(r'([0-9]{1,5})x([0-9]{1,5})\+([0-9]{1,5})\+([0-9]{1,5})')
FORM_TEXT = '--region must look like 1920x1080+0+600 (width x height + left + top), not %r'
MIN_W, MIN_H = 160, 90                  # smaller is a typo, not a picture
SIZE = (1920, 1080)                     # the picture the goggles get
GFX_DOWNLOAD = 'hwdownload,format=bgra,format=nv12'       # goggles-bridge's, with AMF
# goggles-bridge's own chain after ddagrab, with bicubic (what it asks of gfxcapture)
GFX_FIT = ('hwdownload,format=bgra,scale=%d:%d:force_original_aspect_ratio=decrease:flags=bicubic:out_color_matrix=bt601,'
           'pad=%d:%d:(ow-iw)/2:(oh-ih)/2,format=nv12' % (SIZE * 2))
# What picks or changes the picture in another way. --match-display=auto (the launcher's own default) is not here: it
# belongs to the Goggles 3 path. The 360 options are refused with --experimental-bridge already.
NOT_WITH = {
    '--monitor': 'this path always shows the first monitor of the first graphics card',
    '--match-display': 'it changes the size of the monitor that the region is measured on',
    '--experimental-integra-native-capture': 'it sends the whole monitor at 1920x1080',
}


class RegionError(ValueError):
    """A `--region` that cannot be used; the message is for the window."""


# mon_w, mon_h: the monitor it was checked against; monitors: how many this PC has
Region = namedtuple('Region', 'w h x y mon_w mon_h monitors')


def parse(text):
    """(w, h, x, y) of 'WxH+X+Y'; RegionError for anything else."""
    m = FORM.fullmatch(text or '')
    if not m:
        raise RegionError(FORM_TEXT % (text or ''))
    w, h, x, y = map(int, m.groups())
    if w < MIN_W or h < MIN_H:
        raise RegionError('--region %s is too small: at least %dx%d' % (text, MIN_W, MIN_H))
    return w, h, x, y


def option(argv):
    """The value of `--region V` or `--region=V` in argv, None without it. RegionError: no value, or given twice."""
    found, k = [], 0
    while k < len(argv):
        name, eq, value = argv[k].partition('=')
        if name == FLAG:
            if not eq:
                k += 1
                value = argv[k] if k < len(argv) and not argv[k].startswith('--') else ''
            if not value.strip():
                raise RegionError('--region needs a value, e.g. 1920x1080+0+600')
            found.append(value.strip())
        k += 1
    if len(found) > 1:
        raise RegionError('--region is given twice')
    return found[0] if found else None


def captured_monitor(analysis):
    """The monitor goggles-bridge grabs (display_index 0: output 0 of adapter 0, not always the primary), or None."""
    for m in (analysis or {}).get('monitors') or ():
        if m.get('adapter_index') == 0 and m.get('output_index') == 0 and m.get('width') and m.get('height'):
            return m
    return None


def read_monitors():
    import autotune
    return autotune.analyse()


def fit(text, analysis):
    """The Region of `text` on the monitor of `analysis` this path grabs; RegionError when it leaves that monitor or
    the monitor's size is not known."""
    w, h, x, y = parse(text)
    m = captured_monitor(analysis)
    if m is None:
        raise RegionError('--region: the size of the monitor could not be read, so the region cannot be checked')
    mw, mh = m['width'], m['height']
    if x + w > mw or y + h > mh:
        raise RegionError('--region %s does not fit the monitor %s (%dx%d): it ends at %d,%d'
                          % (text, m.get('name') or '', mw, mh, x + w, y + h))
    return Region(w, h, x, y, mw, mh, len(analysis['monitors']))


def from_argv(argv, analyse=None):
    """The checked Region of argv, None without `--region`. RegionError names what is wrong. The monitor list is read
    only with the option. With several monitors only ddagrab: gfxcapture numbers them in another order (Windows', not
    the graphics card's), so its first monitor can be another one than the one checked here."""
    text = option(argv)
    if text is None:
        return None
    names = {a.partition('=')[0] for a in argv if a != '--match-display=auto'}
    for name, why in NOT_WITH.items():
        if name in names:
            raise RegionError('--region cannot be combined with %s: %s' % (name, why))
    parse(text)                           # a typo is named before the monitors are read
    region = fit(text, (analyse or read_monitors)())
    if region.monitors > 1 and any(a.lower() == '--capture=gfxcapture' for a in argv):
        raise RegionError('--region with several monitors works only with --capture=ddagrab')
    return region


def gfx_scaled_after(source, vf):
    """(source, filters) of goggles-bridge's gfxcapture without its own scaling: the picture is brought to SIZE by the
    scale filter instead, after the pacing, so only the pictures that are sent are copied off the card."""
    source = re.sub(r':(?:width|height|resize_mode|scale_mode)=[^:]*', '', source)
    if vf.startswith(GFX_DOWNLOAD + ','):                 # AMF: downloaded before the pacing
        vf = vf[len(GFX_DOWNLOAD) + 1:]
    return source, '%s,%s' % (vf, GFX_FIT)


def grab(cmd, region):
    """`cmd` (goggles-bridge's encoder_command) with its grabber limited to `region`; unchanged without one. The
    filters after ddagrab stay: they scale and pad every size to the 1920x1080 the goggles get. gfxcapture crops with
    its own options, and that crop is exact; but cropping and scaling together it loses detail (FFmpeg 9.1: small text is
    not sharp), so a part of the monitor of another size is scaled by gfx_scaled_after."""
    if region is None:
        return cmd
    r, out, done = region, list(cmd), 0
    for i, c in enumerate(out):
        if i and out[i - 1] == '-i':
            if c.startswith('ddagrab='):
                out[i] = '%s:video_size=%dx%d:offset_x=%d:offset_y=%d' % (c, r.w, r.h, r.x, r.y)
                done += 1
            elif c.startswith('gfxcapture='):
                if (r.w, r.h) not in (SIZE, (r.mon_w, r.mon_h)):
                    if out[i + 1:i + 2] != ['-vf'] or len(out) < i + 3:
                        continue          # refused below
                    c, out[i + 2] = gfx_scaled_after(c, out[i + 2])
                out[i] = '%s:crop_left=%d:crop_top=%d:crop_right=%d:crop_bottom=%d' % (
                    c, r.x, r.y, r.mon_w - r.x - r.w, r.mon_h - r.y - r.h)
                done += 1
    if done != 1:                         # a changed goggles-bridge: never the whole monitor instead of the region
        raise RegionError('--region: the screen capture of goggles-bridge was not recognised')
    return out


def text(region):
    return 'Only a part of the monitor is shown (--region): %dx%d at %d,%d of %dx%d.' % region[:6]
