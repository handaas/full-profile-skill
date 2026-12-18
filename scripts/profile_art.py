"""Self-contained cover illustrations for the two enterprise report editions."""
from __future__ import annotations

from math import cos, exp, pi, sin
from random import Random
from typing import Sequence


Point = tuple[float, float, float]


def _fibers() -> tuple[str, str]:
    """Route a bundle of illuminated strands along a cubic switchback."""
    gradients = """
      <linearGradient id="fiber" x1="0" y1="0" x2="1" y2=".35">
        <stop stop-color="#638FD5" stop-opacity=".26"/>
        <stop offset=".32" stop-color="#62A6F5"/>
        <stop offset=".64" stop-color="#98DBFF"/>
        <stop offset=".9" stop-color="#BDE8FF"/>
        <stop offset="1" stop-color="#619FFC" stop-opacity=".42"/>
      </linearGradient>
      <radialGradient id="halo">
        <stop stop-color="#24538A" stop-opacity=".70"/>
        <stop offset="1" stop-color="#102544" stop-opacity="0"/>
      </radialGradient>
      <filter id="diffuse"><feGaussianBlur stdDeviation="4"/></filter>
    """
    paths = []
    for i in range(59):
        f = (i - 29) / 29
        path = (
            f"M1660,{30 + 151*f:.1f}"
            f"C{1175 + 143*f:.1f},{-173 + 169*f:.1f} {1022 - 67*f:.1f},{98 + 107*f:.1f} "
            f"{1108 - 90*f:.1f},{241 + 52*f:.1f}"
            f"C{1205 - 94*f:.1f},{402 + 57*f:.1f} {1457 - 158*f:.1f},{186 - 36*f:.1f} "
            f"{1584 + 113*f:.1f},{304 - 63*f:.1f}"
            f"S{1641 + 54*f:.1f},{442 + 56*f:.1f} {1710 - 33*f:.1f},{532 + 133*f:.1f}"
        )
        opacity = .41 + .43 * (cos(i * 1.88)**2) * exp(-.7 * abs(f))
        width = .64 + .86 * (sin(i * 1.6)**4)
        if i % 8 == 0:
            paths.append(f'<path d="{path}" stroke="#4589EA" stroke-width="6" opacity=".48" filter="url(#diffuse)"/>')
        paths.append(f'<path d="{path}" stroke="url(#fiber)" stroke-width="{width:.2f}" opacity="{opacity:.2f}"/>')
        if i % 6 == 1:
            dash_start = 10 + i*.91
            paths.append(f'<path d="{path}" pathLength="100" stroke="#C8EDFF" stroke-width="1.24" opacity=".75" '
                         f'stroke-dasharray="1.4 125" stroke-dashoffset="{-dash_start:.1f}" stroke-linecap="round"/>')

    # The distribution is deterministic and densest where the strands gather.
    rng = Random(71)
    sparks = []
    for index in range(124):
        x = rng.uniform(995, 1630)
        target = 223 + 73 * cos((x - 1095) / 82) + (x - 1100) * .24
        y = target + rng.gauss(0, 44)
        radius = rng.choice((.55, .75, 1, 1.3, 1.8))
        opacity = rng.uniform(.15, .6)
        sparks.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius}" fill="#A8D9FF" opacity="{opacity:.2f}"/>')
        if index in (5, 28, 52, 73, 93):
            sparks.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="#8BCDFF" opacity=".78" filter="url(#diffuse)"/>')
    halo = '<ellipse cx="1305" cy="257" rx="410" ry="347" fill="url(#halo)"/>'
    return gradients, halo + '<g transform="scale(1 1.16)"><g fill="none">' + "".join(paths) + "</g>" + "".join(sparks) + "</g>"


