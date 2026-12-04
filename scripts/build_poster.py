"""Dựng poster A2 dọc (.pptx một trang) từ số liệu trong configs/poster.json.

Bố cục (chốt với nhóm trưởng 01/12, thông điệp "dữ liệu sạch → ghép đúng"), đọc từ trên xuống:
tiêu đề, câu thông điệp, một ca khó có thật (BibTeX entry ↔ Reference hạng 1, điểm từng đặc trưng),
dải 6 bảng, hai cột (3 bản sửa dữ liệu | bảng đặc trưng + biểu đồ), hàng đánh giá MRR@5,
định dạng nhãn (đề M3 yêu cầu trình bày trên poster), mã QR.

python -m scripts.build_poster --out outputs/poster/poster-a2.pptx

Mọi con số nằm ở configs/poster.json kèm nguồn (trang Book, PR, revision HF); script chỉ dàn trang.
Biểu đồ là chart gốc của PowerPoint nên nhóm có thể sửa trực tiếp; QR trỏ tới repo, Book và dataset.
Không gọi mạng, không đọc dữ liệu thô.
"""
import argparse
import io
import json
from pathlib import Path

import segno
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

# Khổ A2 dọc: 420 × 594 mm.
W, H = 16.535, 23.386
M = 0.7                      # lề trái/phải
CW = W - 2 * M               # bề rộng nội dung
GAP = 0.3                    # khoảng cách giữa các mục
FOOTER_H = 0.85              # cạnh mã QR ở chân trang
BOTTOM = 0.25                # lề dưới

INK = RGBColor(0x1C, 0x27, 0x33)      # màu chủ đạo (nền header, chữ)
RED = RGBColor(0xB3, 0x1B, 0x1B)      # màu nhấn, lấy từ nhận diện arXiv
SLATE = RGBColor(0x4E, 0x6E, 0x7A)    # chữ kết quả "→ …" của từng mục
LIGHT = RGBColor(0xC3, 0xC8, 0xCE)    # cột "trước" trong biểu đồ
MUTED = RGBColor(0x5B, 0x66, 0x70)
CARD = RGBColor(0xF1, 0xF3, 0xF5)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
HEAD_FONT = BODY_FONT = "Arial"   # một họ chữ cho cả poster
MONO_FONT = "Courier New"  # có sẵn trên cả Windows và macOS (Consolas không có trên Mac)
PENDING = "đang đo"          # ô số liệu chưa có (giá trị null trong configs/poster.json)


def so(value, digits=0):
    """Định dạng số kiểu Việt Nam: 25.000; 99,8."""
    text = f"{value:,.{digits}f}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def pct(num, den, digits=1):
    return so(100 * num / den, digits) + "%"


def mrr(value, *, blank=PENDING):
    """MRR@5 ba chữ số thập phân; None (chưa đo) in thành `blank`."""
    return blank if value is None else so(value, 3)


