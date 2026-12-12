#!/usr/bin/env python3
"""
Render Raigen's (@raigenlabs) profile README cards as animated SVGs into cards/.
Generates dual-theme cards:
- Light theme: warm paper-and-ink aesthetic (#f3f3f1 background, #111111 ink)
- Dark theme: sleek obsidian/slate aesthetic (#0d1117 background, #f0f6fc typography)
- Brand typography: Fraunces (Light 300 & SemiBold 600), Inter (Regular 400 & Bold 700),
  and Geist Mono for code/telemetry
- Auto-populates the 3 recent project cards and updates README.md links to stay in sync.
"""
import base64
import datetime
import json
import os
import re
import xml.etree.ElementTree as ET
from html import escape

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
DATA = os.path.join(ROOT, "data", "contributions.json")
OUT = os.path.join(ROOT, "cards")
FONTS = os.path.join(ROOT, "fonts")
PORTRAIT = os.path.join(ROOT, "raigen-ascii.svg")
README_PATH = os.path.join(ROOT, "README.md")

# ---- THEME PALETTES ---------------------------------------------------------
THEMES = {
    "light": {
        "bg": "#f3f3f1",
        "bg_deep": "#e2e2de",
        "ink": "#111111",
        "ink_soft": "#3a3a3c",
        "muted": "#6e6e73",
        "rule": "#dcdcd7",
        "frame": "#dcdcd7",
        "tech": "#2f55ff",
        "oss": "#10b981",
        "agent": "#8b5cf6",
        "studio": "#ef3b2d",
        "heatmap_shades": ["#e2e2de", "#c8d3ff", "#94a8ff", "#6280ff", "#2f55ff", "#1a3be0"],
        "activity_bar_default": "#111111",
        "activity_bar_partial": "#c9c9c4",
    },
    "dark": {
        "bg": "#0d1117",
        "bg_deep": "#161b22",
        "ink": "#f0f6fc",
        "ink_soft": "#c9d1d9",
        "muted": "#8b949e",
        "rule": "#30363d",
        "frame": "#30363d",
        "tech": "#58a6ff",
        "oss": "#3fb950",
        "agent": "#bc8cff",
        "studio": "#ff7b72",
        "heatmap_shades": ["#161b22", "#0e366e", "#1158b0", "#1f6feb", "#58a6ff", "#79c0ff"],
        "activity_bar_default": "#30363d",
        "activity_bar_partial": "#21262d",
    },
}

W = 880  # standard GitHub README column width at 100%

# ---- TYPOGRAPHY SETUP -------------------------------------------------------
SERIF = "'Fraunces', Georgia, serif"
SANS = "'Inter', system-ui, -apple-system, sans-serif"
MONO = "'Geist Mono', ui-monospace, SFMono-Regular, Menlo, monospace"

FONT_FILES = {
    "fraunces-light": ("Fraunces", "normal", 300, "Fraunces-Light.ttf"),
    "fraunces-semi": ("Fraunces", "normal", 600, "Fraunces-SemiBold.ttf"),
    "fraunces-semi-italic": ("Fraunces", "italic", 600, "Fraunces-SemiBold.ttf"),
    "inter-reg": ("Inter", "normal", 400, "Inter-Regular.ttf"),
    "inter-bold": ("Inter", "normal", 700, "Inter-Bold.ttf"),
    "mono": ("Geist Mono", "normal", 400, "geistmono-400.woff"),
}