def _engraving() -> tuple[str, str]:
    """Project and engrave a generic courthouse facade and its receding wing."""
    def point(x: float, y: float, z: float) -> tuple[float, float]:
        return 997 + .94*x + .61*y, 512 + .11*x - .30*y - .90*z

    def outline(coords: Sequence[Point], fill="none", ink="#8E3B2F", weight=.85):
        xy = " ".join(f"{u:.1f},{v:.1f}" for u, v in (point(*p) for p in coords))
        return f'<polygon points="{xy}" fill="{fill}" stroke="{ink}" stroke-width="{weight}"/>'

    def line(a: Point, b: Point, ink="#8E3B2F", weight=.65):
        x1, y1 = point(*a)
        x2, y2 = point(*b)
        return f'<path d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}" stroke="{ink}" stroke-width="{weight}" fill="none"/>'

    def plane(x1: float, x2: float, z1: float, z2: float, y=0, fill="#FBF8F0"):
        return outline(((x1, y, z1), (x1, y, z2), (x2, y, z2), (x2, y, z1)), fill)

    def rim(x1: float, x2: float, y1: float, y2: float, z: float):
        return outline(((x1, y1, z), (x2, y1, z), (x2, y2, z), (x1, y2, z)), "#EEDDD0")

    hatch = """
      <pattern id="etch" patternUnits="userSpaceOnUse" width="4" height="4" patternTransform="rotate(47)">
        <rect width="4" height="4" fill="#E7CEBE"/>
        <path d="M0 0V4" stroke="#9C5949" stroke-width=".66"/>
      </pattern>
      <pattern id="shade" patternUnits="userSpaceOnUse" width="3" height="3" patternTransform="rotate(30)">
        <rect width="3" height="3" fill="#F6ECE0"/>
        <path d="M0 0V3" stroke="#AF7564" stroke-opacity=".63" stroke-width=".5"/>
      </pattern>
      <radialGradient id="paper-shade">
        <stop stop-color="#C7947A" stop-opacity=".16"/>
        <stop offset="1" stop-color="#FBF8F0" stop-opacity="0"/>
      </radialGradient>
    """
    draw = ['<ellipse cx="1351" cy="430" rx="440" ry="292" fill="url(#paper-shade)"/>']

    # Receding roof, side wall and slit windows sit behind the front colonnade.
    width, depth = 514, 265
    draw += [
        outline(((257, 0, 505), (width + 19, -10, 400), (width + 19, depth + 10, 400),
                 (257, depth + 10, 505)), "url(#shade)", "#844033", 1.15),
        outline(((width, 0, 91), (width, depth, 91), (width, depth, 396), (width, 0, 396)),
                "url(#etch)", "#844033", 1.2),
    ]
    for z in (112, 119, 144, 209, 274, 339, 373, 383, 396):
        draw.append(line((width, 0, z), (width, depth, z), "#895346"))
    for y in (50, 131, 212):
        draw.append(outline(((width, y, 170), (width, y + 37, 170),
                             (width, y + 37, 318), (width, y, 318)), "#A26354"))
        draw.append(outline(((width, y + 5, 176), (width, y + 31, 176),
                             (width, y + 31, 312), (width, y + 5, 312)), "#72352D"))
        for z in (191, 222, 255, 287):
            draw.append(line((width, y + 5, z), (width, y + 31, z), "#D29E88", .75))

    # Rectilinear stairs with a lightly hatched tread and linework on each riser.
    for step in range(7):
        left, right = -26 + step*3, width + 29 - step*3
        front, z = -106 + step*13, 57 + step*9
        draw.append(rim(left, right, front, depth + 11, z))
        draw.append(plane(left, right, z - 7, z, front, "#FAF2E8"))
        draw.append(line((left, front, z - 1.7), (right, front, z - 1.7), "#A06958", .45))

    draw.append(plane(2, width - 4, 113, 372, 18, "url(#shade)"))
    draw.append(plane(2, width - 4, 327, 372, 18, "url(#etch)"))
    for doorway in (67, 183, 302, 418):
        draw.append(plane(doorway, doorway + 48, 115, 307, 18, "#DBC0AE"))
        draw.append(plane(doorway + 6, doorway + 43, 118, 286, 18, "url(#etch)"))
        for z in (130, 160, 189, 218, 247, 275, 296):
            draw.append(line((doorway + 6, 18, z), (doorway + 43, 18, z), "#9C5F4E", .48))

    # Tapered fluted shafts under square capitals.
    for x in (16, 134, 253, 372, 490):
        draw.append(outline(((x - 24, -1, 111), (x + 25, -1, 111), (x + 36, 31, 113),
                             (x - 8, 31, 113)), "url(#etch)", "#A86756", .67))
        for i, extent in enumerate((26, 23, 21)):
            draw.append(plane(x - extent, x + extent, 116 + 5*i, 121 + 5*i, -1, "#F1E5D6"))
        draw.append(outline(((x - 19, -2, 131), (x - 16, -2, 348),
                             (x + 16, -2, 348), (x + 19, -2, 131)), "#FBF8F0"))
        draw.append(outline(((x + 8, -1, 131), (x + 6, -1, 348),
                             (x + 16, -1, 348), (x + 19, -1, 131)), "url(#etch)"))
        for j in range(-4, 5):
            draw.append(line((x + j*3.3, -2, 135), (x + j*2.9, -2, 345), "#A55E4D", .49))
        for i, extent in enumerate((19, 21, 25, 28)):
            draw.append(plane(x - extent, x + extent, 348 + 5*i, 353 + 5*i, -2, "#F3E5D9"))

    draw.append(plane(-13, width + 13, 368, 400, -4, "#F3E4D5"))
    for z in (368, 373, 379, 392, 397, 400):
        draw.append(line((-13, -4, z), (width + 13, -4, z), "#8B493B", .86))
    for x in range(-5, width + 10, 11):
        draw.append(plane(x, x + 5, 380, 389, -4, "#F9EFE2"))

    draw.extend((
        outline(((-21, -6, 399), (257, -6, 508), (width + 21, -6, 399)), "#F5E7D9", "#7B4034", 1.7),
        outline(((-5, -6, 405), (257, -6, 499), (width + 5, -6, 405)), "#F9F1E6", "#8E3B2F"),
        outline(((20, -6, 410), (257, -6, 492), (width - 20, -6, 410)), "url(#shade)", "#9B5443"),
    ))
    for x in range(67, width - 60, 10):
        peak = 410 + (1 - abs(x - 257) / 237)*82
        draw.append(line((x, -6, 414), (x, -6, peak - 3), "#AB6957", .52))
    detail = [(257 + 26*cos(n*pi/30), -6, 446 + 17*sin(n*pi/30)) for n in range(60)]
    draw.append(outline(detail, "#F4E2D2", "#9B5443", .88))
    return hatch, "".join(draw)


def cover_svg(exposed: bool) -> str:
    """Return full-bleed 1600×900 SVG. The bottom and left are reserved for editable copy."""
    base = "#FBF8F0" if exposed else "#102544"
    defs, layers = _engraving() if exposed else _fibers()
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="900" viewBox="0 0 1600 900">'
        f'<defs>{defs}'
        '<linearGradient id="left-fade"><stop stop-color="#000"/><stop offset=".13" stop-color="#FFF"/></linearGradient>'
        '<linearGradient id="lower-fade" x1="0" x2="0" y1="0" y2="1"><stop offset=".87" stop-color="#FFF"/><stop offset="1" stop-color="#000"/></linearGradient>'
        '<mask id="art-left"><rect x="912" width="688" height="622" fill="url(#left-fade)"/></mask>'
        '<mask id="art-lower"><rect x="912" width="688" height="622" fill="url(#lower-fade)"/></mask>'
        '</defs>'
        f'<rect width="1600" height="900" fill="{base}"/>'
        f'<g mask="url(#art-left)"><g mask="url(#art-lower)">{layers}</g></g></svg>'
    )
