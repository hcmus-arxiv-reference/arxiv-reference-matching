"""Dựng poster A2 dọc (.pptx một trang) từ số liệu trong configs/poster.json.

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
HEAD = 0.8                   # từ đỉnh mục tới nội dung (chỗ cho tiêu đề mục)
TABLE_H = 2.6                # chiều cao thật của bảng đặc trưng (PowerPoint tự giãn dòng theo chữ)
FOOTER_H = 0.85              # cạnh mã QR ở chân trang
BOTTOM = 0.25                # lề dưới

INK = RGBColor(0x1C, 0x27, 0x33)      # màu chủ đạo (nền header, chữ)
RED = RGBColor(0xB3, 0x1B, 0x1B)      # màu nhấn, lấy từ nhận diện arXiv
SLATE = RGBColor(0x4E, 0x6E, 0x7A)    # màu phụ cho chuỗi thứ hai của biểu đồ
MUTED = RGBColor(0x5B, 0x66, 0x70)
CARD = RGBColor(0xF1, 0xF3, 0xF5)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
HEAD_FONT, BODY_FONT, MONO_FONT = "Cambria", "Calibri", "Consolas"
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


def section_title(slide, y, number, title, note):
    """Tiêu đề mục: số trong vòng tròn đỏ (motif lặp lại), tên mục, ghi chú nhỏ bên phải."""
    d = 0.62
    circle = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(M), Inches(y), Inches(d), Inches(d))
    circle.fill.solid()
    circle.fill.fore_color.rgb = RED
    circle.line.fill.background()
    circle.shadow.inherit = False
    tf = circle.text_frame
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, 0)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = str(number)
    r.font.size, r.font.bold, r.font.name, r.font.color.rgb = Pt(28), True, HEAD_FONT, WHITE
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    text(slide, M + d + 0.25, y - 0.02, 9.5, d, title, size=36, bold=True, font=HEAD_FONT,
         anchor=MSO_ANCHOR.MIDDLE)
    # Ghi chú hẹp, tối đa hai dòng, để không đè tiêu đề mục dài (mục 2).
    nw = 4.6
    text(slide, W - M - nw, y, nw, d, note, size=14, color=MUTED, align=PP_ALIGN.RIGHT,
         anchor=MSO_ANCHOR.MIDDLE, spacing=0)


def stat(slide, x, y, w, h, big, label, *, big_color=RED, fill=CARD):
    box(slide, x, y, w, h, fill)
    pad = 0.25
    text(slide, x + pad, y + 0.1, w - 2 * pad, 0.62, big, size=36, bold=True, color=big_color,
         font=HEAD_FONT, anchor=MSO_ANCHOR.BOTTOM)
    text(slide, x + pad, y + 0.76, w - 2 * pad, h - 0.82, label, size=15, color=MUTED, spacing=0)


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


def chart_title(slide, x, y, w, title):
    text(slide, x, y, w, 0.45, title, size=19, bold=True)


def qr(slide, url, x, y, d, label):
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="png", scale=12, border=1, dark="1C2733")
    buf.seek(0)
    pic = slide.shapes.add_picture(buf, Inches(x), Inches(y), Inches(d), Inches(d))
    pic.name = f"QR {label}"
    text(slide, x + d + 0.2, y, CW / 3 - d - 0.4, d, [[(label, {"bold": True, "size": 18})],
                                         [(url.split("//", 1)[1].rstrip("/"), {"size": 12, "color": MUTED})]],
         anchor=MSO_ANCHOR.MIDDLE)


def header(slide, cfg):
    h = 3.1
    box(slide, 0, 0, W, h, INK, rounded=False, name="Header")
    text(slide, M, 0.3, CW, 1.5, cfg["title"].split("\n"), size=46, bold=True, color=WHITE, font=HEAD_FONT,
         anchor=MSO_ANCHOR.TOP, spacing=0)
    text(slide, M, 1.9, CW, 0.45, cfg["subtitle"], size=21, color=RGBColor(0xC9, 0xD2, 0xDA))
    people = []
    for i, m in enumerate(cfg["members"]):
        # Khoảng trắng không ngắt để một tên và MSSV của người đó không bị tách dòng.
        people.append((("   ·   " if i else "") + m["name"].replace(" ", "\u00a0"), {"bold": True}))
        people.append(("\u00a0" + (m["mssv"] or "MSSV\u00a0________"), {"color": RGBColor(0xC9, 0xD2, 0xDA)}))
    text(slide, M, 2.4, CW, 0.65, [people], size=16, color=WHITE)
    return h


def pipeline(slide, y, d):
    """Dải bốn bước M1 → M2 → M3 → dataset, mỗi bước một con số chính."""
    steps = [
        ("M1 · Thu thập", f"{so(d['m1']['assigned'])} bài", f"{so(d['m1']['versions'])} Version, source LaTeX + Reference S2"),
        ("M2 · Parser", f"{so(d['m2']['elements_after'] / 1e6, 2)} triệu", "Element sau khử trùng lặp giữa các Version"),
        ("M3 · Matching", f"{so(d['m3']['manual_entries'] + d['m3']['auto_rows'])}", "BibTeX entry có nhãn (tay + tự động)"),
        ("Dataset", "6 bảng", "Parquet chia shard, public trên Hugging Face"),
    ]
    arrow = 0.42
    w = (CW - 3 * arrow) / 4
    h = 1.3
    for i, (label, big, sub) in enumerate(steps):
        x = M + i * (w + arrow)
        box(slide, x, y, w, h, CARD, name=f"Bước {label}")
        text(slide, x + 0.25, y + 0.1, w - 0.5, 0.35, label, size=16, bold=True, color=MUTED)
        text(slide, x + 0.25, y + 0.36, w - 0.5, 0.55, big, size=30, bold=True, color=INK, font=HEAD_FONT)
        text(slide, x + 0.25, y + 0.86, w - 0.5, 0.42, sub, size=13, color=MUTED, spacing=0)
        if i < 3:
            a = slide.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(x + w + 0.1), Inches(y + h / 2 - 0.22),
                                       Inches(arrow - 0.2), Inches(0.44))
            a.fill.solid()
            a.fill.fore_color.rgb = RED
            a.line.fill.background()
            a.shadow.inherit = False
    return h


def section_m1(slide, y, m1):
    section_title(slide, y, 1, "Thu thập: một Engine cho 5 Range",
                  "Colab CPU, mỗi Range một phiên; số liệu từ Book M1")
    top = y + HEAD
    sw, sh = 3.2, 1.3
    stats = [
        (pct(m1["complete"], m1["assigned"]), "Publication hoàn chỉnh\n" + f"{so(m1['complete'])}/{so(m1['assigned'])}"),
        (pct(m1["versions_tex"], m1["versions"]), "Version có source TeX"),
        (so(m1["references_rows"]), "Reference có arXiv ID\n" + f"(trong {so(m1['s2_rows'])} dòng S2)"),
        (so(m1["total_hours"], 1) + " giờ", "tổng thời gian chạy\n(cộng 5 Range trên Colab)"),
    ]
    for i, (big, label) in enumerate(stats):
        stat(slide, M + (i % 2) * (sw + 0.25), top + (i // 2) * (sh + 0.25), sw, sh, big, label)
    cx = M + 2 * sw + 0.25 + 0.5
    cw = W - M - cx
    wait = [r["versions"] * m1["request_gap_s"] / 3600 for r in m1["ranges"]]
    share = sum(wait) / sum(r["hours"] for r in m1["ranges"])
    chart_title(slide, cx, top - 0.05, cw, f"{so(100 * share)}% thời gian là chờ bắt buộc 3,1 giây giữa hai request arXiv")
    data = CategoryChartData()
    data.categories = [r["range"] for r in m1["ranges"]]
    data.add_series("Chờ bắt buộc (Version × 3,1 s)", [round(v, 2) for v in wait])
    data.add_series("Phần còn lại", [round(r["hours"] - v, 2) for r, v in zip(m1["ranges"], wait)])
    gf = slide.shapes.add_chart(XL_CHART_TYPE.BAR_STACKED, Inches(cx), Inches(top + 0.4), Inches(cw), Inches(2.45), data)
    gf.name = "Biểu đồ giờ chạy M1"
    ch = gf.chart
    style_chart(ch, size=14)
    color_series(ch, [INK, SLATE])
    ch.plots[0].gap_width = 45
    ch.value_axis.maximum_scale = 14
    ch.value_axis.major_unit = 2
    ch.value_axis.has_title = True
    ch.value_axis.axis_title.text_frame.text = "giờ trên Colab CPU"
    ch.value_axis.axis_title.text_frame.paragraphs[0].runs[0].font.size = Pt(13)
    note_y = top + 2 * sh + 0.25 + 0.25
    text(slide, M, note_y, CW, 0.75, [[
        ("Điểm khác biệt. ", {"bold": True, "color": RED}),
        ("Mỗi thành viên tự viết một crawler, rồi nhóm ghép cách làm tốt nhất của từng Stage vào một Engine. "
         "Đọc metadata từ snapshot arXiv và lấy References theo lô qua /paper/batch: một Range giảm từ "
         f"{so(m1['old_range_hours'], 1)} xuống {so(m1['new_range_hours'], 1)} giờ. "
         f"Bỏ hình giảm {so(m1['size_cut_min'], 1)}–{so(m1['size_cut_max'], 1)}% dung lượng mỗi bài.", {})]],
         size=16)
    return note_y + 0.7 - y


def section_m2(slide, y, m2):
    section_title(slide, y, 2, "Parser: cây phân cấp và khử trùng lặp",
                  "5 Range, commit f1972ad; số liệu từ Book M2")
    top = y + HEAD
    cw = 7.3
    chart_title(slide, M, top - 0.05, cw, "Khử trùng lặp giữa các Version (triệu dòng)")
    data = CategoryChartData()
    data.categories = ["Element", "BibTeX entry"]
    data.add_series("Trước (mọi Version)", [round(m2["elements_before"] / 1e6, 2), round(m2["bibtex_before"] / 1e6, 2)])
    data.add_series("Sau khử trùng lặp", [round(m2["elements_after"] / 1e6, 2), round(m2["bibtex_after"] / 1e6, 2)])
    gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(M), Inches(top + 0.4), Inches(cw), Inches(2.4), data)
    gf.name = "Biểu đồ khử trùng lặp M2"
    ch = gf.chart
    style_chart(ch, size=14)
    color_series(ch, [SLATE, RED])
    plot = ch.plots[0]
    plot.gap_width = 60
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format = '0.00'
    dl.number_format_is_linked = False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.size = Pt(14)
    rx = M + cw + 0.5
    rw = W - M - rx
    stat(slide, rx, top, rw / 2 - 0.12, 1.3, so(m2["parse_rate"], 1) + "%",
         f"Version TeX parse được\n{so(m2['versions_parsed'])}/{so(m2['versions_with_tex'])}")
    stat(slide, rx + rw / 2 + 0.12, top, rw / 2 - 0.12, 1.3,
         "−" + so(100 * (1 - m2["elements_after"] / m2["elements_before"])) + "%",
         "Element nhờ dùng chung\nelement_id giữa Version", big_color=INK)
    bullets = [
        [("element_id băm theo cây con: ", {"bold": True}),
         ("hai cây con giống hệt sau chuẩn hóa nhận cùng id, nên khử trùng lặp là hợp tập.", {})],
        [("Khôi phục bibliography: ", {"bold": True}),
         ("lấy lại .bib/.bbl mà M1 đã lọc, không sửa dữ liệu thô.", {})],
        [("Sửa theo traceback: ", {"bold": True}),
         (f"{so(m2['versions_parsed_before'])} → {so(m2['versions_parsed'])} Version parse được; "
          f"còn {so(m2['failed'])} lỗi do giới hạn của cách đọc tĩnh.", {})],
    ]
    text(slide, rx, top + 1.5, rw, 1.5, bullets, size=16, spacing=5)
    return HEAD + 2.8


def section_m3(slide, y, m3, feat, labels):
    section_title(slide, y, 3, "Matching: xếp hạng Reference",
                  "nhãn trên HF nhóm, mô hình ở PR #89")
    top = y + HEAD
    cards = [
        ("Nhãn tay", f"{m3['manual_pubs']} bài · {so(m3['manual_entries'])} entry",
         f"{so(m3['manual_pairs'])} cặp khớp, {so(m3['manual_empty'])} entry không có Reference (nhãn rỗng hợp lệ)"),
        ("Nhãn tự động", f"{so(m3['auto_pubs'])} bài · {so(m3['auto_rows'])} dòng",
         f"Matcher luật, đo trên {m3['auto_eval_entries']} entry tay: precision {so(m3['auto_precision'], 2)}%, "
         f"recall {so(m3['auto_recall'], 2)}%"),
        ("Chia theo Publication", "train / valid / test",
         " · ".join(f"{s['partition']} {s['manual']}+{s['auto']}" for s in m3["splits"]) + " (tay + tự động)"),
    ]
    cw = (CW - 2 * 0.3) / 3
    ch_ = 1.3
    for i, (label, big, sub) in enumerate(cards):
        x = M + i * (cw + 0.3)
        box(slide, x, top, cw, ch_, CARD)
        text(slide, x + 0.25, top + 0.12, cw - 0.5, 0.35, label, size=16, bold=True, color=MUTED)
        text(slide, x + 0.25, top + 0.42, cw - 0.5, 0.5, big, size=24, bold=True, font=HEAD_FONT)
        text(slide, x + 0.25, top + 0.84, cw - 0.5, 0.45, sub, size=13, color=MUTED, spacing=0)

    # Đặc trưng: bảng lý do bên trái, phân tích tỉ lệ cặp đúng theo mức bên phải.
    fy = top + ch_ + 0.3
    tw = 9.0
    chart_title(slide, M, fy, tw, "4 đặc trưng cho mỗi cặp (entry, Reference cùng bài)")
    rows = feat["rows"]
    tbl = slide.shapes.add_table(len(rows) + 1, 4, Inches(M), Inches(fy + 0.45), Inches(tw), Inches(TABLE_H)).table
    widths = [1.15, 2.6, 3.95, 1.3]
    for j, wd in enumerate(widths):
        tbl.columns[j].width = Inches(wd)
    # Cột cuối là ablation: MRR@5 trên pool tay của valid khi bỏ riêng đặc trưng đó.
    head = ["Đặc trưng", "Cách tính", "Vì sao (đo trên train)", "Bỏ đi: MRR tay"]
    for j, h_ in enumerate(head):
        _cell(tbl.cell(0, j), h_, bold=True, color=WHITE, fill=INK)
    for i, r in enumerate(rows, start=1):
        fill = CARD if i % 2 else WHITE
        for j, key in enumerate(("name", "calc", "why")):
            _cell(tbl.cell(i, j), r[key], bold=(j == 0), fill=fill)
        value = r.get("ablation")
        _cell(tbl.cell(i, 3), mrr(value), bold=value is not None, fill=fill,
              color=INK if value is not None else MUTED)
    cx = M + tw + 0.45
    cwid = W - M - cx
    base = feat["positives"] / feat["pairs"]
    chart_title(slide, cx, fy, cwid, f"Tỉ lệ cặp đúng theo mức (cơ sở {so(100 * base, 1)}%)")
    data = CategoryChartData()
    data.categories = feat["title_buckets"]["labels"]
    data.add_series("Tiêu đề", feat["title_buckets"]["rate"])
    data.add_series("Tác giả", feat["author_buckets"]["rate"])
    gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(cx), Inches(fy + 0.4), Inches(cwid), Inches(TABLE_H + 0.05), data)
    gf.name = "Biểu đồ đặc trưng M3"
    chart = gf.chart
    style_chart(chart, size=14)
    color_series(chart, [RED, SLATE])
    chart.plots[0].gap_width = 70
    chart.value_axis.tick_labels.number_format = '0%'
    chart.value_axis.tick_labels.number_format_is_linked = False
    chart.value_axis.maximum_scale = 1.0
    chart.value_axis.major_unit = 0.25
    chart.category_axis.has_title = True
    chart.category_axis.axis_title.text_frame.text = "mức Jaccard (0 = không trùng, 5 = trùng hết)"
    chart.category_axis.axis_title.text_frame.paragraphs[0].runs[0].font.size = Pt(13)

    # Hàng cuối: định dạng nhãn (đề yêu cầu trình bày trên poster) bên trái; mô hình và MRR@5 bên phải.
    my = fy + 0.45 + TABLE_H + 0.25
    rh = 2.4
    lw = 7.0
    box(slide, M, my, lw, rh, CARD, name="Định dạng nhãn")
    text(slide, M + 0.25, my + 0.12, lw - 0.5, 0.35, [[("Định dạng nhãn ", {"bold": True, "color": RED}),
         ("(CSV, cùng cho nhãn tay và tự động)", {"color": MUTED, "size": 14})]], size=16)
    mono_h = 0.21 * (1 + len(labels["examples"]))
    text(slide, M + 0.25, my + 0.5, lw - 0.5, mono_h, [labels["columns"]] + labels["examples"],
         size=12, font=MONO_FONT, spacing=1)
    ny = my + 0.5 + mono_h + 0.08
    text(slide, M + 0.25, ny, lw - 0.5, my + rh - 0.08 - ny, labels["notes"], size=12, color=MUTED, spacing=2)

    rx = M + lw + 0.3
    rw = W - M - rx
    text(slide, rx, my, rw, 0.7, [
        [("Mô hình. ", {"bold": True, "color": RED}), (m3["model"] + f" (MRR@5 {mrr(m3['mrr_valid'])}, "
         f"{m3['mrr_valid_n']}); xếp hạng Reference cùng bài, lấy top 5.", {})],
        [("Không dùng LLM hay mô hình pretrained.", {"color": MUTED, "size": 13})],
    ], size=14, spacing=2)
    text(slide, rx, my + 0.74, rw, 0.32, "MRR@5 trên test (chấm một lần sau khi chốt mô hình trên valid)",
         size=15, bold=True)
    sy = my + 1.1
    sh = rh - 1.1
    sw = (rw - 2 * 0.25) / 3
    # Số chính là phần nhãn tay: nhãn tự động dùng chính tín hiệu tiêu đề và ID của ranker.
    stat(slide, rx, sy, sw, sh, mrr(m3["mrr_test_manual"]), f"nhãn tay\n{m3['mrr_test_manual_n']} entry có đích")
    no_id = m3.get("mrr_no_id")
    stat(slide, rx + sw + 0.25, sy, sw, sh, mrr(no_id, blank="—"),
         "tay, không có arXiv ID\n" + (m3.get("mrr_no_id_n") or PENDING),
         big_color=INK if no_id is not None else MUTED)
    stat(slide, rx + 2 * (sw + 0.25), sy, sw, sh, mrr(m3["mrr_test_with_empty"]),
         f"tay + tự động, kể cả\nentry rỗng {m3['mrr_test_with_empty_n']}", big_color=INK)
    return my + rh - y


def _cell(cell, value, *, bold=False, color=INK, fill=WHITE, size=13):
    cell.fill.solid()
    cell.fill.fore_color.rgb = fill
    cell.margin_left = cell.margin_right = Inches(0.1)
    cell.margin_top = cell.margin_bottom = Inches(0.04)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    r = p.add_run()
    r.text = value
    r.font.size, r.font.bold, r.font.name, r.font.color.rgb = Pt(size), bold, BODY_FONT, color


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
    y += pipeline(slide, y, cfg) + GAP
    y += section_m1(slide, y, cfg["m1"]) + GAP
    y += section_m2(slide, y, cfg["m2"]) + GAP
    y += section_m3(slide, y, cfg["m3"], cfg["features"], cfg["labels"]) + GAP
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
