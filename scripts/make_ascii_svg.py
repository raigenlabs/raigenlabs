import html
import os
from collections import deque
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "avatar.png")
OUT = os.path.join(HERE, "..", "raigen-ascii.svg")

im_raw = Image.open(SRC).convert("RGBA")

# Tight head-and-shoulders crop so facial features have maximum character resolution
W_RAW, H_RAW = im_raw.size
crop_box = (int(W_RAW * 0.14), int(H_RAW * 0.02), int(W_RAW * 0.88), int(H_RAW * 0.90))
im_crop = im_raw.crop(crop_box)

# Sharpen & boost contrast/color for strong facial clarity
rgb_img = im_crop.convert("RGB")
rgb_img = rgb_img.filter(ImageFilter.UnsharpMask(radius=1.8, percent=165, threshold=2))
rgb_img = ImageEnhance.Contrast(rgb_img).enhance(1.30)
rgb_img = ImageEnhance.Color(rgb_img).enhance(1.22)

# Grid resolution tuned for clear eyes, brows, nose, lips & hair
COLS = 120
ART_W_TARGET = 800
CELL_W = ART_W_TARGET / COLS
CELL_H = CELL_W * 1.62
ROWS = round(COLS * (im_crop.height / im_crop.width) * (CELL_W / CELL_H))

# Heavy, high-fill ASCII glyphs so colored characters carry rich visual weight
RAMP = ":;=+*#%@MWB8"

im_resized = rgb_img.resize((COLS, ROWS), Image.LANCZOS)
alpha_resized = im_crop.split()[3].resize((COLS, ROWS), Image.LANCZOS)

arr = np.array(im_resized, dtype=np.float32)
alpha = np.array(alpha_resized, dtype=np.float32)
r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0

# Edge map to emphasize eyes, eyebrows, nostrils, lips, and hair strands
gx = np.abs(np.diff(lum, axis=1, prepend=lum[:, :1]))
gy = np.abs(np.diff(lum, axis=0, prepend=lum[:1, :]))
edge = np.clip((gx + gy) * 3.0, 0.0, 1.0)

# Flood-fill sky background from top/upper-side borders
sky_candidate = ((b - r > 16) & (b > 88)) | (
    (lum > 0.70) & (b >= r - 5) & (np.arange(ROWS)[:, None] < int(ROWS * 0.75))
)
bg_mask = np.zeros((ROWS, COLS), dtype=bool)
q = deque()
for x in range(COLS):
    if sky_candidate[0, x]:
        bg_mask[0, x] = True
        q.append((0, x))
for y in range(int(ROWS * 0.80)):
    for x in (0, COLS - 1):
        if sky_candidate[y, x] and not bg_mask[y, x]:
            bg_mask[y, x] = True
            q.append((y, x))

while q:
    cy, cx = q.popleft()
    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        ny, nx = cy + dy, cx + dx
        if 0 <= ny < ROWS and 0 <= nx < COLS and not bg_mask[ny, nx] and sky_candidate[ny, nx]:
            bg_mask[ny, nx] = True
            q.append((ny, nx))

bg_mask |= (b - r > 26) & (b > 100)
bg_mask |= alpha < 60

# Keep only the largest connected foreground component (eliminates stray cloud specks)
fg = ~bg_mask
visited = np.zeros_like(fg)
best_comp = []
for sy in range(ROWS):
    for sx in range(COLS):
        if fg[sy, sx] and not visited[sy, sx]:
            comp = []
            cq = deque([(sy, sx)])
            visited[sy, sx] = True
            while cq:
                cy, cx = cq.popleft()
                comp.append((cy, cx))
                for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)):
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < ROWS and 0 <= nx < COLS and fg[ny, nx] and not visited[ny, nx]:
                        visited[ny, nx] = True
                        cq.append((ny, nx))
            if len(comp) > len(best_comp):
                best_comp = comp

clean_fg = np.zeros_like(fg)
for cy, cx in best_comp:
    clean_fg[cy, cx] = True
bg_mask = ~clean_fg

rows_runs = []
for y in range(ROWS):
    runs = []
    cur_color = None
    cur_chars = []
    for x in range(COLS):
        if bg_mask[y, x]:
            ch = " "
            col = ""
        else:
            # Bright highlights & strong facial edges get heavy glyphs; midtones stay balanced
            score = np.clip(0.45 * lum[y, x] + 0.55 * edge[y, x] + 0.20, 0.0, 1.0)
            idx = int(score * (len(RAMP) - 1) + 0.5)
            ch = RAMP[max(0, min(len(RAMP) - 1, idx))]

            # Lift midtones/highlights so colored glyphs pop clearly on dark terminal bg
            nr = np.clip((r[y, x] / 255.0) ** 0.80 * 255.0 * 1.12, 0, 255)
            ng = np.clip((g[y, x] / 255.0) ** 0.80 * 255.0 * 1.12, 0, 255)
            nb = np.clip((b[y, x] / 255.0) ** 0.80 * 255.0 * 1.12, 0, 255)

            cr = int(round(nr / 8) * 8)
            cg = int(round(ng / 8) * 8)
            cb = int(round(nb / 8) * 8)
            cr = min(255, max(44, cr))
            cg = min(255, max(44, cg))
            cb = min(255, max(48, cb))
            col = f"#{cr:02x}{cg:02x}{cb:02x}"

        if col == cur_color:
            cur_chars.append(ch)
        else:
            if cur_chars:
                runs.append((cur_color, "".join(cur_chars)))
            cur_color = col
            cur_chars = [ch]
    if cur_chars:
        runs.append((cur_color, "".join(cur_chars)))
    rows_runs.append(runs)