BASE_CSS = """
@keyframes rise{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}
@keyframes fade{from{opacity:0}to{opacity:1}}
@keyframes grow{from{transform:scaleY(0)}to{transform:scaleY(1)}}
@keyframes pop{0%{opacity:0;transform:scale(.3)}70%{opacity:1;transform:scale(1.15)}100%{opacity:1;transform:none}}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.25}}
@keyframes nudge{0%,100%{transform:none}50%{transform:translateX(4px)}}
@keyframes nudgeup{0%,100%{transform:none}50%{transform:translate(3px,-3px)}}
.r{opacity:0;animation:rise .8s cubic-bezier(.2,.7,.2,1) both;transform-box:fill-box}
.f{opacity:0;animation:fade .9s ease-out both}
.g{transform-box:fill-box;transform-origin:bottom;transform:scaleY(0);animation:grow .8s cubic-bezier(.2,.7,.2,1) both}
.p{opacity:0;transform-box:fill-box;transform-origin:center;animation:pop .4s ease-out both}
.live{animation:pulse 1.6s ease-in-out infinite}
.n{transform-box:fill-box;animation:nudge 1.8s ease-in-out infinite}
.nu{transform-box:fill-box;animation:nudgeup 1.8s ease-in-out infinite}
@media (prefers-reduced-motion: reduce){.r,.f,.g,.p,.live,.n,.nu{animation:none!important;opacity:1!important;transform:none!important}}
"""


def font_face(keys):
    out = []
    seen = set()
    for k in keys:
        if k in ("serif", "fraunces"):
            subkeys = ["fraunces-light", "fraunces-semi", "fraunces-semi-italic"]
        elif k in ("serif-i",):
            subkeys = ["fraunces-semi-italic"]
        elif k in ("sans", "inter"):
            subkeys = ["inter-reg"]
        elif k in ("sans-b", "inter-bold"):
            subkeys = ["inter-bold"]
        else:
            subkeys = [k]

        for sk in subkeys:
            if sk not in FONT_FILES:
                continue
            fam, style, weight, fn = FONT_FILES[sk]
            combo = (fam, style, weight)
            if combo in seen:
                continue
            seen.add(combo)
            font_path = os.path.join(FONTS, fn)
            if os.path.exists(font_path):
                with open(font_path, "rb") as ff:
                    raw = ff.read()
                b64 = base64.b64encode(raw).decode("ascii")
                fmt = "woff" if fn.endswith(".woff") else "truetype"
                mime = "font/woff" if fn.endswith(".woff") else "font/ttf"
                out.append(
                    f"@font-face{{font-family:'{fam}';font-style:{style};font-weight:{weight};"
                    f"src:url(data:{mime};base64,{b64}) format('{fmt}')}}"
                )
    return "".join(out)


GAP = 12
BOTTOM = 12


def svg(w, h, body, fonts, label, extra_css="", left=0, right=0, bottom=BOTTOM):
    if left:
        body = f'<g transform="translate({left:.3f} 0)">{body}</g>'
    w, h = w + left + right, h + bottom
    css = font_face(fonts) + BASE_CSS + extra_css
    if os.environ.get("STATIC"):
        css += ".r,.f,.g,.p,.live,.n,.nu{animation:none!important;opacity:1!important;transform:none!important}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.3f}" height="{h}" viewBox="0 0 {w:.3f} {h}" '
        f'role="img" aria-label="{escape(label)}"><title>{escape(label)}</title>'
        f"<style>{css}</style>{body}</svg>"
    )


def write(name, content):
    ET.fromstring(content)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"wrote cards/{name} ({len(content) // 1024} KB)")


def d(s):
    return f'style="animation-delay:{s:.2f}s"'


def wrap(text, n, max_lines=None):
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > n:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        lines.append(line)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        if len(last) > n - 3:
            last = last[: max(0, n - 3)].rstrip()
        lines[-1] = last.rstrip(".,;: ") + "..."
    return lines


def text_lines(x, y, lines, lh, attrs):
    return "".join(
        f'<text x="{x}" y="{y + i * lh}" {attrs}>{escape(l)}</text>' for i, l in enumerate(lines)
    )


