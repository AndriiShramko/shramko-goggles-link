"""A colour film for the goggles: does a strong colour look flat in moving pictures?

    python tools/colour-tests/make_film.py OUTDIR [--ffmpeg PATH]     OUTDIR/film.mkv, 74 s
    ffplay -fs -loop 0 -i OUTDIR/film.mkv                              full screen on the screen that is streamed

Nine scenes of 8 s, one colour each: a lit sphere that moves in a circle and moving cloth folds, shaded from dark to
the full colour, then 2 s of END. 1 RED, 2 ORANGE, 3 MAGENTA, 4 GREEN, 5 BLUE, 6 YELLOW, 7 CYAN, 8 SKIN, 9 FIRE. On
a display that cuts a colour, the bright part of its sphere and folds goes flat (one colour, no shading) where the
PC shows shading. Green, yellow, cyan and skin are the check (see README.md, "Strong colours").

ffmpeg draws the pictures (its geq filter, no download, standard library only here); the film is 480x270 at 30
pictures a second, lossless (FFV1, RGB), and the player scales it up: smooth shading only, nothing that scaling
changes. It takes a few minutes.

Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_pictures import Canvas, LABEL  # noqa: E402

W, H, FPS, SCENE_S, END_S = 480, 270, 30, 8, 2
DESIGN = 960          # the shapes are drawn in 960x540 units (X and Y below are scaled to them)
SCENES = (('RED', (1.0, 0.0, 0.0)), ('ORANGE', (1.0, 0.45, 0.0)), ('MAGENTA', (1.0, 0.0, 0.6)),
          ('GREEN', (0.0, 1.0, 0.0)), ('BLUE', (0.0, 0.2, 1.0)), ('YELLOW', (1.0, 1.0, 0.0)),
          ('CYAN', (0.0, 1.0, 1.0)), ('SKIN', (1.0, 0.75, 0.6)), ('FIRE', None))

# geq: one expression per channel, X, Y the pixel, T the time in the scene. st()/ld() keep the shared parts. XX
# and YY are X and Y in 960x540 units.
_SHAPES = (
    'st(0,(XX-(280+70*sin(2*PI*T/8)))/165);'                      # sphere: x from its centre, in radii
    'st(1,(YY-(300+45*cos(2*PI*T/8)))/165);'
    'st(2,ld(0)*ld(0)+ld(1)*ld(1));'                              # distance squared: inside below 1
    'st(3,sqrt(max(1-ld(2),0)));'                                 # the sphere's z
    'st(7,-0.45+0.25*cos(2*PI*T/12));st(8,-0.5+0.2*sin(2*PI*T/12));'   # the light moves round
    'st(4,0.25+0.75*clip((ld(0)*ld(7)+ld(1)*ld(8)+ld(3)*0.75)/sqrt(ld(7)*ld(7)+ld(8)*ld(8)+0.5625),0,1));'
    'st(5,0.55+0.45*(0.5+0.5*sin(2*PI*(XX/75+0.35*sin(YY/47.5+T*0.6)-T/5))));'   # cloth folds
    'st(6,between(XX,530,939)*between(YY,90,509));'
)
_FIRE = ('st(0,clip(1.15-YY/540+0.22*sin(XX/30.5+T*2.1)*sin(YY/21.5+T*6)+0.12*sin(XX/11.5-T*4.7+YY/14.5)'
         '+0.08*sin(XX/5.5+YY/8.5+T*9),0,1));')


def _units(expr):
    f = DESIGN / float(W)
    return expr.replace('XX', '(X*%g)' % f).replace('YY', '(Y*%g)' % f)


def channel(k):
    """geq expression of one channel whose share of the scene's colour is k (0..1)."""
    return (_SHAPES + '255*if(lt(ld(2),1),%g*ld(4),if(ld(6),%g*ld(5),0.05+0.07*YY/540))' % (k, k))


def fire_channels():
    return (_FIRE + '255*clip(ld(0)*2.2,0,1)', _FIRE + '255*0.85*clip((ld(0)-0.45)*1.8,0,1)',
            _FIRE + '255*0.5*clip((ld(0)-0.8)*2.5,0,1)')


def scene_filter(colour, seconds=SCENE_S):
    r, g, b = (_units(e) for e in (fire_channels() if colour is None else (channel(k) for k in colour)))
    return ("color=c=black:s=%dx%d:r=%d:d=%g,format=gbrp,geq=r='%s':g='%s':b='%s'"
            % (W, H, FPS, seconds, r, g, b))


def label(text):
    c = Canvas((0, 0, 0), w=12 * len(text) + 10, h=24)
    c.text(5, 5, text, 2, LABEL)
    return c


def run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True)
    except OSError:       # not there, or not a program
        raise SystemExit('FFmpeg was not found (tried: %s). Install it, or use --ffmpeg PATH.' % cmd[0]) from None
    if r.returncode:
        raise SystemExit('ffmpeg failed: %s' % r.stderr.decode('utf-8', 'replace')[-600:])


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('outdir')
    ap.add_argument('--ffmpeg', default='ffmpeg')
    a = ap.parse_args(argv)
    os.makedirs(a.outdir, exist_ok=True)
    parts = []
    for k, (name, colour) in enumerate(SCENES + (('END', ()),), 1):
        png = os.path.join(a.outdir, 'label-%d.png' % k)
        with open(png, 'wb') as f:
            f.write(label(name if name == 'END' else '%d %s' % (k, name)).png())
        part = os.path.join(a.outdir, 'part-%d.mkv' % k)
        src = ('color=c=black:s=%dx%d:r=%d:d=%g,format=gbrp' % (W, H, FPS, END_S) if name == 'END'
               else scene_filter(colour))
        where = '(W-w)/2:(H-h)/2' if name == 'END' else '8:8'
        run([a.ffmpeg, '-y', '-v', 'error', '-f', 'lavfi', '-i', src, '-i', png, '-filter_complex',
             '[0][1]overlay=%s:format=rgb,format=gbrp' % where, '-c:v', 'ffv1', '-level', '3', part])
        parts.append(part)
        print('scene', k, name, flush=True)
    listing = os.path.join(a.outdir, 'parts.txt')
    with open(listing, 'w', encoding='utf-8') as f:
        f.writelines("file '%s'\n" % os.path.basename(p) for p in parts)
    film = os.path.join(a.outdir, 'film.mkv')
    run([a.ffmpeg, '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', listing, '-c', 'copy', film])
    for p in parts + [listing] + [os.path.join(a.outdir, 'label-%d.png' % k) for k in range(1, len(parts) + 1)]:
        os.remove(p)
    print('written', film)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