PAD = 20
TITLEBAR_H = 30
STATUS_H = 30
ART_W = COLS * CELL_W
ART_H = ROWS * CELL_H
CANVAS_W = ART_W + PAD * 2
CANVAS_H = TITLEBAR_H + ART_H + STATUS_H + PAD

BG = "#0d1117"
BG2 = "#111722"
FRAME = "#30363d"
TITLE_TEXT = "#7d8590"
INK = "#c9d1d9"
CURSOR = "#2f55ff"

ROW_DUR = 4.2 / ROWS
STAGGER = ROW_DUR
art_top = TITLEBAR_H + PAD * 0.35

parts = []
parts.append(
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_W:.1f}" height="{CANVAS_H:.1f}" '
    f'viewBox="0 0 {CANVAS_W:.1f} {CANVAS_H:.1f}" font-family="ui-monospace, SFMono-Regular, '
    f'Menlo, Consolas, monospace">'
)
parts.append(
    '<defs>'
    f'<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">'
    f'<stop offset="0" stop-color="{BG2}"/><stop offset="1" stop-color="{BG}"/>'
    f'</linearGradient></defs>'
)

parts.append(f'<rect width="{CANVAS_W:.1f}" height="{CANVAS_H:.1f}" rx="12" fill="url(#bg)"/>')
parts.append(
    f'<rect x="0.5" y="0.5" width="{CANVAS_W-1:.1f}" height="{CANVAS_H-1:.1f}" rx="12" '
    f'fill="none" stroke="{FRAME}" stroke-width="1"/>'
)

parts.append(f'<line x1="0" y1="{TITLEBAR_H}" x2="{CANVAS_W:.1f}" y2="{TITLEBAR_H}" stroke="{FRAME}"/>')
for i, dotcol in enumerate(["#ff5f56", "#ffbd2e", "#27c93f"]):
    parts.append(f'<circle cx="{PAD + i*16}" cy="{TITLEBAR_H/2}" r="5" fill="{dotcol}"/>')
parts.append(
    f'<text x="{CANVAS_W/2:.1f}" y="{TITLEBAR_H/2 + 4}" fill="{TITLE_TEXT}" font-size="12" '
    f'text-anchor="middle">raigen@github: ~$ ./portrait.sh</text>'
)

font_size = CELL_H * 0.90
for ry, runs in enumerate(rows_runs):
    y = art_top + ry * CELL_H + CELL_H * 0.76
    row_y = art_top + ry * CELL_H
    delay = ry * STAGGER

    spans = []
    for col, txt in runs:
        safe = html.escape(txt)
        if col:
            spans.append(f'<tspan fill="{col}">{safe}</tspan>')
        else:
            spans.append(safe)

    text = (
        f'<text xml:space="preserve" x="{PAD}" y="{y:.1f}" fill="{INK}" font-weight="700" '
        f'font-size="{font_size:.1f}" textLength="{ART_W:.1f}" lengthAdjust="spacing">{"".join(spans)}</text>'
    )

    parts.append(
        f'<clipPath id="r{ry}"><rect x="{PAD}" y="{row_y:.1f}" height="{CELL_H:.2f}" width="0">'
        f'<animate attributeName="width" from="0" to="{ART_W:.1f}" begin="{delay:.3f}s" '
        f'dur="{ROW_DUR:.2f}s" fill="freeze"/></rect></clipPath>'
    )
    parts.append(f'<g clip-path="url(#r{ry})">{text}</g>')
    parts.append(
        f'<rect y="{row_y+1:.1f}" width="{CELL_W:.2f}" height="{CELL_H-2:.2f}" fill="{CURSOR}" opacity="0">'
        f'<animate attributeName="x" from="{PAD}" to="{PAD+ART_W:.1f}" begin="{delay:.3f}s" '
        f'dur="{ROW_DUR:.2f}s" fill="freeze"/>'
        f'<set attributeName="opacity" to="0.85" begin="{delay:.3f}s"/>'
        f'<set attributeName="opacity" to="0" begin="{delay+ROW_DUR:.3f}s"/></rect>'
    )

status_line_y = TITLEBAR_H + ART_H + PAD * 0.35
status_y = status_line_y + 19
parts.append(f'<line x1="0" y1="{status_line_y:.1f}" x2="{CANVAS_W:.1f}" y2="{status_line_y:.1f}" stroke="{FRAME}"/>')
parts.append(
    f'<text x="{PAD}" y="{status_y:.1f}" fill="{TITLE_TEXT}" font-size="13">'
    f'raigen@github:~$ whoami <tspan fill="{INK}">Raghvendra Sahu</tspan></text>'
)
status_chars = len("raigen@github:~$ whoami Raghvendra Sahu ")
parts.append(
    f'<rect x="{PAD + status_chars * 13 * 0.6:.1f}" y="{status_y-12:.1f}" width="8" height="14" fill="{CURSOR}">'
    f'<animate attributeName="opacity" values="1;1;0;0" keyTimes="0;0.5;0.51;1" dur="1s" repeatCount="indefinite"/></rect>'
)

parts.append("</svg>")
svg_content = "".join(parts)
with open(OUT, "w", encoding="utf-8") as f:
    f.write(svg_content)
print(f"wrote {OUT} ({len(svg_content)} bytes, grid {COLS}x{ROWS})")