# ---- 1 · Hero Card ----------------------------------------------------------
def hero(theme_name):
    t = THEMES[theme_name]
    h = 432
    portrait_svg = ""
    if os.path.exists(PORTRAIT):
        with open(PORTRAIT, encoding="utf-8") as pf:
            src = pf.read()
        rows = re.findall(r'<text xml:space="preserve"[^>]*\by="([\d.]+)"[^>]*>(.*?)</text>', src, re.S)
        fs_match = re.search(r'<text xml:space="preserve"[^>]*font-size="([\d.]+)"', src)
        p_fs = fs_match.group(1) if fs_match else "11.0"

        def _adapt_color(m):
            hex_c = m.group(1)
            r, g, b = int(hex_c[0:2], 16), int(hex_c[2:4], 16), int(hex_c[4:6], 16)
            if theme_name == "light":
                # Deepen midtones and cap bright whites so colored ASCII stays high-contrast on #f3f3f1
                r = int(((r / 255.0) ** 1.45) * 215)
                g = int(((g / 255.0) ** 1.45) * 215)
                b = int(((b / 255.0) ** 1.45) * 215)
            return f'fill="#{r:02x}{g:02x}{b:02x}"'

        portrait = []
        for i, (y, txt) in enumerate(rows):
            colored_txt = re.sub(r'fill="#([0-9a-fA-F]{6})"', _adapt_color, txt)
            portrait.append(
                f'<text class="f" style="animation-delay:{0.20 + i * 0.012:.3f}s;animation-duration:.35s" '
                f'xml:space="preserve" x="20" y="{y}" fill="{t["ink"]}" font-weight="700" font-size="{p_fs}" '
                f'textLength="800" lengthAdjust="spacing">{colored_txt}</text>'
            )
        s = 0.40
        portrait_svg = f"""
<g transform="translate(524 44) scale({s}) translate(-20 -37)" font-family="{MONO}">
  {''.join(portrait)}
</g>
"""
    border = (
        f'<rect x="0.5" y="0.5" width="{W-1}" height="{h-1}" rx="14" fill="none" stroke="{t["frame"]}" stroke-width="1"/>'
        if theme_name == "dark"
        else ""
    )
    body = f"""
<defs>
  <linearGradient id="shine_{theme_name}" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="600" y2="0">
    <stop offset="0" stop-color="{t['ink']}"/><stop offset=".42" stop-color="{t['ink']}"/>
    <stop offset=".5" stop-color="{t['tech']}"/><stop offset=".58" stop-color="{t['ink']}"/>
    <stop offset="1" stop-color="{t['ink']}"/>
    <animateTransform attributeName="gradientTransform" type="translate" values="-600 0;600 0;600 0"
      keyTimes="0;.45;1" dur="7s" begin="1.6s" repeatCount="indefinite"/>
  </linearGradient>
</defs>
<rect width="{W}" height="{h}" rx="14" fill="{t['bg']}"/>
{border}
<g class="f" {d(0)}>
  <rect class="live" x="48" y="49" width="8" height="8" rx="2" fill="{t['tech']}"/>
  <text x="66" y="57" font-family="{MONO}" font-size="12" letter-spacing="1" fill="{t['muted']}">WEB DESIGNER &amp; ENGINEER &#8226; @RAIGENLABS</text>
</g>
<text class="r" {d(0.15)} x="44" y="160" font-family="{SERIF}" font-weight="300" font-size="78" letter-spacing="-1.8" fill="{t['ink']}">Raghvendra</text>
<text class="r" {d(0.30)} x="44" y="236" font-family="{SERIF}" font-weight="600" font-style="italic" font-size="78" letter-spacing="-1.8" fill="url(#shine_{theme_name})">Sahu</text>
<text class="r" {d(0.42)} x="252" y="236" font-family="{SERIF}" font-weight="300" font-style="italic" font-size="26" fill="{t['muted']}">aka <tspan font-weight="600" fill="{t['tech']}">Raigen</tspan></text>
<g class="r" {d(0.55)}>
  {text_lines(48, 314, ["Conversion-focused web designer & engineer,", "building modern web apps and AI products."], 27, f'font-family="{SANS}" font-weight="400" font-size="18" fill="{t["ink_soft"]}"')}
</g>
<g class="f" {d(0.8)}>
  <text x="48" y="396" font-family="{MONO}" font-size="13" fill="{t['ink']}">raigen.runs-on.dev</text>
  <text class="nu" x="200" y="396" font-family="{MONO}" font-size="13" fill="{t['tech']}">&#8599;</text>
</g>
{portrait_svg}
"""
    write(
        f"hero-{theme_name}.svg",
        svg(
            W,
            h,
            body,
            ["serif", "serif-i", "sans", "mono"],
            f"Raghvendra Sahu aka Raigen. Web Designer and Engineer. ({theme_name})",
        ),
    )