def box(slide, x, y, w, h, fill, *, rounded=True, name=None):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,
                                   Inches(x), Inches(y), Inches(w), Inches(h))
    if rounded:
        shape.adjustments[0] = min(0.12, 0.25 / min(w, h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.fill.background()
    shape.shadow.inherit = False
    if name:
        shape.name = name
    return shape


def text(slide, x, y, w, h, paragraphs, *, size=20, color=INK, font=BODY_FONT, bold=False,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=4, name=None):
    """Thêm text box. `paragraphs` là chuỗi, list chuỗi, hoặc list các list (text, tùy chọn)."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, 0)
    if isinstance(paragraphs, str):
        paragraphs = [paragraphs]
    for i, para in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(spacing)
        runs = para if isinstance(para, list) else [(para, {})]
        for run_text, opts in runs:
            r = p.add_run()
            r.text = run_text
            f = r.font
            f.name = opts.get("font", font)
            f.size = Pt(opts.get("size", size))
            f.bold = opts.get("bold", bold)
            f.italic = opts.get("italic", False)
            f.color.rgb = opts.get("color", color)
    return tb


def style_chart(chart, *, legend=True, size=16):
    chart.font.size = Pt(size)
    chart.font.name = BODY_FONT
    chart.font.color.rgb = INK
    chart.has_legend = legend
    if legend:
        chart.legend.position = XL_LEGEND_POSITION.TOP
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(size)
    va = chart.value_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = RGBColor(0xDD, 0xE1, 0xE5)
    va.format.line.fill.background()
    va.tick_labels.font.size = Pt(size - 2)
    va.tick_labels.font.color.rgb = MUTED
    ca = chart.category_axis
    ca.format.line.color.rgb = RGBColor(0xB8, 0xBF, 0xC6)
    ca.tick_labels.font.size = Pt(size - 1)
    ca.tick_labels.font.color.rgb = INK


def color_series(chart, colors):
    for series, rgb in zip(chart.plots[0].series, colors):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = rgb
        series.format.line.fill.background()


def qr(slide, url, x, y, d, label):
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="png", scale=12, border=1, dark="1C2733")
    buf.seek(0)
    pic = slide.shapes.add_picture(buf, Inches(x), Inches(y), Inches(d), Inches(d))
    pic.name = f"QR {label}"
    text(slide, x + d + 0.2, y, CW / 3 - d - 0.4, d, [[(label, {"bold": True, "size": 18})],
                                         [(url.split("//", 1)[1].rstrip("/"), {"size": 14, "color": MUTED})]],
         anchor=MSO_ANCHOR.MIDDLE)


def header(slide, cfg):
    h = 2.55
    box(slide, 0, 0, W, h, INK, rounded=False, name="Header")
    text(slide, M, 0.28, CW, 1.3, cfg["title"].split("\n"), size=40, bold=True, color=WHITE,
         font=HEAD_FONT, spacing=0)
    text(slide, M, 1.6, CW, 0.4, cfg["subtitle"], size=18, color=RGBColor(0xC9, 0xD2, 0xDA))
    people = []
    for i, m in enumerate(cfg["members"]):
        # Khoảng trắng không ngắt để một tên và MSSV của người đó không bị tách dòng.
        people.append((("  ·  " if i else "") + m["name"].replace(" ", " "), {"bold": True}))
        people.append((" " + (m["mssv"] or "MSSV ________"), {"color": RGBColor(0xC9, 0xD2, 0xDA)}))
    text(slide, M, 2.02, CW, 0.45, [people], size=15, color=WHITE)
    return h


def marked(s, base=None, hi=None):
    """Tách chuỗi có [[…]] thành các run; phần trong [[…]] tô đỏ đậm để chỉ chữ khác nhau."""
    base, hi = base or {}, hi or {"bold": True, "color": RED}
    runs = []
    for i, part in enumerate(s.replace("]]", "[[").split("[[")):
        if part:
            runs.append((part, {**base, **hi} if i % 2 else dict(base)))
    return runs


def heading(slide, y, title, sub=None, *, x=M, w=CW):
    """Tiêu đề một khối: chữ đậm 26pt, dòng phụ xám ngay dưới."""
    text(slide, x, y, w, 0.5, title, size=26, bold=True, name=f"Tiêu đề {title}")
    if not sub:
        return 0.55
    text(slide, x, y + 0.52, w, 0.4, sub, size=16, color=MUTED)
    return 0.95


def takeaway(slide, y, d):
    """Câu thông điệp một dòng ngay dưới tiêu đề; số MRR lấy từ config."""
    h = 0.95
    box(slide, M, y, 0.09, h, RED, rounded=False, name="Vạch thông điệp")
    m3 = d["m3"]
    text(slide, M + 0.3, y, CW - 0.3, h, [[
        (d["takeaway"] + " ", {}),
        (f"(MRR@5 = {mrr(m3['mrr_test_manual'])}).", {"bold": True, "color": RED}),
    ]], size=24, anchor=MSO_ANCHOR.MIDDLE, spacing=0, name="Câu thông điệp")
    return h


def example(slide, y, d):
    """Hình chính: một BibTeX entry thật ↔ Reference mô hình xếp hạng 1, kèm mức của từng đặc trưng."""
    ex = d["example"]
    h0 = heading(slide, y, "Một ca khó trong tập test",
                 f"Không ghi arXiv ID, lệch vài chữ, vẫn đúng hạng 1 trong {ex['candidates']} ứng viên "
                 f"(bài {ex['arxiv_id']}).")
    y += h0 + 0.15
    mid_w, h = 3.6, 3.3
    cw = (CW - mid_w - 0.5) / 2
    xs = [M, M + cw + 0.25 + mid_w + 0.25]
    cards = [
        ("BibTeX entry (M2)", ex["entry"]["key"], ex["entry"], [("Năm", ex["entry"]["year"]),
                                                              ("arXiv ID", ex["entry"]["id"])]),
        ("Reference hạng 1 (M1)", ex["ref"]["id"], ex["ref"], [("Năm", ex["ref"]["year"])]),
    ]
    for x, (kind, sub, item, extra) in zip(xs, cards):
        box(slide, x, y, cw, h, CARD, name=f"Thẻ {kind}")
        text(slide, x + 0.3, y + 0.2, cw - 0.6, 0.4, [[(kind + "  ", {"bold": True, "color": RED}),
             (sub, {"color": MUTED, "font": MONO_FONT, "size": 15})]], size=17)
        text(slide, x + 0.3, y + 0.75, cw - 0.6, 1.5, [marked(item["title"])], size=19, bold=False,
             spacing=0)
        lines = [[("Tác giả  ", {"color": MUTED})] + marked(item["authors"])]
        lines += [[(k + "  ", {"color": MUTED}), (v, {})] for k, v in extra]
        text(slide, x + 0.3, y + 1.95, cw - 0.6, 1.3, lines, size=15, spacing=3)
    # Cột giữa: mức của từng đặc trưng và điểm, chữ "thiếu" là một mức riêng (không bị phạt).
    mx = M + cw + 0.25
    rows = [[(f"{name}  ", {"bold": True}), (val, {"color": RED if "mức" in val else MUTED, "bold": True})]
            for name, val in ex["features"]]
    text(slide, mx, y + 0.1, mid_w, 1.8, rows, size=19, align=PP_ALIGN.CENTER, spacing=6,
         name="Mức đặc trưng")
    text(slide, mx, y + 1.8, mid_w, 0.35, "←  so từng cặp  →", size=15, color=MUTED, align=PP_ALIGN.CENTER)
    text(slide, mx, y + 2.15, mid_w, 1.15, [
        [("điểm " + so(ex["score"], 1), {"bold": True, "size": 26, "color": RED})],
        [(f"ứng viên hạng 2: {so(ex['runner_up_score'], 1)}", {"size": 15, "color": MUTED})],
        [("“thiếu” là mức riêng, không bị trừ", {"size": 14, "color": MUTED})],
    ], align=PP_ALIGN.CENTER, spacing=2, name="Điểm ví dụ")
    return h0 + 0.15 + h


def strip(slide, y, d):
    """Dải tổng quan một hàng: nguồn → 6 bảng theo milestone → dự đoán."""
    s, m1 = d["strip"], d["m1"]
    groups = [
        ("Nguồn", [("arXiv", "metadata, .tex"), ("Semantic Scholar", "trích dẫn")]),
        ("M1 · Crawl", [("papers", so(s["papers"])), ("references", so(s["references"]))]),
        ("M2 · Parser", [("elements", so(s["elements"] / 1e6, 2) + " tr"),
                         ("hierarchy", so(s["hierarchy"] / 1e6, 2) + " tr"),
                         ("bibtex", so(s["bibtex"] / 1e6, 2) + " tr")]),
        ("M3 · Ghép", [("predictions", "top-5 mỗi entry")]),
    ]
    tile_h, gap, arrow = 0.95, 0.12, 0.42
    n = sum(len(g[1]) for g in groups)
    tw = (CW - arrow * (len(groups) - 1) - gap * (n - len(groups))) / n
    x = M
    for gi, (name, tiles) in enumerate(groups):
        gw = len(tiles) * tw + (len(tiles) - 1) * gap
        text(slide, x, y, gw, 0.35, name, size=16, bold=True, color=MUTED, align=PP_ALIGN.CENTER)
        for ti, (t, v) in enumerate(tiles):
            tx = x + ti * (tw + gap)
            src = gi == 0
            box(slide, tx, y + 0.4, tw, tile_h, CARD if src else INK, name=f"Bảng {t}")
            text(slide, tx, y + 0.4, tw, tile_h, [
                [(t, {"font": BODY_FONT if src else MONO_FONT, "size": 16, "bold": True,
                      "color": INK if src else WHITE})],
                [(v, {"size": 15, "color": MUTED if src else RGBColor(0xC9, 0xD2, 0xDA)})],
            ], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, spacing=0)
        x += gw
        if gi < len(groups) - 1:
            text(slide, x, y + 0.4, arrow, tile_h, "→", size=26, color=RED, bold=True,
                 align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
            x += arrow
    note = (f"Crawl {so(m1['new_range_hours'], 1)} giờ một Range (bản đầu {so(m1['old_range_hours'], 1)} giờ) · "
            f"{so(d['m2']['parse_rate'], 1)}% Version có TeX thành cây Element "
            f"({so(d['m2']['versions_parsed'])}/{so(d['m2']['versions_with_tex'])})")
    text(slide, M, y + 0.4 + tile_h + 0.1, CW, 0.35, note, size=15, color=MUTED, align=PP_ALIGN.CENTER)
    return 0.4 + tile_h + 0.1 + 0.35


def fixes(slide, x, y, w, d):
    """Cột trái: ba bản sửa dữ liệu, mỗi milestone một mục (vấn đề và cách sửa → kết quả)."""
    h = heading(slide, y, "Dữ liệu sạch trước khi ghép", "Mỗi milestone một lỗi tốn công nhất",
                x=x, w=w)
    ty = y + h + 0.2
    for it in d["highlights"]["items"]:
        text(slide, x, ty, 0.75, 0.45, it["stage"], size=17, bold=True, color=WHITE, align=PP_ALIGN.CENTER,
             anchor=MSO_ANCHOR.MIDDLE, name=f"Nhãn {it['stage']}")
        slide.shapes[-1].fill.solid()
        slide.shapes[-1].fill.fore_color.rgb = INK
        text(slide, x + 0.95, ty, w - 0.95, 1.5, [
            [(it["title"], {"bold": True, "size": 19})],
            [(it["body"], {"size": 15, "color": MUTED})],
            [("→ " + it["result"], {"bold": True, "size": 17, "color": RED})],
        ], spacing=2)
        ty += 1.55
    return h + 0.2 + 3 * 1.55


def features(slide, x, y, w, d):
    """Cột phải: bảng 4 đặc trưng (cách tính, bằng chứng từ dữ liệu) và biểu đồ % cặp đúng theo tiêu đề."""
    feat = d["features"]
    h = heading(slide, y, "4 đặc trưng, mỗi đặc trưng có bằng chứng",
                f"Đo trên {so(feat['pairs'])} cặp entry–ứng viên của nhãn tay train", x=x, w=w)
    ty = y + h + 0.15
    rows = feat["rows"]
    th = 0.5 * (len(rows) + 1)
    tbl = slide.shapes.add_table(len(rows) + 1, 3, Inches(x), Inches(ty), Inches(w), Inches(th)).table
    widths = [1.25, 3.0, w - 4.25]
    for j, wd in enumerate(widths):
        tbl.columns[j].width = Inches(wd)
    for i, cells in enumerate([("Đặc trưng", "Cách tính", "Bằng chứng từ dữ liệu")] +
                              [(r["name"], r["calc"], r["why"]) for r in rows]):
        for j, val in enumerate(cells):
            c = tbl.cell(i, j)
            c.fill.solid()
            c.fill.fore_color.rgb = INK if i == 0 else (CARD if i % 2 else WHITE)
            c.margin_left = c.margin_right = Inches(0.08)
            c.margin_top = c.margin_bottom = Inches(0.03)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = c.text_frame
            tf.word_wrap = True
            r = tf.paragraphs[0].add_run()
            r.text = val
            r.font.size = Pt(14 if i else 15)
            r.font.name = BODY_FONT
            r.font.bold = i == 0 or j == 0
            r.font.color.rgb = WHITE if i == 0 else INK
    cy = ty + th + 0.25
    text(slide, x, cy, w, 0.35, "% cặp là cặp đúng theo mức trùng tiêu đề (0–5)", size=16, bold=True)
    rates = [round(100 * r) for r in feat["title_buckets"]["rate"]]
    data = CategoryChartData()
    data.categories = feat["title_buckets"]["labels"]
    data.add_series("Tỉ lệ cặp đúng", rates)
    ch_h = 1.9
    gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x), Inches(cy + 0.35), Inches(w),
                                Inches(ch_h), data)
    gf.name = "Biểu đồ đặc trưng tiêu đề"
    ch = gf.chart
    style_chart(ch, legend=False, size=14)
    color_series(ch, [LIGHT])
    ch.plots[0].gap_width = 55
    ch.value_axis.visible = False
    ch.value_axis.has_major_gridlines = False
    # Trục cố định 0–120: cột 100% cao như nhau ở mọi phần mềm và còn chỗ cho nhãn số phía trên.
    ch.value_axis.minimum_scale, ch.value_axis.maximum_scale = 0, 120
    for point, v in zip(ch.plots[0].series[0].points, rates):
        if v == max(rates):  # mọi mức đạt tỉ lệ cao nhất (mức 4 và 5 đều 100%) tô màu nhấn
            point.format.fill.solid()
            point.format.fill.fore_color.rgb = RED
    for point, v in zip(ch.plots[0].series[0].points, rates):
        dl = point.data_label
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
        dl.text_frame.text = so(v) + "%"
        run = dl.text_frame.paragraphs[0].runs[0]
        run.font.size, run.font.bold, run.font.color.rgb = Pt(14), True, INK
    return h + 0.15 + th + 0.25 + 0.35 + ch_h


def evaluation(slide, y, d):
    """Hàng đánh giá: MRR@5 chính (entry tay có đích), hai số phụ, ablation và thống kê nhãn."""
    m3, feat = d["m3"], d["features"]
    h = 2.7
    box(slide, M, y, CW, h, CARD, name="Đánh giá")
    text(slide, M + 0.3, y + 0.15, 6, 0.45, [[("Đánh giá trên tập test  ", {"bold": True, "size": 22}),
         ("MRR@5, chấm một lần", {"color": MUTED, "size": 15})]], size=22)
    cells = [
        (mrr(m3["mrr_test_manual"]), f"entry gán tay có đích ({m3['mrr_test_manual_n']})", 54, RED),
        (mrr(m3["mrr_test_manual_with_empty"]), f"tính cả nhãn tay rỗng ({m3['mrr_test_manual_with_empty_n']})",
         40, INK),
        (m3["mrr_no_id_n"].split()[0], "entry không ghi arXiv ID vẫn đúng hạng 1", 40, INK),
    ]
    cw = (CW - 0.6) / 3
    for i, (big, label, size, color) in enumerate(cells):
        cx = M + 0.3 + i * cw
        text(slide, cx, y + 0.6, cw - 0.2, 0.85, big, size=size, bold=True, color=color, anchor=MSO_ANCHOR.BOTTOM)
        text(slide, cx, y + 1.47, cw - 0.2, 0.35, label, size=15, color=MUTED)
    abl = next(r for r in feat["rows"] if r["name"] == "Tiêu đề")["ablation"]
    text(slide, M + 0.3, y + 1.9, CW - 0.6, 0.75, [[
        (f"{m3['model']}", {"bold": True}),
        (f" · bỏ đặc trưng tiêu đề: {mrr(abl)} (valid) · nhãn: {m3['manual_pubs']} bài tay, "
         f"{so(m3['auto_pubs'])} bài tự động (precision {so(m3['auto_precision'], 0)}%)", {}),
    ], [
        # Benchmark ngoài: trên dữ liệu nhóm mọi cấu hình đều 1,000, nên thêm một bộ nhiễu hơn để thấy vai trò từng tín hiệu.
        (f"Benchmark ngoài {m3['ext_name']}", {"bold": True}),
        (f" (cùng mô hình, {m3['ext_n']} truy vấn test): đầy đủ {mrr(m3['ext_full'])} · chỉ tiêu đề "
         f"{mrr(m3['ext_title_only'])} · bỏ tiêu đề {mrr(m3['ext_without_title'])}", {}),
    ]], size=14, color=INK, spacing=2)
    return h


def label_format(slide, y, labels):
    """Đề M3: định dạng nhãn phải được trình bày trên poster. Dải gọn, dòng CSV chữ đơn cách."""
    h = 1.2
    box(slide, M, y, CW, h, WHITE, name="Định dạng nhãn")
    slide.shapes[-1].line.color.rgb = RGBColor(0xC9, 0xCF, 0xD5)
    lw = 7.6
    text(slide, M + 0.25, y + 0.1, lw, 0.32, [[("Định dạng nhãn ", {"bold": True, "color": RED}),
         ("(CSV, chung cho nhãn tay và tự động)", {"color": MUTED, "size": 14})]], size=16)
    text(slide, M + 0.25, y + 0.47, lw, 0.5, [labels["columns"]] + labels["examples"], size=14,
         font=MONO_FONT, spacing=1)
    text(slide, M + lw + 0.4, y + 0.1, CW - lw - 0.65, h - 0.15, labels["notes"], size=14, color=MUTED,
         spacing=1)
    return h


def footer(slide, y, links):
    d = FOOTER_H
    items = [("Code", links["repo"]), ("Jupyter Book", links["book"]), ("Dataset", links["dataset"])]
    step = CW / 3
    for i, (label, url) in enumerate(items):
        qr(slide, url, M + i * step, y, d, label)


def build(cfg, out):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    prs.core_properties.title = cfg["header"]["title"]
    prs.core_properties.author = "Nhóm 3 KHDL24"
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # layout trống
    y = header(slide, cfg["header"]) + GAP
    y += takeaway(slide, y, cfg) + 0.35
    y += example(slide, y, cfg) + 0.4
    y += strip(slide, y, cfg) + 0.45
    lw = 6.6
    left = fixes(slide, M, y, lw, cfg)
    right = features(slide, M + lw + 0.5, y, CW - lw - 0.5, cfg)
    y += max(left, right) + 0.35
    y += evaluation(slide, y, cfg) + GAP
    y += label_format(slide, y, cfg["labels"]) + GAP
    if y + FOOTER_H > H - BOTTOM:
        raise ValueError(f"Nội dung tràn khổ A2: chân trang bắt đầu ở {y:.2f} in, khổ cao {H} in")
    footer(slide, y, cfg["links"])
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out)
    return y


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=Path("configs/poster.json"))
    parser.add_argument("--out", type=Path, default=Path("outputs/poster/poster-a2.pptx"))
    args = parser.parse_args(argv)
    footer_y = build(json.loads(args.config.read_text(encoding="utf-8")), args.out)
    print(json.dumps({"out": str(args.out), "footer_y_in": round(footer_y, 2), "page_h_in": H}))


if __name__ == "__main__":
    main()
