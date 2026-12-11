"""Writes the SVG masters of Shramko Goggles Link Mobile (lead 38, 11.12): app icon, Android adaptive icon layers,
Discord icon and banner, the announcement image and the social card. Standard library only; run it from anywhere:

    python mobile/brand/make_brand.py

One motif for all: a phone and goggles joined by a dotted signal line, in the colours of the Windows window
(gui/ui/shell.html). The goggles are the program's own goggles icon (gui/ui/icons.svg), not a DJI shape or logo.
PNG renders are made outside the repo (headless Chrome); sizes are listed in mobile/ui/README.md.
Part of Shramko Goggles Link (AGPL-3.0-or-later).
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONT = "'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
TXT, MUTED, ACCENT, WARN = '#e6eaf0', '#9aa4b2', '#4f9cff', '#f2c14e'

DEFS = """<defs>
  <linearGradient id="screen" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4f9cff"/><stop offset="1" stop-color="#7b5cff"/></linearGradient>
  <linearGradient id="signal" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#4f9cff"/><stop offset="1" stop-color="#a48bff"/></linearGradient>
  <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#151c2c"/><stop offset="1" stop-color="#0b0e14"/></linearGradient>
  <radialGradient id="glow" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#4f9cff" stop-opacity=".30"/><stop offset="1" stop-color="#4f9cff" stop-opacity="0"/></radialGradient>
</defs>"""

# The motif in a 1024 x 1024 frame; its content spans about x 110..960, y 115..940 (centre 535, 528).
MOTIF = """<g>
  <circle cx="535" cy="528" r="440" fill="url(#glow)"/>
  <path d="M432 610 C 575 610, 655 520, 672 392" fill="none" stroke="url(#signal)" stroke-width="28" stroke-linecap="round" stroke-dasharray="0 50"/>
  <g transform="translate(540 20) scale(19)" stroke="#e6eaf0" stroke-width="1.1" stroke-linejoin="round" stroke-linecap="round">
    <path d="M6 8l1.5-3h9L18 8" fill="#171b22"/>
    <path d="M4 8h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-4.5L12 14l-3.5 3H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2z" fill="#1e242d"/>
    <ellipse cx="7.4" cy="11.9" rx="2.5" ry="1.7" fill="url(#screen)" stroke="none"/>
    <ellipse cx="16.6" cy="11.9" rx="2.5" ry="1.7" fill="url(#screen)" stroke="none"/>
  </g>
  <rect x="122" y="452" width="290" height="486" rx="50" fill="#1e242d" stroke="#e6eaf0" stroke-width="24"/>
  <rect x="152" y="500" width="230" height="400" rx="18" fill="url(#screen)"/>
  <rect x="232" y="472" width="70" height="11" rx="5.5" fill="#e6eaf0" opacity=".75"/>
  <path d="M236 640 v120 l96 -60 z" fill="#ffffff" stroke="#ffffff" stroke-width="10" stroke-linejoin="round"/>
</g>"""
CX, CY = 535, 528


def motif(scale, cx, cy):
    """The motif scaled by `scale` with its centre at (cx, cy)."""
    return '<g transform="translate(%.1f %.1f) scale(%.4f)">%s</g>' % (cx - CX * scale, cy - CY * scale, scale, MOTIF)


def svg(w, h, body, background=True):
    bg = '<rect width="%d" height="%d" fill="url(#bg)"/>' % (w, h) if background else ''
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">\n'
            '<!-- Shramko Goggles Link Mobile, made by mobile/brand/make_brand.py (AGPL-3.0-or-later) -->\n'
            '%s\n%s\n%s\n</svg>\n' % (w, h, w, h, DEFS, bg, body))


def text(x, y, size, words, fill=TXT, weight=400, anchor='start'):
    words = words.replace('&', '&amp;')
    return ('<text x="%d" y="%d" font-family="%s" font-size="%d" font-weight="%d" fill="%s" text-anchor="%s">%s</text>'
            % (x, y, FONT, size, weight, fill, anchor, words))


def pill(x, y, w, h, words, size, fill='#2563c9', color='#ffffff', stroke=None):
    border = ' stroke="%s" stroke-width="2"' % stroke if stroke else ''
    return ('<rect x="%d" y="%d" width="%d" height="%d" rx="%d" fill="%s"%s/>' % (x, y, w, h, h // 2, fill, border)
            + text(x + w // 2, y + h // 2 + size * 0.36, size, words, color, 700, 'middle'))


def poster(w, h, s, mx, my, left, top, k):
    """A poster: the motif on the right, the words on the left; k scales every font size."""
    lines = [
        text(left, top, 30 * k, 'Shramko Goggles Link Mobile', ACCENT, 700),
        text(left, top + 92 * k, 80 * k, 'Your phone in your', TXT, 700),
        text(left, top + 184 * k, 80 * k, 'DJI goggles —', TXT, 700),
        text(left, top + 276 * k, 80 * k, 'build it with us', 'url(#signal)', 700),
        text(left, top + 350 * k, 30 * k, 'Android and iPhone · prototype, contributors wanted', MUTED),
        pill(left, top + 392 * k, 470 * k, 56 * k, 'Prototype: does not stream yet', 24 * k, '#3a2f12', WARN, WARN),
        text(left, h - 44 * k, 22 * k, 'Independent open-source project (AGPL-3.0), not made by DJI · '
             'github.com/AndriiShramko/shramko-goggles-link', MUTED),
    ]
    return svg(w, h, motif(s, mx, my) + '\n' + '\n'.join(lines))


def files():
    banner = [
        text(48, 150, 34, 'Shramko Goggles Link', TXT, 700),
        text(48, 194, 34, 'Mobile', ACCENT, 700),
        text(48, 252, 24, 'Your phone in your DJI goggles'),
        text(48, 288, 20, 'Android · iPhone · prototype', MUTED),
        pill(48, 318, 236, 48, 'Build it with us', 20),
        text(48, 500, 16, 'Open source · not made by DJI', MUTED),
    ]
    return {
        'app-icon.svg': svg(1024, 1024, motif(0.80, 512, 512)),          # iOS 1024 (no transparency), 512, 192
        'android-foreground.svg': svg(432, 432, motif(0.23, 216, 216), background=False),
        'android-background.svg': svg(432, 432, '<circle cx="216" cy="216" r="190" fill="url(#glow)"/>'),
        'discord-icon.svg': svg(512, 512, motif(0.40, 256, 256)),
        'discord-banner.svg': svg(960, 540, motif(0.50, 700, 280) + '\n' + '\n'.join(banner)),
        'announcement.svg': poster(1920, 1080, 0.95, 1400, 520, 120, 250, 1.0),
        'social-card.svg': poster(1200, 630, 0.58, 895, 300, 64, 120, 0.6),
    }


def main():
    for name, body in files().items():
        (HERE / name).write_text(body, encoding='utf-8', newline='\n')
        print('wrote', name)


if __name__ == '__main__':
    main()