# ---- 2 · Activity Card (Monthly contributions + streaks) ---------------------
def activity(data, theme_name):
    t = THEMES[theme_name]
    h = 340
    monthly = data["monthly"][-12:]
    best = max(monthly[:-1] or monthly, key=lambda m: m["total"])
    top = max(1, best["total"])
    x0, x1, base, maxh, gap = 40, 600, 292, 140, 10
    bw = (x1 - x0 - gap * (len(monthly) - 1)) / len(monthly)
    bars = []
    for i, m in enumerate(monthly):
        partial = i == len(monthly) - 1
        is_best = m is best
        bh = max(4, round(m["total"] / top * maxh))
        x = x0 + i * (bw + gap)
        fill = t["tech"] if is_best else (t["activity_bar_partial"] if partial else t["activity_bar_default"])
        mo = datetime.date.fromisoformat(m["month"] + "-01").strftime("%b")
        delay = 2.1 + i * 0.05
        val_fill = t["tech"] if is_best else t["muted"]
        bars.append(
            f'<rect class="g" style="animation-delay:{delay:.2f}s" x="{x:.1f}" y="{base - bh}" '
            f'width="{bw:.1f}" height="{bh}" rx="3" fill="{fill}"/>'
            f'<text class="f" style="animation-delay:{delay + 0.3:.2f}s" x="{x + bw / 2:.1f}" '
            f'y="{base - bh - 7}" text-anchor="middle" font-family="{MONO}" font-size="10.5" fill="{val_fill}">{m["total"]}</text>'
            f'<text x="{x + bw / 2:.1f}" y="{base + 18}" text-anchor="middle" font-family="{MONO}" font-size="11" fill="{t["muted"]}">{mo}</text>'
        )
    cs, ls = data["current_streak"]["length"], data["longest_streak"]["length"]
    streak_note = "current streak & all-time record" if cs >= ls and cs > 0 else f"current streak, longest {ls}"
    total_days = len(data["days"])
    stats = [
        (f'{cs} <tspan font-style="italic">days</tspan>', streak_note),
        (f'{data["active_days"]}<tspan fill="{t["muted"]}"> / {total_days}</tspan>', "days with active commits"),
        (f'{data["best_day"]["count"]}', "commits on busiest day"),
    ]
    side = []
    for i, (big, small) in enumerate(stats):
        y = 104 + i * 92
        side.append(
            f'<g class="r" {d(2.6 + i * 0.15)}>'
            f'<text x="650" y="{y}" font-family="{SERIF}" font-weight="600" font-size="40" fill="{t["ink"]}">{big}</text>'
            f'<text x="650" y="{y + 24}" font-family="{SANS}" font-weight="400" font-size="13" fill="{t["muted"]}">{escape(small)}</text></g>'
        )
        if i < 2:
            side.append(f'<rect class="f" {d(2.6)} x="650" y="{y + 44}" width="190" height="1" fill="{t["rule"]}"/>')
    border = (
        f'<rect x="0.5" y="0.5" width="{W-1}" height="{h-1}" rx="14" fill="none" stroke="{t["frame"]}" stroke-width="1"/>'
        if theme_name == "dark"
        else ""
    )
    body = f"""
<rect width="{W}" height="{h}" rx="14" fill="{t['bg']}"/>
{border}
<text class="f" {d(1.9)} x="40" y="58" font-family="{MONO}" font-size="12" letter-spacing="1" fill="{t['muted']}">THE LAST 12 MONTHS ON GITHUB</text>
<text class="r" {d(2.0)} x="38" y="114" font-family="{SERIF}" font-weight="300" font-size="52" fill="{t['ink']}">{data["total_contributions"]:,} <tspan font-weight="600" font-style="italic">contributions</tspan></text>
{''.join(bars)}
{''.join(side)}
"""
    write(
        f"activity-{theme_name}.svg",
        svg(
            W,
            h,
            body,
            ["serif", "serif-i", "sans", "mono"],
            f'{data["total_contributions"]:,} contributions in the last year, {cs}-day streak ({theme_name})',
        ),
    )


