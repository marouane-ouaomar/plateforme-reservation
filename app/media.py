"""Illustrations SVG générées de façon déterministe (aucune image externe nécessaire).

Les fiches MongoDB référencent ces URL (/media/hotels/<id>/<n>.svg). En production,
elles seraient remplacées par de vraies photographies hébergées sur un stockage objet.
"""
import hashlib
import random

PALETTES = [
    dict(sky=("#F7D9B5", "#FBF1E3"), sun="#F2A65A", far="#D9A47C", near="#C98F66", wall="#C8734B", wall2="#A65A39", accent="#1F5E8C", accent2="#F3E2C3", ground="#D8B48A", green="#4F7A55"),
    dict(sky=("#BFD9E8", "#F6F1E6"), sun="#F6D26B", far="#8FA9B8", near="#78927F", wall="#EBDDC3", wall2="#CDB892", accent="#2C6E6B", accent2="#F7EEDC", ground="#D9C9A5", green="#4C7B58"),
    dict(sky=("#F4C9A0", "#FCEBD6"), sun="#E9824A", far="#C98F7A", near="#B5694F", wall="#E4B98A", wall2="#BF8A5C", accent="#8E3B2F", accent2="#F6E7CF", ground="#CFA67A", green="#5B7F4A"),
    dict(sky=("#CFE3EA", "#F8F4EA"), sun="#F4E3A1", far="#A9BDC4", near="#8FA58E", wall="#F1E8D8", wall2="#D8C6A6", accent="#2A5A8C", accent2="#FFFFFF", ground="#E0D2B4", green="#4F8059"),
    dict(sky=("#F2B997", "#F9E2C8"), sun="#E36F4C", far="#BE7F6B", near="#A5604B", wall="#D58B5D", wall2="#AE6A42", accent="#27595A", accent2="#F2DFC2", ground="#C99A6F", green="#56794C"),
    dict(sky=("#D7E2D2", "#F7F2E6"), sun="#F2CE72", far="#9DB19A", near="#7F9A7C", wall="#E8D6B7", wall2="#C7AD83", accent="#7A3E2B", accent2="#F7ECD6", ground="#DBC9A2", green="#46734F"),
]
SCENES = ["facade", "patio", "chambre", "piscine", "terrasse", "chambre"]
LEGENDES = {
    "facade": "Façade", "patio": "Patio", "chambre": "Chambre",
    "piscine": "Piscine", "terrasse": "Terrasse",
}
W, H = 800, 600


def _arch(x, yb, w, h, fill, extra=""):
    top = yb - h
    return (f'<path d="M{x:.0f},{yb:.0f} V{top + w * 0.55:.0f} Q{x:.0f},{top:.0f} {x + w / 2:.0f},{top:.0f} '
            f'Q{x + w:.0f},{top:.0f} {x + w:.0f},{top + w * 0.55:.0f} V{yb:.0f} Z" fill="{fill}" {extra}/>')


def _palm(x, yb, h, color, trunk="#6B4A32"):
    top_y = yb - h
    fronds = []
    for a, ln in ((-160, 70), (-130, 85), (-100, 70), (-60, 85), (-30, 90), (0, 70), (-190, 60)):
        import math
        ex = x + ln * math.cos(math.radians(a)); ey = top_y + ln * 0.55 * math.sin(math.radians(a)) + 38
        cx = x + ln * 0.5 * math.cos(math.radians(a)); cy = top_y - 24 + ln * 0.2 * math.sin(math.radians(a))
        fronds.append(f'<path d="M{x},{top_y} Q{cx:.0f},{cy:.0f} {ex:.0f},{ey:.0f}" stroke="{color}" stroke-width="7" fill="none" stroke-linecap="round"/>')
    return (f'<path d="M{x},{yb} Q{x + 10},{yb - h / 2} {x},{top_y}" stroke="{trunk}" stroke-width="9" fill="none" stroke-linecap="round"/>' + "".join(fronds))


def _sky(p, uid):
    return (f'<defs><linearGradient id="s{uid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p["sky"][0]}"/>'
            f'<stop offset="1" stop-color="{p["sky"][1]}"/></linearGradient></defs><rect width="{W}" height="{H}" fill="url(#s{uid})"/>')


