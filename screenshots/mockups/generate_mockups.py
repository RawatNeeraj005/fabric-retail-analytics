"""Render dashboard DESIGN MOCKUPS (PNG) for fabric-retail-analytics.

These are design mockups, not Power BI screenshots. Every number is computed here from the synthetic
Olist-style sample (data/sample/olist_sample.sqlite) by running the repo's SQLite SQL layer
(src/sql/sqlite/01..04, the same files tests/validate.py runs) in an in-memory copy of the database.
The sample file itself is opened read-only and never modified.

    python screenshots/mockups/generate_mockups.py

Needs matplotlib, pandas, numpy. Deterministic (no randomness; seed fixed anyway).
Layout follows DashboardDesign.md. Gross profit uses ASSUMED category cost ratios (cfg_category_cost_ratio)
and is marked "estimated" (*) wherever it appears. Currency BRL.
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pandas as pd

# ============================================================================
# Mockup kit (shared across portfolio repos; copied verbatim into each
# generate_mockups.py so every repo stays self-contained).
# Neutral dashboard canvas: title bar, filter pills, KPI cards, chart panels,
# footer watermark. Deliberately NOT styled like any BI product's UI.
# Layout units are logical pixels on a 1600 x 900 canvas, saved at 2x.
# ============================================================================
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.patches import FancyBboxPatch, PathPatch  # noqa: E402
from matplotlib.path import Path as MPath  # noqa: E402

W, H = 1600, 900
SCALE = 2  # saved at 2x -> 3200 x 1800 px
NL = chr(10)  # newline for multi-line tick labels

# Palette (validated reference categorical order; light mode)
PAGE, SURFACE = "#f5f6f8", "#ffffff"
INK, INK2, INK3 = "#191919", "#5f6368", "#8a9097"
GRID, BASE, BORDER = "#e7e7e7", "#c2c2c2", "#e1e4e8"
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
MAGENTA, GREEN, VIOLET, RED = "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"
SERIES = [BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED]
NEUTRAL = "#aab0b8"          # de-emphasis / "everything else"
BLUE_LIGHT = "#84b9f3"       # forecast tint (ordinal-safe step 250)
DARK_RED, AMBER = "#b3261e", "#f2a600"
GOOD_TXT, BAD_TXT = "#006c10", "#b3261e"
SEQ = ["#eef5fe", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
SEQ_CMAP = LinearSegmentedColormap.from_list("seq_blue", SEQ)
DIV_CMAP = LinearSegmentedColormap.from_list("div", ["#c0392b", "#f1948a", "#efefef", "#84b9f3", "#1757ac"])

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": BASE,
    "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "axes.titlesize": 10,
    "text.parse_math": False,  # "$" is currency here, never mathtext
})


# ---------------------------------------------------------------- formatting
def money(v, cur="$", dec=None):
    a = abs(v)
    sign = "-" if v < 0 else ""
    if a >= 1e6:
        return f"{sign}{cur}{a / 1e6:.{2 if dec is None else dec}f}M"
    if a >= 1e4 or (a >= 1e3 and dec is not None and dec > 0):
        return f"{sign}{cur}{a / 1e3:.{1 if dec is None else dec}f}K"
    return f"{sign}{cur}{a:,.{0 if dec is not None else 2}f}"


def num(v, dec=0):
    a = abs(v)
    if a >= 1e6:
        return f"{v / 1e6:.2f}M"
    if a >= 1e4:
        return f"{v / 1e3:.1f}K"
    return f"{v:,.{dec}f}"


def pct(v, dec=1):
    return f"{v * 100:.{dec}f}%"


def signed_pct(v, dec=1):
    return f"{'+' if v >= 0 else ''}{v * 100:.{dec}f}%"


def k_axis(ax, axis="y", cur=""):
    from matplotlib.ticker import FuncFormatter

    def f(v, _):
        lim = max(abs(x) for x in (ax.get_ylim() if axis == "y" else ax.get_xlim()))
        sg, a = ("-" if v < 0 else ""), abs(v)
        if a < 1e-9:
            return f"{cur}0"
        if lim >= 2e6:
            return f"{sg}{cur}{a / 1e6:.1f}M"
        if lim >= 1e4:
            return f"{sg}{cur}{a / 1e3:.0f}K"
        return f"{sg}{cur}{a:,.0f}"
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(FuncFormatter(f))


def pct_axis(ax, axis="y", dec=0):
    from matplotlib.ticker import FuncFormatter
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(FuncFormatter(lambda v, _: f"{v * 100:.{dec}f}%"))


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, title, subtitle, watermark_tool, source_note):
        self.fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
        self.fig.patch.set_facecolor(PAGE)
        bg = self.fig.add_axes([0, 0, 1, 1])
        bg.set_xlim(0, W)
        bg.set_ylim(H, 0)
        bg.axis("off")
        bg.set_zorder(-10)
        self.bg = bg
        # title bar
        self.box(0, 0, W, 58, fc=SURFACE, ec="none", r=0)
        bg.plot([0, W], [58, 58], color=BORDER, lw=1)
        bg.add_patch(FancyBboxPatch((24, 19), 6, 20, boxstyle="round,pad=0,rounding_size=2", fc=BLUE, ec="none"))
        self.text(40, 29, title, size=15.5, weight="bold", va="center")
        self.text(W - 24, 29, subtitle, size=9, color=INK2, ha="right", va="center")
        # footer
        self.text(24, H - 14, source_note, size=7.5, color=INK3, va="center")
        self.text(W - 24, H - 14,
                  f"Design mockup - synthetic sample data - not a {watermark_tool} screenshot",
                  size=7.5, color=INK3, ha="right", va="center", style="italic")

    # primitives (logical px, origin top-left)
    def box(self, x, y, w, h, fc=SURFACE, ec=BORDER, r=8, lw=1, z=0):
        p = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}" if r else "square,pad=0",
                           fc=fc, ec=ec, lw=lw, zorder=z)
        self.bg.add_patch(p)
        return p

    def text(self, x, y, s, size=9, color=INK, ha="left", va="baseline", weight="normal", **kw):
        return self.bg.text(x, y, s, fontsize=size, color=color, ha=ha, va=va, fontweight=weight, **kw)

    def measure(self, t):
        """Rendered width of a text artist in logical px (figure dpi 100 = 1 px per logical px)."""
        r = self.fig.canvas.get_renderer()
        return t.get_window_extent(renderer=r).width * 100 / self.fig.dpi

    def pills(self, x, y, items, h=26, gap=8):
        """Filter controls as plain pills: [(label, value), ...]. Returns end x."""
        for label, value in items:
            t1 = self.text(x + 12, y + h / 2, f"{label}:", size=8.5, color=INK2, va="center", zorder=2)
            lw = self.measure(t1)
            t2 = self.text(x + 17 + lw, y + h / 2, value, size=8.5, color=INK, va="center", weight="bold", zorder=2)
            w = 29 + lw + self.measure(t2)
            self.box(x, y, w, h, fc=SURFACE, ec=BORDER, r=h / 2, z=1)
            x += w + gap
        return x

    def rail(self, x, y, w, h, groups):
        """Left filter rail: [(label, value), ...] stacked."""
        self.box(x, y, w, h)
        self.text(x + 14, y + 24, "Filters", size=10, weight="bold", va="center")
        cy = y + 48
        for label, value in groups:
            self.text(x + 14, cy, label, size=8, color=INK2, va="center")
            self.box(x + 12, cy + 9, w - 24, 24, fc=PAGE, ec=BORDER, r=12)
            self.text(x + 24, cy + 21, value, size=8.5, va="center")
            self.text(x + w - 24, cy + 21, "v", size=7, color=INK3, va="center", ha="right")
            cy += 58

    def kpi(self, x, y, w, h, label, value, sub=None, sub_color=INK2, value_size=19, note=None):
        self.box(x, y, w, h)
        self.text(x + 14, y + 22, label, size=8.5, color=INK2, va="center")
        self.text(x + 14, y + 22 + (h - 22) * 0.45, value, size=value_size, weight="bold", va="center")
        if sub:
            self.text(x + 14, y + h - 14, sub, size=8, color=sub_color, va="center")
        if note:
            self.text(x + w - 12, y + 22, note, size=7, color=INK3, va="center", ha="right", style="italic")

    def panel(self, x, y, w, h, title, subtitle=None, pad=(60, 56, 20, 34), axes=True):
        """Card with a message title; returns a matplotlib axes inside it (or None)."""
        self.box(x, y, w, h)
        self.text(x + 14, y + 22, title, size=10.5, weight="bold", va="center")
        if subtitle:
            self.text(x + 14, y + 39, subtitle, size=8, color=INK2, va="center")
        if not axes:
            return None
        l, t, r, b = pad
        ax = self.fig.add_axes([(x + l) / W, 1 - (y + h - b) / H, (w - l - r) / W, (h - t - b) / H])
        style_ax(ax)
        return ax

    def legend(self, x, y, items, kind="sq", gap=18):
        for label, color in items:
            if kind == "line":
                self.bg.plot([x, x + 16], [y, y], color=color, lw=2, solid_capstyle="round")
                x += 22
            elif kind == "dash":
                self.bg.plot([x, x + 16], [y, y], color=color, lw=2, ls=(0, (3, 2)))
                x += 22
            else:
                self.bg.add_patch(FancyBboxPatch((x, y - 5), 10, 10, boxstyle="round,pad=0,rounding_size=2",
                                                 fc=color, ec="none"))
                x += 15
            t = self.text(x, y, label, size=8, color=INK2, va="center")
            x += 6.0 * len(label) + gap
        return x

    def table(self, x, y, w, cols, rows, widths, aligns=None, row_h=24, hdr_h=26, size=8.5, cell_style=None):
        """Plain table. cell_style(ri, ci, value) -> dict(color=, weight=, bg=) or None."""
        aligns = aligns or ["left"] * len(cols)
        tot = sum(widths)
        xs = [x]
        for wd in widths[:-1]:
            xs.append(xs[-1] + w * wd / tot)
        cw = [w * wd / tot for wd in widths]
        for ci, c in enumerate(cols):
            tx = xs[ci] + (cw[ci] - 6 if aligns[ci] == "right" else 6)
            self.text(tx, y + hdr_h / 2, c, size=size - 0.5, color=INK2, weight="bold", va="center", ha=aligns[ci])
        self.bg.plot([x, x + w], [y + hdr_h, y + hdr_h], color=BASE, lw=1)
        cy = y + hdr_h
        for ri, row in enumerate(rows):
            for ci, v in enumerate(row):
                st = (cell_style(ri, ci, v) if cell_style else None) or {}
                if st.get("bg"):
                    self.box(xs[ci] + 2, cy + 3, cw[ci] - 4, row_h - 6, fc=st["bg"], ec="none", r=3)
                tx = xs[ci] + (cw[ci] - 6 if aligns[ci] == "right" else 6)
                self.text(tx, cy + row_h / 2, str(v), size=size, color=st.get("color", INK), va="center",
                          ha=aligns[ci], weight=st.get("weight", "normal"))
            cy += row_h
            self.bg.plot([x, x + w], [cy, cy], color=GRID, lw=0.8)
        return cy

    def save(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.fig.savefig(path, dpi=100 * SCALE, facecolor=PAGE)
        plt.close(self.fig)
        print(f"wrote {path.name}")


def style_ax(ax, grid="y"):
    ax.set_facecolor("none")
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(BASE)
    ax.tick_params(length=0, pad=4)
    if grid:
        ax.grid(axis=grid, color=GRID, lw=0.8)
        ax.set_axisbelow(True)


def _px_to_data(ax, px):
    """Return (dx, dy) data units equal to px logical pixels (limits must be final)."""
    inv = ax.transData.inverted()
    a = inv.transform((0, 0))
    b = inv.transform((px, px))
    return abs(b[0] - a[0]), abs(b[1] - a[1])


def rbar(ax, pos, base, end, thick, color, orient="v", r_px=4, z=3, alpha=1.0):
    """Bar with 4px rounded data-end, square at the baseline. thick in data units."""
    if end == base:
        return
    rx, ry = _px_to_data(ax, r_px)
    if orient == "v":
        x0, x1 = pos - thick / 2, pos + thick / 2
        s = 1 if end > base else -1
        rx = min(rx, thick / 2)
        ry = min(ry, abs(end - base))
        verts = [(x0, base), (x0, end - s * ry), (x0, end), (x0 + rx, end), (x1 - rx, end), (x1, end),
                 (x1, end - s * ry), (x1, base), (x0, base)]
    else:
        y0, y1 = pos - thick / 2, pos + thick / 2
        s = 1 if end > base else -1
        ry = min(ry, thick / 2)
        rx = min(rx, abs(end - base))
        verts = [(base, y0), (end - s * rx, y0), (end, y0), (end, y0 + ry), (end, y1 - ry), (end, y1),
                 (end - s * rx, y1), (base, y1), (base, y0)]
    codes = [MPath.MOVETO, MPath.LINETO, MPath.CURVE3, MPath.CURVE3, MPath.LINETO, MPath.CURVE3, MPath.CURVE3,
             MPath.LINETO, MPath.CLOSEPOLY]
    ax.add_patch(PathPatch(MPath(verts, codes), fc=color, ec="none", zorder=z, alpha=alpha))


def thick_px(ax, px, orient="v"):
    dx, dy = _px_to_data(ax, px)
    return dx if orient == "v" else dy


def bars(ax, cats, vals, color=BLUE, orient="v", max_px=24, slot_frac=0.6, colors=None, labels=None,
         label_fmt=None, label_size=8.5, lim=None):
    """Simple bar chart with capped thickness, rounded ends and selective labels."""
    n = len(cats)
    pos = np.arange(n)
    vmin = min(0, min(vals))
    vmax = max(0, max(vals))
    span = vmax - vmin if vmax > vmin else 1
    if orient == "v":
        ax.set_xlim(-0.6, n - 0.4)
        ax.set_ylim(*(lim or (vmin - (0.08 * span if vmin < 0 else 0), vmax + 0.14 * span)))
        ax.set_xticks(pos, cats)
    else:
        ax.set_ylim(n - 0.4, -0.6)
        ax.set_xlim(*(lim or (vmin - (0.12 * span if vmin < 0 else 0), vmax + 0.18 * span)))
        ax.set_yticks(pos, cats)
        ax.grid(axis="y", visible=False)
        ax.grid(axis="x", color=GRID, lw=0.8)
    t = min(slot_frac, thick_px(ax, max_px, orient))
    for i, v in enumerate(vals):
        c = colors[i] if colors else color
        rbar(ax, i, 0, v, t, c, orient)
        if label_fmt and (labels is None or labels[i]):
            s = label_fmt(v)
            if orient == "v":
                ax.text(i, v + (0.02 * span if v >= 0 else -0.02 * span), s, ha="center",
                        va="bottom" if v >= 0 else "top", fontsize=label_size, color=INK)
            else:
                ax.text(v + (0.015 * span if v >= 0 else -0.015 * span), i, s, va="center",
                        ha="left" if v >= 0 else "right", fontsize=label_size, color=INK)
    return t


def end_dot(ax, x, y, color):
    ax.plot([x], [y], "o", ms=8.5, mfc=color, mec=SURFACE, mew=2, zorder=5)


def line(ax, x, y, color=BLUE, ls="-", lw=2, z=4, label=None):
    return ax.plot(x, y, color=color, lw=lw, ls=ls, solid_capstyle="round", solid_joinstyle="round", zorder=z,
                   label=label)


def heat(ax, data, row_labels, col_labels, cmap=SEQ_CMAP, vmin=None, vmax=None, fmt=None, size=7.5, gap=2,
         mask=None):
    """Heatmap with 2px surface gaps; text ink chosen by cell luminance."""
    data = np.asarray(data, dtype=float)
    m = np.ma.masked_invalid(data)
    vmin = np.nanmin(data) if vmin is None else vmin
    vmax = np.nanmax(data) if vmax is None else vmax
    ax.pcolormesh(m, cmap=cmap, vmin=vmin, vmax=vmax, edgecolors=SURFACE, linewidth=gap)
    ax.set_xlim(0, data.shape[1])
    ax.set_ylim(data.shape[0], 0)
    ax.set_xticks(np.arange(data.shape[1]) + 0.5, col_labels)
    ax.set_yticks(np.arange(data.shape[0]) + 0.5, row_labels)
    ax.grid(False)
    ax.spines["bottom"].set_visible(False)
    if fmt:
        for i in range(data.shape[0]):
            for j in range(data.shape[1]):
                v = data[i, j]
                if np.isnan(v):
                    continue
                frac = (v - vmin) / (vmax - vmin) if vmax > vmin else 0
                ax.text(j + 0.5, i + 0.5, fmt(v), ha="center", va="center", fontsize=size,
                        color="#ffffff" if frac > 0.55 else INK)


def seg_bar(cv, x, y, w, h, parts, fmt=lambda v, s: f"{s * 100:.0f}%", gap=2):
    """Tall segmented bar (one whole split in parts): [(label, value, color), ...]."""
    tot = sum(p[1] for p in parts)
    cx = x
    for label, v, c in parts:
        pw = w * v / tot
        if pw <= 0:
            continue
        cv.box(cx, y, max(pw - gap, 1), h, fc=c, ec="none", r=4)
        s = fmt(v, v / tot)
        if pw > 7 * len(s) + 12:
            ink = "#0b0b0b" if c in (YELLOW, AMBER, "#fbb315") else "#ffffff"
            cv.text(cx + 8, y + h / 2, s, size=8.5, color=ink, va="center", weight="bold")
        cx += pw
# ============================================================================
# end of mockup kit
# ============================================================================

np.random.seed(42)
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SRC = "Source: synthetic Olist-style sample (data/sample/olist_sample.sqlite) -> src/sql/sqlite/01..04 views (in-memory copy)"
CUR = "R$"
FILES = ["01_staging.sql", "02_dq_quarantine.sql", "03_star_schema.sql", "04_kpi_views.sql"]


def m(v, dec=None):
    return money(v, cur=CUR, dec=dec)


def load():
    src = sqlite3.connect(f"file:{(ROOT / 'data' / 'sample' / 'olist_sample.sqlite').as_posix()}?mode=ro", uri=True)
    con = sqlite3.connect(":memory:")
    src.backup(con)
    src.close()
    for f in FILES:
        con.executescript((ROOT / "src" / "sql" / "sqlite" / f).read_text(encoding="utf-8"))
    q = lambda sql: pd.read_sql_query(sql, con)  # noqa: E731
    d = {
        "monthly": q("SELECT * FROM vw_kpi_monthly ORDER BY year_month"),
        "clv": q("SELECT * FROM vw_customer_clv"),
        "cohort": q("SELECT * FROM vw_cohort_retention"),
        "deliv": q("SELECT * FROM vw_delivery_performance"),
        "top": q("SELECT * FROM vw_top_products"),
        "rfm": q("SELECT * FROM vw_customer_rfm"),
        "orders": q("""SELECT f.*, d.year_month, c.state AS customer_state, c.region
                       FROM fact_order f JOIN dim_date d ON d.date_key = f.purchase_date_key
                       JOIN dim_customer c ON c.customer_key = f.customer_key"""),
        "items": q("""SELECT i.*, d.year_month, c.state AS customer_state, s.state AS seller_state, p.category_en
                      FROM fact_order_item i JOIN dim_date d ON d.date_key = i.purchase_date_key
                      JOIN dim_customer c ON c.customer_key = i.customer_key
                      JOIN dim_seller s ON s.seller_key = i.seller_key
                      JOIN dim_product p ON p.product_key = i.product_key"""),
        "pay": q("SELECT p.* FROM fact_payment p JOIN fact_order f ON f.order_id = p.order_id WHERE f.is_valid_sale = 1"),
    }
    con.close()
    # suggested RFM actions, read from KPIFramework.md section 3.2 (not invented here)
    acts = {}
    for ln in (ROOT / "KPIFramework.md").read_text(encoding="utf-8").splitlines():
        mm = re.match(r"\|\s*([^|]+?)\s*\|\s*[^|]*\|\s*([^|]+?)\s*\|$", ln)
        if mm and mm.group(1) in set(d["rfm"].rfm_segment):
            acts[mm.group(1)] = mm.group(2)
    d["actions"] = acts
    return d


def frame(title, page, d):
    cv = Canvas(f"Retail Analytics - {title}", f"Page {page} of 4", "Power BI", SRC)
    mo = d["monthly"]
    cv.pills(24, 70, [("Year-month", f"{mo.year_month.min()} .. {mo.year_month.max()}"), ("Region", "All"),
                      ("State", "All"), ("Category", "All")])
    cv.text(W - 24, 83, "* estimated - assumed category cost ratios", size=8.5, color=INK2, ha="right", va="center")
    return cv


def cards(cv, items, y=108, h=92):
    x, w = 24, (1552 - (len(items) - 1) * 12) / len(items)
    for it in items:
        lab, val, sub = it[:3]
        col = it[3] if len(it) > 3 else INK2
        cv.kpi(x, y, w, h, lab, val, sub, sub_color=col)
        x += w + 12


def arrow(v):
    return ("▲ " if v >= 0 else "▼ ") + signed_pct(v)


# ------------------------------------------------------------------ executive
def executive(d):
    mo, o = d["monthly"], d["orders"]
    v = o[o.is_valid_sale == 1]
    last = mo.year_month.max()
    ly, lmn = int(last[:4]), int(last[5:])
    cy = mo[(mo.year_month.str[:4] == str(ly)) & (mo.year_month.str[5:].astype(int) <= lmn)]
    py = mo[(mo.year_month.str[:4] == str(ly - 1)) & (mo.year_month.str[5:].astype(int) <= lmn)]
    yoy = cy.revenue.sum() / py.revenue.sum() - 1
    mom = mo.orders.iloc[-1] / mo.orders.iloc[-2] - 1
    rev, gp = mo.revenue.sum(), mo.gross_profit.sum()
    cv = frame("Executive Overview", 1, d)
    cards(cv, [("Revenue", m(rev, 1), f"{arrow(yoy)} YoY (Jan-{lmn:02d} {ly} vs {ly - 1})", GOOD_TXT if yoy >= 0 else BAD_TXT),
               ("Gross profit*", m(gp, 1), "Revenue - assumed COGS"),
               ("Gross margin %*", pct(gp / rev), "Estimated"),
               ("Orders", f"{int(mo.orders.sum())}", f"{arrow(mom)} MoM ({last})", GOOD_TXT if mom >= 0 else BAD_TXT),
               ("AOV", m(rev / mo.orders.sum()), "Items revenue / valid orders"),
               ("Customers", f"{v.customer_key.nunique()}", "Persons (customer_unique_id)")])
    ax = cv.panel(24, 212, 1552, 300, "Revenue grew into early 2018, then softened",
                  "Monthly revenue (columns), gross profit* (line) and prior-year revenue (dashed); one BRL axis",
                  pad=(70, 58, 24, 50))
    xs = np.arange(len(mo))
    ax.set_xlim(-0.6, len(mo) - 0.4)
    ax.set_ylim(0, mo.revenue.max() * 1.18)
    tk = thick_px(ax, 26)
    for i, r in enumerate(mo.revenue):
        rbar(ax, i, 0, r, tk, "#9dc8f7")
    line(ax, xs, mo.gross_profit, BLUE)
    pyv = [mo.set_index("year_month").revenue.get(f"{int(ym[:4]) - 1}{ym[4:]}", np.nan) for ym in mo.year_month]
    line(ax, xs, pyv, INK2, ls=(0, (4, 3)), lw=1.5)
    im = int(mo.revenue.idxmax())
    ax.text(im, mo.revenue.max() * 1.02, m(mo.revenue.max(), 1), ha="center", va="bottom", fontsize=8)
    ax.set_xticks(xs[::2], list(mo.year_month)[::2])
    k_axis(ax, cur=CUR)
    cv.legend(94, 212 + 300 - 14, [("Revenue", "#9dc8f7")])
    cv.legend(200, 212 + 300 - 14, [("Gross profit*", BLUE)], kind="line")
    cv.legend(340, 212 + 300 - 14, [("Revenue PY", INK2)], kind="dash")
    st = v.groupby("customer_state").items_revenue.sum().sort_values(ascending=False).head(8)
    ax = cv.panel(24, 524, 500, 346, f"{st.index[0]} leads revenue by customer state", "Revenue, top 8 states",
                  pad=(56, 56, 30, 30))
    bars(ax, list(st.index), list(st.values), orient="h", color=BLUE, label_fmt=lambda x: m(x, 1), max_px=18)
    k_axis(ax, "x", cur=CUR)
    # orders vs AOV: two stacked single-scale axes
    cv.panel(536, 524, 520, 346, "Orders and AOV by month", "Orders (top) and AOV (bottom), separate scales",
             axes=False)
    ax1 = cv.fig.add_axes([592 / W, 1 - (524 + 190) / H, 444 / W, 120 / H])
    style_ax(ax1)
    bars(ax1, [""] * len(mo), list(mo.orders), color=BLUE, max_px=12, slot_frac=0.7)
    ax1.set_xticks([])
    ax1.set_ylabel("Orders", fontsize=8)
    ax2 = cv.fig.add_axes([592 / W, 1 - (524 + 320) / H, 444 / W, 100 / H])
    style_ax(ax2)
    line(ax2, xs, mo.aov, ORANGE)
    end_dot(ax2, xs[-1], mo.aov.iloc[-1], ORANGE)
    ax2.set_xlim(-0.6, len(mo) - 0.4)
    ax2.set_ylim(0, mo.aov.max() * 1.2)
    ax2.set_yticks([100, 200] if mo.aov.max() > 200 else [50, 100, 150])
    ax2.set_xticks(xs[::4], list(mo.year_month)[::4])
    k_axis(ax2, cur=CUR)
    ax2.set_ylabel("AOV", fontsize=8)
    pay = d["pay"]
    pm = pay.groupby("payment_type").agg(val=("payment_value", "sum"), inst=("payment_installments", "mean"))
    pm = pm.sort_values("val", ascending=False)
    cv.panel(1068, 524, 508, 346, f"{pm.index[0].replace('_', ' ').capitalize()} carries most payment value",
             "Payment mix by value (valid orders) and average installments", axes=False)
    cols = [BLUE, ORANGE, AQUA, YELLOW]
    parts = [(k, r.val, cols[i % 4]) for i, (k, r) in enumerate(pm.iterrows())]
    seg_bar(cv, 1084, 600, 476, 28, parts)
    y = 666
    cv.text(1084, y, "Type", size=8, color=INK2, weight="bold", va="center")
    cv.text(1330, y, "Value", size=8, color=INK2, weight="bold", va="center", ha="right")
    cv.text(1420, y, "Share", size=8, color=INK2, weight="bold", va="center", ha="right")
    cv.text(1544, y, "Avg install.", size=8, color=INK2, weight="bold", va="center", ha="right")
    y += 30
    for (k, val, c), (_, r) in zip(parts, pm.iterrows()):
        cv.box(1084, y - 5, 10, 10, fc=c, ec="none", r=2)
        cv.text(1102, y, k.replace("_", " "), size=9, va="center")
        cv.text(1330, y, m(val, 1), size=9, va="center", ha="right")
        cv.text(1420, y, pct(val / pm.val.sum()), size=9, va="center", ha="right", color=INK2)
        cv.text(1544, y, f"{r.inst:.1f}", size=9, va="center", ha="right")
        y += 30
    cv.save(HERE / "pbi_mock_01_executive.png")


# ------------------------------------------------------------------ customer
def customer(d):
    clv, rfm, co = d["clv"], d["rfm"], d["cohort"]
    rep = (clv.orders > 1).mean()
    cv = frame("Customer Analytics", 2, d)
    cards(cv, [("Customers", f"{len(clv)}", "Persons with a valid order"),
               ("New customers", f"{int(d['monthly'].first_orders.sum())}", "First orders in range"),
               ("Repeat customer rate", pct(rep), f"{int((clv.orders > 1).sum())} persons with 2+ orders"),
               ("Historical CLV (GP)*", m(clv.historical_clv_gp.mean()), "Average per customer"),
               ("Predicted CLV 24m (GP)*", m(clv.predicted_clv_24m_gp.mean()), "Heuristic, not a fitted model")])
    cohorts = sorted(co.cohort_month.unique())
    size = co.groupby("cohort_month").cohort_size.max()
    last = d["monthly"].year_month.max()
    ly, lm = int(last[:4]), int(last[5:])
    mat = np.full((len(cohorts), 13), np.nan)
    for i, c in enumerate(cohorts):
        age = (ly - int(c[:4])) * 12 + lm - int(c[5:])
        for k in range(13):
            if k > age:
                continue  # cohort too young: blank, not 0
            r = co[(co.cohort_month == c) & (co.months_since_first == k)]
            mat[i, k] = r.retention_pct.iloc[0] if len(r) else 0.0
    ax = cv.panel(24, 212, 900, 658, "Few customers come back after their first month",
                  "Cohort retention %: rows = first-purchase month (size in label), columns = months since first; "
                  "blank = cohort too young", pad=(110, 76, 24, 24))
    disp = mat.copy()
    disp[:, 0] = np.nan  # month 0 is 100% by definition; keep colour scale for months 1-12
    heat(ax, disp, [f"{c}  (n={int(size[c])})" for c in cohorts], [f"M{k}" for k in range(13)], vmin=0,
         vmax=max(0.2, np.nanmax(disp[:, 1:])), fmt=lambda v: f"{v * 100:.0f}" if v > 0 else "0", size=7)
    for i in range(len(cohorts)):
        ax.text(0.5, i + 0.5, "100", ha="center", va="center", fontsize=7, color=INK3)
    ax.xaxis.tick_top()
    ax.tick_params(labelsize=7.5)
    seg = rfm.groupby("rfm_segment").agg(n=("customer_key", "count"), rev=("monetary", "sum"))
    seg["share"] = seg.rev / seg.rev.sum()
    seg = seg.merge(clv.merge(rfm[["customer_key", "rfm_segment"]], on="customer_key")
                    .groupby("rfm_segment").predicted_clv_24m_gp.mean().rename("clv"), left_index=True, right_index=True)
    seg = seg.sort_values("rev", ascending=False)
    ax = cv.panel(936, 212, 640, 300, f"{seg.index[0]} hold {pct(seg.share.iloc[0], 0)} of revenue",
                  "Customers in segment (bars); label = segment revenue share", pad=(200, 56, 60, 26))
    bars(ax, [s.replace(" (high spend, lapsed)", " (lapsed)") for s in seg.index], list(seg.n), orient="h",
         color=BLUE, max_px=16)
    for i, r in enumerate(seg.itertuples()):
        ax.text(r.n + 0.6, i, f"{r.n}  |  {pct(r.share, 0)} rev.", va="center", fontsize=8)
    ax.set_xlim(0, seg.n.max() * 1.45)
    cv.panel(936, 524, 640, 346, "Segment table", "Suggested actions from KPIFramework.md", axes=False)
    def short(a, n=36):
        return a if len(a) <= n else a[: n - 3].rstrip(" ,") + "..."
    rows = [[s.replace(" (high spend, lapsed)", " (lapsed)"), f"{int(r.n)}", pct(r.share), m(r.clv),
             short(d["actions"].get(s, ""))] for s, r in seg.iterrows()]
    cv.table(952, 570, 608, ["Segment", "Cust.", "Rev. share", "Avg CLV*", "Action"], rows, [1.35, 0.5, 0.8, 0.85, 2.5],
             ["left", "right", "right", "right", "left"], row_h=33, size=8)
    cv.save(HERE / "pbi_mock_02_customer_cohort_rfm.png")


# ------------------------------------------------------------------ supply chain
def supply(d):
    o = d["orders"]
    md = o[o.is_delivery_measurable == 1]
    late = md[md.is_on_time == 0]
    cv = frame("Supply Chain", 3, d)
    cards(cv, [("On-time delivery %", pct(md.is_on_time.mean()), f"{len(md)} measurable deliveries"),
               ("Avg delivery days", f"{md.delivery_days.mean():.1f}", "Purchase to delivered"),
               ("Avg days late (late orders)", f"{late.days_vs_estimate.mean():.1f}", f"{len(late)} late orders"),
               ("Avg review score", f"{md.review_score.mean():.2f}", "Delivered orders with a review")])
    mon = md.groupby("year_month").agg(ot=("is_on_time", "mean"), dd=("delivery_days", "mean"), n=("order_id", "count"))
    cv.panel(24, 212, 1552, 300, f"On-time rate ranged {pct(mon.ot.min(), 0)}-{pct(mon.ot.max(), 0)} by month; latest {pct(mon.ot.iloc[-1], 0)}",
             "On-time % (top) and average delivery days (bottom); separate scales instead of a dual axis", axes=False)
    xs = np.arange(len(mon))
    ax1 = cv.fig.add_axes([94 / W, 1 - (212 + 160) / H, 1450 / W, 96 / H])
    style_ax(ax1)
    line(ax1, xs, mon.ot, BLUE)
    end_dot(ax1, xs[-1], mon.ot.iloc[-1], BLUE)
    ax1.text(xs[-1] + 0.25, mon.ot.iloc[-1], pct(mon.ot.iloc[-1], 0), va="center", fontsize=8)
    ax1.set_xlim(-0.5, len(mon) - 0.2)
    ax1.set_ylim(min(0.5, mon.ot.min() - 0.05), 1.05)
    ax1.set_xticks(xs, [""] * len(xs))
    pct_axis(ax1)
    ax1.set_ylabel("On-time", fontsize=8)
    ax2 = cv.fig.add_axes([94 / W, 1 - (212 + 282) / H, 1450 / W, 96 / H])
    style_ax(ax2)
    line(ax2, xs, mon.dd, ORANGE)
    end_dot(ax2, xs[-1], mon.dd.iloc[-1], ORANGE)
    ax2.text(xs[-1] + 0.25, mon.dd.iloc[-1], f"{mon.dd.iloc[-1]:.1f} d", va="center", fontsize=8)
    ax2.set_xlim(-0.5, len(mon) - 0.2)
    ax2.set_ylim(0, mon.dd.max() * 1.25)
    ax2.set_xticks(xs[::2], list(mon.index)[::2])
    ax2.set_ylabel("Days", fontsize=8)
    st = md.groupby("customer_state").agg(ot=("is_on_time", "mean"), n=("order_id", "count"))
    st = st[st.n >= 3].sort_values("ot")
    ax = cv.panel(24, 524, 500, 346, "On-time % by customer state", "States with 3+ measurable deliveries, worst first",
                  pad=(56, 56, 40, 30))
    bars(ax, list(st.index), list(st.ot), orient="h", colors=[RED if x < md.is_on_time.mean() else BLUE for x in st.ot],
         label_fmt=lambda x: pct(x, 0), max_px=16, lim=(0, 1.15))
    pct_axis(ax, "x")
    rv = md.dropna(subset=["review_score"]).groupby("is_on_time").review_score.mean()
    ax = cv.panel(536, 524, 400, 346, "Late orders get lower reviews", "Average review score", pad=(56, 56, 24, 30))
    labels = ["On time", "Late"]
    vals = [rv.get(1, np.nan), rv.get(0, np.nan)]
    bars(ax, labels, vals, colors=[BLUE, RED], max_px=56, slot_frac=0.5, label_fmt=lambda x: f"{x:.2f}", lim=(0, 5.6))
    items = d["items"].merge(md[["order_id", "delivery_days"]], on="order_id")
    sl = items.drop_duplicates(["order_id", "seller_state"])
    top_s = sl.seller_state.value_counts().head(5).index
    top_c = sl.customer_state.value_counts().head(6).index
    mx = sl[sl.seller_state.isin(top_s) & sl.customer_state.isin(top_c)].pivot_table(
        index="seller_state", columns="customer_state", values="delivery_days", aggfunc="mean").reindex(
        index=top_s, columns=top_c)
    ax = cv.panel(948, 524, 628, 346, "Seller state -> customer state delivery days",
                  "Average days, top 5 seller x top 6 customer states; blank = no orders", pad=(60, 76, 24, 24))
    heat(ax, mx.values, list(mx.index), list(mx.columns), vmin=0, fmt=lambda x: f"{x:.0f}", size=8.5)
    ax.xaxis.tick_top()
    cv.save(HERE / "pbi_mock_03_supply_chain.png")


# ------------------------------------------------------------------ product
def product(d):
    tp, it = d["top"], d["items"]
    v = it[it.is_valid_sale == 1]
    rev = tp.revenue.sum()
    top10 = tp.sort_values("revenue", ascending=False).head(10)
    cv = frame("Product Analytics", 4, d)
    cards(cv, [("Units sold", f"{int(tp.units.sum())}", "Valid order items"),
               ("Revenue", m(rev, 1), f"{len(tp)} products sold"),
               ("Top 10 revenue share", pct(top10.revenue.sum() / rev), "Top 10 products"),
               ("Gross margin %*", pct(tp.gross_profit.sum() / rev), "Assumed category cost ratios")])
    cv.panel(24, 212, 1552, 330, "Top 10 products by revenue", "Product IDs shortened; GP* estimated", axes=False)
    rows = [[r.product_id[:12] + "...", r.category_en.replace("_", " "), f"{int(r.units)}", m(r.revenue),
             m(r.gross_profit), f"{int(r.revenue_rank)}", pct(r.revenue_share)] for r in top10.itertuples()]
    cv.table(40, 258, 1520, ["Product", "Category", "Units", "Revenue", "GP*", "Rank", "Share"], rows,
             [1.4, 1.8, 0.7, 1, 1, 0.6, 0.8], ["left", "left", "right", "right", "right", "right", "right"], row_h=25)
    cat = v.groupby("category_en").agg(rev=("price", "sum"), gp=("gross_profit", "sum"), units=("order_item_id", "count"))
    cat["mg"] = cat.gp / cat.rev
    ax = cv.panel(24, 554, 760, 316, "Margins cluster by assumed cost ratio, not by size",
                  "Category revenue (x) vs gross margin %* (y); size = units", pad=(64, 56, 24, 40))
    ax.scatter(cat.rev, cat.mg, s=30 + cat.units * 12, color=BLUE, alpha=0.75, edgecolors=SURFACE, linewidths=1.5,
               zorder=4)
    for name in cat.rev.nlargest(3).index:
        ax.annotate(name.replace("_", " "), (cat.rev[name], cat.mg[name]), xytext=(-8, 8), textcoords="offset points",
                    fontsize=7.5, ha="right")
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_ylim(cat.mg.min() - 0.05, cat.mg.max() + 0.06)
    k_axis(ax, "x", cur=CUR)
    pct_axis(ax)
    cs = cat.rev.sort_values(ascending=False)
    share = cs / cs.sum()
    cum = share.cumsum()
    n80 = int((cum < 0.8).sum()) + 1
    ax = cv.panel(796, 554, 780, 316, f"{n80} of {len(cs)} categories make 80% of revenue",
                  "Revenue share per category (columns) and cumulative share (line), one % axis", pad=(56, 56, 24, 64))
    xs = np.arange(len(cs))
    ax.set_xlim(-0.6, len(cs) - 0.4)
    ax.set_ylim(0, 1.08)
    tk = min(0.7, thick_px(ax, 18))
    for i, s_ in enumerate(share):
        rbar(ax, i, 0, s_, tk, BLUE if i < n80 else NEUTRAL, r_px=3)
    line(ax, xs, cum, INK2, lw=1.6)
    ax.axhline(0.8, color=INK3, lw=1, ls=(0, (4, 3)))
    end_dot(ax, n80 - 1, cum.iloc[n80 - 1], INK2)
    ax.set_xticks(xs, [c.replace("_", " ")[:11] for c in cs.index], rotation=55, ha="right", fontsize=7)
    pct_axis(ax)
    cv.save(HERE / "pbi_mock_04_product.png")


def main():
    d = load()
    executive(d)
    customer(d)
    supply(d)
    product(d)


if __name__ == "__main__":
    main()