# ---- 3 · Blue Contribution Heatmap ------------------------------------------
def level_for(c):
    return 0 if c == 0 else 1 if c <= 3 else 2 if c <= 7 else 3 if c <= 14 else 4 if c <= 25 else 5


def heatmap(data, theme_name):
    t = THEMES[theme_name]
    shades = t["heatmap_shades"]
    days = data["days"]
    first = datetime.date.fromisoformat(days[0]["date"])
    lead = (first.weekday() + 1) % 7
    cell, step, gx, gy = 12, 15, 44, 96
    cells, months, seen = [], [], set()
    for i, day in enumerate(days):
        k = i + lead
        col, row = divmod(k, 7)
        date = datetime.date.fromisoformat(day["date"])
        if date.day <= 7 and (date.year, date.month) not in seen and row == 0:
            seen.add((date.year, date.month))
            months.append((col, date.strftime("%b")))
        c = day["count"]
        delay = 1.0 + col * 0.03 + row * 0.02
        cells.append(
            f'<rect class="p" style="animation-delay:{delay:.2f}s" x="{gx + col * step}" y="{gy + row * step}" '
            f'width="{cell}" height="{cell}" rx="3" fill="{shades[level_for(c)]}">'
            f'<title>{day["date"]}: {c} contribution{"s" if c != 1 else ""}</title></rect>'
        )
    ncols = (len(days) + lead + 6) // 7
    right = gx + ncols * step - 3
    labels = "".join(
        f'<text x="{gx + col * step}" y="{gy + 7 * step + 16}" font-family="{MONO}" font-size="11" fill="{t["muted"]}">{m}</text>'
        for col, m in months
        if col < ncols - 12
    )
    legend_x = right - len(shades) * 14
    legend = "".join(
        f'<rect x="{legend_x + i * 14}" y="{gy + 7 * step + 6}" width="11" height="11" rx="2.5" fill="{c}"/>'
        for i, c in enumerate(shades)
    )
    h = gy + 7 * step + 44
    border = (
        f'<rect x="0.5" y="0.5" width="{W-1}" height="{h-1}" rx="14" fill="none" stroke="{t["frame"]}" stroke-width="1"/>'
        if theme_name == "dark"
        else ""
    )
    body = f"""
<rect width="{W}" height="{h}" rx="14" fill="{t['bg']}"/>
{border}
<text class="r" {d(0.8)} x="42" y="62" font-family="{SERIF}" font-weight="300" font-size="34" fill="{t['ink']}">Shaping future <tspan font-weight="600" font-style="italic" fill="{t['tech']}">through creative code</tspan></text>
<text class="f" {d(0.8)} x="{right}" y="60" text-anchor="end" font-family="{MONO}" font-size="12" letter-spacing="1" fill="{t['muted']}">REFRESHED DAILY</text>
{''.join(cells)}
<g class="f" {d(2.4)}>{labels}
<text x="{legend_x - 8}" y="{gy + 7 * step + 16}" text-anchor="end" font-family="{MONO}" font-size="11" fill="{t['muted']}">less</text>
{legend}
<text x="{legend_x + len(shades) * 14 + 2}" y="{gy + 7 * step + 16}" font-family="{MONO}" font-size="11" fill="{t['muted']}">more</text></g>
"""
    write(
        f"heatmap-{theme_name}.svg",
        svg(
            W,
            h,
            body,
            ["serif", "serif-i", "mono"],
            f'Shaping future through creative code: {data["total_contributions"]:,} contributions ({theme_name})',
        ),
    )