def _hills(p, r, y):
    pts = " ".join(f"{x},{y - r.randint(20, 90)}" for x in range(-40, W + 120, 120))
    near = " ".join(f"{x},{y + 20 - r.randint(0, 45)}" for x in range(-40, W + 120, 90))
    return (f'<polygon points="-40,{y + 60} {pts} {W + 80},{y + 60}" fill="{p["far"]}"/>'
            f'<polygon points="-40,{H} -40,{y + 40} {near} {W + 80},{y + 40} {W + 80},{H}" fill="{p["near"]}"/>')


def _facade(p, r, uid):
    x0 = r.randint(110, 170); x1 = W - r.randint(110, 170); top = r.randint(215, 260); base = 510
    s = [_sky(p, uid), f'<circle cx="{r.randint(110, 690)}" cy="{r.randint(90, 150)}" r="44" fill="{p["sun"]}" opacity=".9"/>', _hills(p, r, 400)]
    s.append(f'<rect x="{x0}" y="{top}" width="{x1 - x0}" height="{base - top}" fill="{p["wall"]}"/>')
    s.append(f'<rect x="{x0}" y="{top + 150}" width="{x1 - x0}" height="12" fill="{p["accent"]}"/>')
    for cx in range(x0, x1 - 20, 38):
        s.append(f'<rect x="{cx + 4}" y="{top - 16}" width="22" height="16" fill="{p["wall"]}"/>')
    s.append(f'<rect x="{x0}" y="{base - 22}" width="{x1 - x0}" height="22" fill="{p["wall2"]}"/>')
    dw = 90; dx = (x0 + x1) / 2 - dw / 2
    s.append(_arch(dx - 12, base, dw + 24, 190, p["accent2"]))
    s.append(_arch(dx, base, dw, 170, p["accent"]))
    s.append(f'<rect x="{dx + dw / 2 - 2}" y="{base - 150}" width="4" height="150" fill="{p["wall2"]}" opacity=".5"/>')
    n = max(2, (x1 - x0 - 200) // 120)
    for side in (x0 + 40, x1 - 40 - 52):
        for row in (top + 40, top + 190):
            if row + 70 < base - 30:
                s.append(_arch(side, row + 70, 52, 70, p["wall2"]))
                s.append(_arch(side + 8, row + 66, 36, 56, p["accent"], 'opacity=".85"'))
    s.append(f'<rect y="{base}" width="{W}" height="{H - base}" fill="{p["ground"]}"/>')
    s.append(_palm(x0 - 40, base, 190, p["green"])); s.append(_palm(x1 + 55, base, 150, p["green"]))
    return "".join(s)


def _patio(p, r, uid):
    s = [f'<rect width="{W}" height="{H}" fill="{p["wall"]}"/>']
    s.append(f'<defs><pattern id="z{uid}" width="40" height="40" patternUnits="userSpaceOnUse"><rect width="40" height="40" fill="{p["accent2"]}"/>'
             f'<rect width="20" height="20" fill="{p["accent"]}" opacity=".85"/><rect x="20" y="20" width="20" height="20" fill="{p["accent"]}" opacity=".85"/></pattern></defs>')
    s.append(f'<rect y="60" width="{W}" height="12" fill="{p["accent"]}"/><rect y="0" width="{W}" height="60" fill="{p["wall2"]}"/>')
    for i, x in enumerate((70, 300, 530)):
        s.append(_arch(x - 14, 420, 214, 330, p["accent2"]))
        s.append(_arch(x, 420, 186, 300, p["wall2"]))
        s.append(_arch(x + 22, 420, 142, 240, p["accent"] if i == 1 else "#2b2b2b", 'opacity=".9"'))
    s.append(f'<polygon points="0,420 {W},420 {W + 160},{H} -160,{H}" fill="url(#z{uid})"/>')
    s.append(f'<ellipse cx="400" cy="505" rx="170" ry="40" fill="{p["accent2"]}"/><ellipse cx="400" cy="500" rx="150" ry="32" fill="{p["accent"]}"/>'
             f'<ellipse cx="400" cy="498" rx="128" ry="24" fill="#8FC3D6" opacity=".75"/><rect x="394" y="430" width="12" height="70" fill="{p["accent2"]}"/>'
             f'<path d="M400,430 Q350,400 330,470 M400,430 Q450,400 470,470" stroke="#BFE3EE" stroke-width="4" fill="none" opacity=".9"/>')
    for x in (60, 700):
        s.append(f'<path d="M{x - 24},470 h48 l-8,60 h-32 z" fill="{p["wall2"]}"/>')
        s.append(f'<ellipse cx="{x}" cy="440" rx="38" ry="30" fill="{p["green"]}"/><ellipse cx="{x - 18}" cy="425" rx="24" ry="22" fill="{p["green"]}" opacity=".8"/>')
    return "".join(s)


def _chambre(p, r, uid):
    s = [f'<rect width="{W}" height="{H}" fill="{p["accent2"]}"/>']
    s.append(f'<rect y="430" width="{W}" height="{H - 430}" fill="{p["ground"]}"/><rect y="424" width="{W}" height="8" fill="{p["wall2"]}"/>')
    s.append(_sky(p, uid + "w").replace(f'width="{W}" height="{H}"', 'x="540" y="110" width="190" height="320"').replace('<rect ', '<rect clip-path="inset(0 round 90px 90px 0 0)" ', 1))
    s.append(f'<rect x="533" y="104" width="204" height="12" rx="6" fill="{p["wall2"]}"/>')
    s.append(_arch(520, 430, 230, 330, "none", f'stroke="{p["wall2"]}" stroke-width="14"'))
    s.append(_arch(160, 400, 380, 270, p["wall2"]))
    s.append(f'<rect x="150" y="360" width="400" height="90" rx="14" fill="{p["accent2"]}"/>')
    s.append(f'<rect x="150" y="395" width="400" height="60" rx="10" fill="{p["accent"]}"/>')
    s.append(f'<rect x="150" y="440" width="400" height="26" rx="6" fill="{p["wall"]}"/>')
    for x in (185, 305):
        s.append(f'<rect x="{x}" y="338" width="100" height="46" rx="16" fill="#FFFFFF" opacity=".95"/>')
    s.append(f'<rect x="580" y="400" width="84" height="64" rx="6" fill="{p["wall"]}"/><rect x="592" y="414" width="60" height="6" fill="{p["wall2"]}"/>')
    s.append(f'<circle cx="622" cy="365" r="46" fill="#FFE9B0" opacity=".45"/><path d="M606,400 l8,-34 h16 l8,34 z" fill="{p["accent2"]}"/><rect x="620" y="400" width="4" height="12" fill="{p["wall2"]}"/>')
    s.append(f'<ellipse cx="330" cy="520" rx="240" ry="38" fill="{p["accent"]}" opacity=".35"/>')
    s.append(f'<rect x="60" y="170" width="70" height="90" rx="4" fill="{p["accent2"]}" stroke="{p["wall2"]}" stroke-width="8"/><circle cx="95" cy="215" r="18" fill="{p["accent"]}" opacity=".8"/>')
    return "".join(s)


def _piscine(p, r, uid):
    s = [_sky(p, uid), _hills(p, r, 300)]
    s.append(f'<rect x="0" y="250" width="{W}" height="160" fill="{p["wall"]}"/><rect y="250" width="{W}" height="10" fill="{p["accent"]}"/>')
    for x in range(40, W - 60, 130):
        s.append(_arch(x, 410, 64, 110, p["accent2"])); s.append(_arch(x + 10, 408, 44, 92, p["wall2"]))
    s.append(f'<rect y="410" width="{W}" height="{H - 410}" fill="{p["accent2"]}"/>')
    s.append(f'<defs><linearGradient id="w{uid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7FD0DE"/><stop offset="1" stop-color="#2E92B5"/></linearGradient></defs>')
    s.append(f'<polygon points="130,450 670,450 760,580 40,580" fill="{p["wall2"]}"/>')
    s.append(f'<polygon points="150,456 650,456 725,570 75,570" fill="url(#w{uid})"/>')
    for i in range(5):
        y = 470 + i * 20
        s.append(f'<path d="M{150 + i * 12},{y} q40,-6 80,0 t80,0 t80,0 t80,0" stroke="#FFFFFF" stroke-width="3" fill="none" opacity=".45"/>')
    for x in (40, 700):
        s.append(f'<rect x="{x}" y="470" width="70" height="14" rx="5" fill="{p["accent"]}" transform="rotate(-14 {x} 477)"/>')
    s.append(_palm(80, 430, 210, p["green"])); s.append(_palm(730, 430, 170, p["green"]))
    return "".join(s)


def _skyline(p, r, uid, w=W, h=H, horizon=380):
    s = [_sky(p, uid), f'<circle cx="{r.randint(int(w * .2), int(w * .8))}" cy="{horizon - 70}" r="{int(w * .075)}" fill="{p["sun"]}"/>', _hills(p, r, horizon - 10)]
    x = -20
    while x < w:
        bw = r.randint(60, 120); bh = r.randint(50, 110)
        s.append(f'<rect x="{x}" y="{horizon - bh + 30}" width="{bw}" height="{bh + 120}" fill="{p["wall"]}"/>')
        if r.random() < .5:
            s.append(f'<path d="M{x + bw * .15},{horizon - bh + 30} a{bw * .35},{bw * .35} 0 0 1 {bw * .7},0z" fill="{p["accent"]}"/>')
        x += bw - 6
    for mx in (int(w * .18), int(w * .66)):
        s.append(f'<rect x="{mx}" y="{horizon - 150}" width="34" height="190" fill="{p["wall2"]}"/><rect x="{mx - 4}" y="{horizon - 160}" width="42" height="12" fill="{p["accent"]}"/>'
                 f'<rect x="{mx + 8}" y="{horizon - 180}" width="18" height="22" fill="{p["wall2"]}"/><circle cx="{mx + 17}" cy="{horizon - 186}" r="5" fill="{p["sun"]}"/>')
    s.append(f'<rect y="{horizon + 100}" width="{w}" height="{h - horizon - 100}" fill="{p["wall2"]}"/>')
    return "".join(s)


def _terrasse(p, r, uid):
    base = _skyline(p, r, uid, horizon=330)
    s = [base, f'<rect y="450" width="{W}" height="{H - 450}" fill="{p["ground"]}"/><rect y="444" width="{W}" height="10" fill="{p["accent"]}"/>']
    s.append(f'<ellipse cx="400" cy="520" rx="110" ry="22" fill="{p["accent2"]}"/><rect x="394" y="470" width="12" height="52" fill="{p["wall2"]}"/>')
    for x in (250, 480):
        s.append(f'<rect x="{x}" y="490" width="70" height="14" rx="5" fill="{p["accent"]}"/><rect x="{x + 8}" y="504" width="6" height="40" fill="{p["wall2"]}"/><rect x="{x + 56}" y="504" width="6" height="40" fill="{p["wall2"]}"/>')
    s.append(f'<circle cx="400" cy="452" r="34" fill="#FFD98A" opacity=".5"/><path d="M386,470 l6,-24 h16 l6,24 z" fill="{p["accent"]}"/>')
    s.append(_palm(90, 520, 220, p["green"]))
    return s[0] + "".join(s[1:])


_SCENE_FN = {"facade": _facade, "patio": _patio, "chambre": _chambre, "piscine": _piscine, "terrasse": _terrasse}


def scene_pour(hotel_id: int, n: int) -> str:
    return SCENES[n % len(SCENES)]


def legende(hotel_id: int, n: int) -> str:
    return LEGENDES[scene_pour(hotel_id, n)]


def photo_svg(hotel_id: int, n: int) -> str:
    seed = int(hashlib.sha1(f"{hotel_id}-{n}".encode()).hexdigest()[:8], 16)
    r = random.Random(seed)
    palette = PALETTES[hotel_id % len(PALETTES)]
    uid = f"{hotel_id}x{n}"
    corps = _SCENE_FN[scene_pour(hotel_id, n)](palette, r, uid)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'role="img" preserveAspectRatio="xMidYMid slice">{corps}</svg>')


def hero_svg() -> str:
    r = random.Random(7)
    w, h = 1600, 900
    p = PALETTES[0] | dict(sky=("#F3B98C", "#FBE8D0"), sun="#E5703F")
    corps = _skyline(p, r, "hero", w=w, h=h, horizon=560)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'preserveAspectRatio="xMidYMid slice" aria-hidden="true">{corps.replace(f"width=\"{W}\" height=\"{H}\"", f"width=\"{w}\" height=\"{h}\"")}</svg>')