# ---- 4 · Recent Repo Cards & Section Title ----------------------------------
REPO_W, REPO_H = 880 / 3 - 8, 176


def repo_card(i, repo, theme_name):
    t = THEMES[theme_name]
    name = repo["name"]
    desc = repo["description"]
    lang = repo.get("language") or "Code"
    stars = int(repo.get("stars") or 0)
    delay = 3.2 + i * 0.12
    star_str = f"{stars/1000:.1f}k" if stars >= 1000 else str(stars)
    meta = f"{lang}  ·  ★ {star_str}"

    # Editorial Fraunces font for project name (no square dot prefix)
    title_size = 24 if len(name) <= 15 else (20 if len(name) <= 20 else 17)
    desc_lines = wrap(desc, 32, max_lines=3)

    border = (
        f'<rect x="0.5" y="0.5" width="{REPO_W-1}" height="{REPO_H-1}" rx="14" fill="none" stroke="{t["frame"]}" stroke-width="1"/>'
        if theme_name == "dark"
        else ""
    )
    body = f"""
<rect width="{REPO_W}" height="{REPO_H}" rx="14" fill="{t['bg']}"/>
{border}
<g class="r" {d(delay)}>
  <text x="24" y="42" font-family="{SERIF}" font-weight="600" font-size="{title_size}" letter-spacing="-0.4" fill="{t['ink']}">{escape(name)}</text>
  {text_lines(24, 74, desc_lines, 21, f'font-family="{SANS}" font-weight="400" font-size="14" fill="{t["ink_soft"]}"')}
  <text x="24" y="{REPO_H - 22}" font-family="{MONO}" font-size="12" fill="{t['muted']}">{escape(meta)}</text>
  <text class="nu" x="{REPO_W - 24}" y="{REPO_H - 22}" text-anchor="end" font-family="{MONO}" font-size="12" fill="{t['tech']}">&#8599;</text>
</g>
"""
    write(
        f"repo-{i + 1}-{theme_name}.svg",
        svg(
            REPO_W,
            REPO_H,
            body,
            ["serif", "serif-i", "sans", "mono"],
            f"{name}: {desc} ({theme_name})",
            left=4 * i,
            right=8 - 4 * i,
        ),
    )


def section_title(text, italic, theme_name):
    fg = "#e6edf3" if theme_name == "dark" else "#111111"
    body = (
        f'<text class="r" {d(3.0)} x="2" y="46" font-family="{SERIF}" font-weight="300" font-size="34" fill="{fg}">{escape(text)} '
        f'<tspan font-weight="600" font-style="italic">{escape(italic)}</tspan></text>'
    )
    write(f"title-coding-{theme_name}.svg", svg(W, 64, body, ["serif", "serif-i"], f"{text} {italic}", bottom=0))


# ---- 5 · Bottom Link UI Pills -----------------------------------------------
LINKS = [
    ("portfolio", "Portfolio", "raigen.runs-on.dev"),
    ("x", "X", "@raigenlabs"),
    ("instagram", "Instagram", "@buildwithraghav1"),
]

PLATFORM_ICONS = {
    "portfolio": (
        '<circle cx="8" cy="8" r="6.2" fill="none" stroke="{col}" stroke-width="1.4"/>'
        '<ellipse cx="8" cy="8" rx="2.8" ry="6.2" fill="none" stroke="{col}" stroke-width="1.2"/>'
        '<line x1="1.8" y1="8" x2="14.2" y2="8" stroke="{col}" stroke-width="1.2"/>'
    ),
    "x": (
        '<path d="M2.6 2.2h2.2l3.6 4.9 4.2-4.9h1.3L9.1 7.8l5.1 6.9h-2.2L8.1 9.4l-4.6 5.3H2.2l5.2-6L2.6 2.2z" '
        'fill="{col}"/>'
    ),
    "instagram": (
        '<rect x="2" y="2" width="12" height="12" rx="3.4" fill="none" stroke="{col}" stroke-width="1.4"/>'
        '<circle cx="8" cy="8" r="2.8" fill="none" stroke="{col}" stroke-width="1.4"/>'
        '<circle cx="11.6" cy="4.4" r="0.8" fill="{col}"/>'
    ),
}


def link_pill(slug, label, handle, idx, theme_name, total=3):
    t = THEMES[theme_name]
    w, h = 480, 46
    delay = 3.6 + idx * 0.08
    border_col = t["frame"]
    icon_svg = PLATFORM_ICONS[slug].format(col=t["ink_soft"])
    ext_icon = (
        f'<path d="M9.5 2.5h4v4M13.5 2.5l-5.8 5.8M11.5 8.5v3.5a1.5 1.5 0 0 1-1.5 1.5h-6A1.5 1.5 0 0 1 2.5 12V6'
        f'A1.5 1.5 0 0 1 4 4.5h3.5" fill="none" stroke="{t["tech"]}" stroke-width="1.4" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
    )
    bottom_pad = 16 if idx == total - 1 else 8
    body = f"""
<g class="r" {d(delay)}>
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="23" fill="{t['bg']}" stroke="{border_col}" stroke-width="1"/>
  <g transform="translate(20 15)">{icon_svg}</g>
  <line x1="48" y1="14" x2="48" y2="{h - 14}" stroke="{t['rule']}" stroke-width="1"/>
  <text x="60" y="28" font-family="{SERIF}" font-weight="600" font-size="14.5" fill="{t['ink']}">{escape(label)}</text>
  <line x1="150" y1="14" x2="150" y2="{h - 14}" stroke="{t['rule']}" stroke-width="1"/>
  <text x="164" y="27.5" font-family="{MONO}" font-size="12" fill="{t['muted']}">{escape(handle)}</text>
  <g transform="translate(445 15)"><g class="nu">{ext_icon}</g></g>
</g>
"""
    write(
        f"link-{slug}-{theme_name}.svg",
        svg(
            w,
            h,
            body,
            ["serif", "mono"],
            f"{label}: {handle} ({theme_name})",
            left=0,
            right=0,
            bottom=bottom_pad,
        ),
    )


def update_readme_repos(repos):
    if not os.path.exists(README_PATH) or not repos:
        return
    with open(README_PATH, encoding="utf-8") as f:
        readme = f.read()

    tags = []
    for i, r in enumerate(repos[:3]):
        idx = i + 1
        url = escape(r["url"])
        name = escape(r["name"])
        tags.append(
            f'<a href="{url}"><picture>'
            f'<source media="(prefers-color-scheme: dark)" srcset="./cards/repo-{idx}-dark.svg?v=1" />'
            f'<img src="./cards/repo-{idx}-light.svg?v=1" width="33.333%" alt="{name}" />'
            f"</picture></a>"
        )
    block = "<!-- REPOS:START -->\n" + "".join(tags) + "\n<!-- REPOS:END -->"
    updated, count = re.subn(
        r"<!-- REPOS:START -->.*?<!-- REPOS:END -->",
        block,
        readme,
        flags=re.S,
    )
    if count and updated != readme:
        with open(README_PATH, "w", encoding="utf-8") as f:
            f.write(updated)
        print("updated README.md recent project links")


if __name__ == "__main__":
    with open(DATA, encoding="utf-8") as df:
        data = json.load(df)

    repos = data.get("repos", [])[:3]

    for theme_name in ["light", "dark"]:
        hero(theme_name)
        activity(data, theme_name)
        heatmap(data, theme_name)
        section_title("What I'm", "building & contributing", theme_name)
        for i, repo in enumerate(repos):
            repo_card(i, repo, theme_name)
        for i, (slug, label, handle) in enumerate(LINKS):
            link_pill(slug, label, handle, i, theme_name, len(LINKS))

    update_readme_repos(repos)
