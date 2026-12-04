"""Dựng poster A2 dọc (.pptx một trang) từ số liệu trong configs/poster.json.

Bố cục (thông điệp "dữ liệu sạch → ghép đúng"), đọc từ trên xuống:
tiêu đề, câu thông điệp, ba thẻ milestone (số chính, bảng sinh ra, bản sửa dữ liệu; mỗi milestone một màu),
một ca khó có thật (BibTeX entry ↔ Reference hạng 1, mức từng đặc trưng), 4 đặc trưng kèm bằng chứng và
biểu đồ cột, dải đánh giá MRR@5 nền tối, định dạng nhãn (đề M3 yêu cầu trình bày trên poster) và mã QR.

python -m scripts.build_poster --out outputs/poster/poster-a2.pptx

Mọi con số nằm ở configs/poster.json kèm nguồn (trang Book, PR, revision HF); script chỉ dàn trang.
Biểu đồ vẽ bằng hình khối (không dùng chart) để PowerPoint, Keynote và bản in hiện giống nhau;
QR trỏ tới repo, Book và dataset.
Không gọi mạng, không đọc dữ liệu thô.
"""
import argparse
import io
import json
from pathlib import Path

import segno
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

# Khổ A2 dọc: 420 × 594 mm.
W, H = 16.535, 23.386
M = 0.75                     # lề trái/phải
CW = W - 2 * M               # bề rộng nội dung
GAP = 0.3                    # khoảng cách giữa các mục
FOOTER_H = 1.6               # hàng cuối: định dạng nhãn và mã QR
BOTTOM = 0.3                 # lề dưới

INK = RGBColor(0x17, 0x22, 0x2D)      # chữ chính, nền header và dải đánh giá
RED = RGBColor(0xB3, 0x1B, 0x1B)      # màu nhấn, lấy từ nhận diện arXiv; cũng là màu M3
TEAL = RGBColor(0x0B, 0x7A, 0x75)     # màu M1
BLUE = RGBColor(0x2F, 0x55, 0xB8)     # màu M2
STAGE = {"M1": TEAL, "M2": BLUE, "M3": RED}
MUTED = RGBColor(0x5B, 0x66, 0x70)
LINE = RGBColor(0xD6, 0xDB, 0xE1)
CARD = RGBColor(0xF2, 0xF4, 0xF7)
BAR = RGBColor(0xB9, 0xC2, 0xCC)      # cột không nhấn trong biểu đồ
SOFT = RGBColor(0xB8, 0xC4, 0xCF)     # chữ phụ trên nền tối
CORAL = RGBColor(0xFF, 0x8A, 0x80)    # số chính trên nền tối
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
HEAD_FONT = BODY_FONT = "Arial"   # một họ chữ cho cả poster
MONO_FONT = "Courier New"         # có sẵn trên cả Windows và macOS (Consolas không có trên Mac)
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


def box(slide, x, y, w, h, fill, *, rounded=True, line=None, name=None, radius=0.18):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,
                                   Inches(x), Inches(y), Inches(w), Inches(h))
    if rounded:
        shape.adjustments[0] = min(0.5, radius / min(w, h))
    if fill is None:
        shape.fill.background()
    else:
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line
        shape.line.width = Pt(1.25)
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


def marked(s, base=None, hi=None):
    """Tách chuỗi có [[…]] thành các run; phần trong [[…]] tô đỏ đậm để chỉ chữ khác nhau."""
    base, hi = base or {}, hi or {"bold": True, "color": RED}
    runs = []
    for i, part in enumerate(s.replace("]]", "[[").split("[[")):
        if part:
            runs.append((part, {**base, **hi} if i % 2 else dict(base)))
    return runs


def heading(slide, y, title, sub=None, *, x=M, w=CW, color=INK):
    """Tiêu đề một khối: vạch màu ngắn, chữ đậm 30pt, dòng phụ xám bên phải cùng hàng."""
    box(slide, x, y + 0.08, 0.12, 0.42, color, rounded=False, name=f"Vạch {title}")
    text(slide, x + 0.28, y, w - 0.28, 0.6, [[(title, {"bold": True, "size": 30}),
              ("   " + sub if sub else "", {"size": 17, "color": MUTED})]], anchor=MSO_ANCHOR.TOP,
              name=f"Tiêu đề {title}")
    return 0.64


def header(slide, cfg):
    h = 2.68
    box(slide, 0, 0, W, h, INK, rounded=False, name="Header")
    # Ba vạch màu milestone ở mép dưới header: nhận diện M1/M2/M3 dùng suốt poster.
    for i, c in enumerate((TEAL, BLUE, RED)):
        box(slide, i * W / 3, h - 0.12, W / 3, 0.12, c, rounded=False, name=f"Vạch header {i + 1}")
    text(slide, M, 0.28, CW, 1.4, cfg["title"].split("\n"), size=42, bold=True, color=WHITE,
         font=HEAD_FONT, spacing=0)
    text(slide, M, 1.72, CW, 0.35, cfg["subtitle"], size=17, color=SOFT)
    people = []
    for i, m in enumerate(cfg["members"]):
        # Khoảng trắng không ngắt để một tên và MSSV của người đó không bị tách dòng.
        people.append((("  ·  " if i else "") + m["name"].replace(" ", " "), {"bold": True}))
        people.append((" " + (m["mssv"] or "MSSV ________"), {"color": SOFT}))
    text(slide, M, 2.1, CW, 0.35, [people], size=15, color=WHITE)
    return h


def takeaway(slide, y, d):
    """Câu thông điệp ngay dưới header; số MRR lấy từ config."""
    h = 0.95
    m3 = d["m3"]
    text(slide, M, y, CW, h, [[
        (d["takeaway"] + " ", {}),
        (f"(MRR@5 = {mrr(m3['mrr_test_manual'])})", {"bold": True, "color": RED}),
    ]], size=27, anchor=MSO_ANCHOR.MIDDLE, spacing=0, name="Câu thông điệp")
    return h


def chip(slide, x, y, w, name, value, color):
    """Một bảng của dataset: tên chữ đơn cách trên nền màu milestone, số dòng bên dưới."""
    box(slide, x, y, w, 0.92, color, name=f"Bảng {name}", radius=0.12)
    size = 17 if w > 1.6 else 15  # thẻ có 3 bảng hẹp hơn: thu chữ để "hierarchy" không chạm mép
    text(slide, x, y, w, 0.92, [[(name, {"font": MONO_FONT, "bold": True, "size": size, "color": WHITE})],
                                [(value, {"size": 16, "color": WHITE})]],
         align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, spacing=0)


def milestones(slide, y, d):
    """Ba thẻ M1 → M2 → M3: số chính, bảng sinh ra, bản sửa dữ liệu tốn công nhất."""
    m1, m2, m3, s = d["m1"], d["m2"], d["m3"], d["strip"]
    fx = {it["stage"]: it for it in d["highlights"]["items"]}
    h0 = heading(slide, y, "Dữ liệu sạch qua ba milestone", "mỗi milestone: kết quả · bảng sinh ra · lỗi tốn công nhất")
    y += h0 + 0.1
    cards = [
        ("M1", "Thu thập", so(100 * m1["complete"] / m1["assigned"], 1) + "%",
         f"{so(m1['complete'])}/{so(m1['assigned'])} bài hoàn chỉnh",
         f"Crawl {so(m1['new_range_hours'], 1)} giờ/Range, bản đầu {so(m1['old_range_hours'], 1)} giờ",
         [("papers", so(s["papers"])), ("references", so(s["references"]))]),
        ("M2", "Parser", so(m2["parse_rate"], 1) + "%",
         f"Version TeX thành cây ({so(m2['versions_parsed'])}/{so(m2['versions_with_tex'])})",
         f"Element {so(m2['elements_before'] / 1e6, 1)} → {so(m2['elements_after'] / 1e6, 2)} tr sau khử trùng lặp",
         [("elements", so(s["elements"] / 1e6, 2) + " tr"), ("hierarchy", so(s["hierarchy"] / 1e6, 2) + " tr"),
          ("bibtex", so(s["bibtex"] / 1e6, 2) + " tr")]),
        ("M3", "Ghép", so(m3["manual_pubs"] + m3["auto_pubs"]),
         f"bài có nhãn: {m3['manual_pubs']} tay + {so(m3['auto_pubs'])} tự động",
         f"Nhãn tự động: precision {so(m3['auto_precision'], 0)}%, recall {so(m3['auto_recall'], 1)}%",
         [("predictions", "top-5 mỗi entry")]),
    ]
    arrow, ch = 0.42, 5.25
    cw = (CW - 2 * arrow) / 3
    for i, (st, name, big, big_cap, note, tables) in enumerate(cards):
        x = M + i * (cw + arrow)
        c = STAGE[st]
        box(slide, x, y, cw, ch, CARD, name=f"Thẻ {st}")
        box(slide, x, y, cw, 0.62, c, name=f"Đầu thẻ {st}", radius=0.18)
        box(slide, x, y + 0.4, cw, 0.22, c, rounded=False, name=f"Đầu thẻ vuông {st}")
        text(slide, x + 0.3, y, cw - 0.6, 0.62, [[(f"{st}  ", {"bold": True}), (name, {})]], size=22,
             color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
        ix, iw = x + 0.3, cw - 0.6
        text(slide, ix, y + 0.68, iw, 0.9, big, size=54, bold=True, color=c, anchor=MSO_ANCHOR.BOTTOM, spacing=0)
        text(slide, ix, y + 1.6, iw, 0.62, [[(big_cap, {"bold": True, "size": 16})],
                                             [(note, {"size": 15, "color": MUTED})]], spacing=1)
        n = len(tables)
        gw = (iw - 0.12 * (n - 1)) / n
        for j, (t, v) in enumerate(tables):
            chip(slide, ix + j * (gw + 0.12), y + 2.38, gw, t, v, c)
        box(slide, ix, y + 3.45, iw, 0.02, LINE, rounded=False, name=f"Kẻ {st}")
        it = fx[st]
        text(slide, ix, y + 3.55, iw, 1.65, [
            [("BẢN SỬA DỮ LIỆU", {"bold": True, "size": 14, "color": c})],
            [(it["title"], {"bold": True, "size": 18})],
            [(it["body"], {"size": 14, "color": MUTED})],
            [("→ " + it["result"], {"bold": True, "size": 15, "color": c})],
        ], spacing=1)
        if i < 2:
            text(slide, x + cw, y + 2.38, arrow, 0.92, "→", size=30, bold=True, color=INK,
                 align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    return h0 + 0.1 + ch


def example(slide, y, d):
    """Một BibTeX entry thật ↔ Reference mô hình xếp hạng 1, kèm mức của từng đặc trưng."""
    ex = d["example"]
    h0 = heading(slide, y, "Một ca khó trong tập test",
                 f"không ghi arXiv ID, lệch vài chữ, vẫn đúng hạng 1 trong {ex['candidates']} ứng viên",
                 color=RED)
    y += h0 + 0.1
    mid_w, h = 3.7, 3.05
    cw = (CW - mid_w) / 2
    cards = [
        (M, BLUE, "BibTeX entry · M2", ex["entry"]["key"], ex["entry"],
         [("Năm", ex["entry"]["year"]), ("arXiv ID", ex["entry"]["id"])]),
        (M + cw + mid_w, TEAL, "Reference hạng 1 · M1", ex["ref"]["id"], ex["ref"], [("Năm", ex["ref"]["year"])]),
    ]
    for x, c, kind, sub, item, extra in cards:
        box(slide, x, y, cw, h, WHITE, line=LINE, name=f"Thẻ {kind}")
        box(slide, x, y, 0.12, h, c, rounded=False, name=f"Viền {kind}")
        text(slide, x + 0.4, y + 0.22, cw - 0.65, 0.4, [[(kind + "   ", {"bold": True, "color": c}),
             (sub, {"color": MUTED, "font": MONO_FONT, "size": 15})]], size=17)
        text(slide, x + 0.4, y + 0.72, cw - 0.65, 1.2, [marked(item["title"])], size=20, spacing=0)
        lines = [[("Tác giả  ", {"color": MUTED})] + marked(item["authors"])]
        lines += [[(k + "  ", {"color": MUTED}), (v, {})] for k, v in extra]
        text(slide, x + 0.4, y + 1.85, cw - 0.65, 1.05, lines, size=15, spacing=2)
    # Cột giữa: mức của từng đặc trưng (viên thuốc) và điểm; "thiếu" là một mức riêng, không bị phạt.
    mx = M + cw + 0.3
    pw = mid_w - 0.6
    for k, (name, val) in enumerate(ex["features"]):
        hit = "mức" in val
        py = y + 0.05 + k * 0.5
        box(slide, mx, py, pw, 0.42, RED if hit else CARD, name=f"Mức {name}", radius=0.21)
        text(slide, mx + 0.2, py, pw - 0.4, 0.42, [[(name, {"bold": True}), ("  " + val, {})]], size=16,
             color=WHITE if hit else MUTED, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    text(slide, M + cw, y + 2.0, mid_w, 0.95, [
        [("điểm " + so(ex["score"], 1), {"bold": True, "size": 28, "color": RED})],
        [(f"ứng viên hạng 2: {so(ex['runner_up_score'], 1)}", {"size": 15, "color": MUTED})],
        [("“thiếu” là mức riêng, không bị trừ", {"size": 14, "color": MUTED})],
    ], align=PP_ALIGN.CENTER, spacing=0, name="Điểm ví dụ")
    return h0 + 0.1 + h


def features(slide, y, d):
    """4 đặc trưng: cách tính và một số bằng chứng lớn; bên phải biểu đồ cột % cặp đúng theo mức tiêu đề."""
    feat = d["features"]
    h0 = heading(slide, y, "4 đặc trưng, mỗi đặc trưng có bằng chứng",
                 f"đo trên {so(feat['pairs'])} cặp entry–ứng viên của nhãn tay train")
    y += h0 + 0.1
    lw = 8.9
    rh = 0.74
    for i, r in enumerate(feat["rows"]):
        ry = y + i * rh
        if i:
            box(slide, M, ry - 0.03, lw, 0.02, LINE, rounded=False, name=f"Kẻ đặc trưng {i}")
        text(slide, M, ry + 0.06, 3.7, rh - 0.1, [[(r["name"], {"bold": True, "size": 20})],
             [(r["calc"], {"size": 14, "color": MUTED})]], spacing=0)
        text(slide, M + 3.75, ry + 0.06, lw - 3.75, rh - 0.1, [[(r["big"], {"bold": True, "size": 24, "color": RED})],
             [(r["cap"], {"size": 14, "color": MUTED})]], spacing=0)
    th = rh * len(feat["rows"])
    # Biểu đồ cột vẽ bằng hình khối.
    cx = M + lw + 0.55
    cw = CW - lw - 0.55
    box(slide, cx, y, cw, th, CARD, name="Nền biểu đồ")
    text(slide, cx + 0.3, y + 0.18, cw - 0.6, 0.65, [[("% cặp là cặp đúng", {"bold": True, "size": 18})],
         [("theo mức trùng tiêu đề (0 = khác hẳn, 5 = trùng)", {"size": 14, "color": MUTED})]], spacing=0)
    rates = [round(100 * r) for r in feat["title_buckets"]["rate"]]
    labels = feat["title_buckets"]["labels"]
    base = y + th - 0.45
    top = y + 1.2
    n = len(rates)
    slot = (cw - 0.6) / n
    bw = slot * 0.62
    for k, (lab, v) in enumerate(zip(labels, rates)):
        bx = cx + 0.3 + k * slot + (slot - bw) / 2
        bh = max(0.04, (base - top) * v / 100)
        hi = v == max(rates)
        box(slide, bx, base - bh, bw, bh, RED if hi else BAR, rounded=False, name=f"Cột mức {lab}")
        text(slide, bx - 0.2, base - bh - 0.36, bw + 0.4, 0.32, so(v) + "%", size=15, bold=True,
             color=RED if hi else INK, align=PP_ALIGN.CENTER)
        text(slide, bx - 0.2, base + 0.08, bw + 0.4, 0.3, lab, size=15, color=MUTED, align=PP_ALIGN.CENTER)
    box(slide, cx + 0.3, base, cw - 0.6, 0.02, MUTED, rounded=False, name="Trục biểu đồ")
    return h0 + 0.1 + th


def evaluation(slide, y, d):
    """Dải tối: MRR@5 chính (entry tay có đích), số phụ, benchmark ngoài; dòng cuối ghi mô hình và ablation."""
    m3, feat = d["m3"], d["features"]
    h = 2.68
    box(slide, M, y, CW, h, INK, name="Đánh giá")
    text(slide, M + 0.4, y + 0.18, CW - 0.8, 0.5, [[("Đánh giá trên tập test   ", {"bold": True, "size": 26}),
         ("MRR@5, chấm một lần", {"color": SOFT, "size": 17})]], color=WHITE)
    cells = [
        (mrr(m3["mrr_test_manual"]), f"entry gán tay có đích\n({m3['mrr_test_manual_n']})", CORAL, 64),
        (mrr(m3["mrr_test_manual_with_empty"]), f"tính cả nhãn tay rỗng\n({m3['mrr_test_manual_with_empty_n']})",
         WHITE, 46),
        (m3["mrr_no_id_n"].split()[0], "entry không ghi arXiv ID\nvẫn đúng hạng 1", WHITE, 46),
        (mrr(m3["ext_full"]), f"benchmark ngoài {m3['ext_name']}\n({m3['ext_n']} truy vấn, cùng mô hình)", WHITE, 46),
    ]
    widths = [3.6, 3.6, 3.4, CW - 0.8 - 10.6]
    cx = M + 0.4
    for (big, label, color, size), wd in zip(cells, widths):
        text(slide, cx, y + 0.62, wd - 0.2, 0.9, big, size=size, bold=True, color=color, anchor=MSO_ANCHOR.BOTTOM,
             spacing=0)
        text(slide, cx, y + 1.55, wd - 0.2, 0.55, label.split("\n"), size=15, color=SOFT, spacing=0)
        cx += wd
    abl = next(r for r in feat["rows"] if r["name"] == "Tiêu đề")["ablation"]
    text(slide, M + 0.4, y + 2.22, CW - 0.8, 0.35, [[
        (m3["model"], {"bold": True, "color": WHITE}),
        ((f" · bỏ đặc trưng tiêu đề: {mrr(abl)} (valid) · {m3['ext_name']}: chỉ tiêu đề "
          f"{mrr(m3['ext_title_only'])}, bỏ tiêu đề {mrr(m3['ext_without_title'])}"), {}),
    ]], size=14, color=SOFT, spacing=0)
    return h


def footer(slide, y, d):
    """Hàng cuối: định dạng nhãn (đề M3 yêu cầu có trên poster) bên trái, ba mã QR bên phải."""
    labels, links = d["labels"], d["links"]
    lw = 10.4
    box(slide, M, y, lw, FOOTER_H, WHITE, line=LINE, name="Định dạng nhãn")
    text(slide, M + 0.3, y + 0.14, lw - 0.6, 0.35, [[("Định dạng nhãn  ", {"bold": True, "color": RED}),
         ("CSV, chung cho nhãn tay và tự động", {"color": MUTED, "size": 14})]], size=17)
    text(slide, M + 0.3, y + 0.5, lw - 0.6, 0.45, [labels["columns"]] + labels["examples"], size=13,
         font=MONO_FONT, spacing=0)
    text(slide, M + 0.3, y + 0.98, lw - 0.6, 0.6, " ".join(labels["notes"]), size=14, color=MUTED, spacing=0)
    items = [("Code", links["repo"]), ("Book", links["book"]), ("Dataset", links["dataset"])]
    qx = M + lw + 0.35
    step = (CW - lw - 0.35) / 3
    d_ = 1.15
    for i, (label, url) in enumerate(items):
        x = qx + i * step + (step - d_) / 2
        buf = io.BytesIO()
        segno.make(url, error="m").save(buf, kind="png", scale=12, border=1, dark="17222D")
        buf.seek(0)
        pic = slide.shapes.add_picture(buf, Inches(x), Inches(y), Inches(d_), Inches(d_))
        pic.name = f"QR {label}"
        text(slide, x - 0.3, y + d_ + 0.04, d_ + 0.6, 0.32, label, size=16, bold=True, align=PP_ALIGN.CENTER)


def build(cfg, out):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    prs.core_properties.title = cfg["header"]["title"]
    prs.core_properties.author = "Nhóm 3 KHDL24"
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # layout trống
    y = header(slide, cfg["header"]) + 0.2
    y += takeaway(slide, y, cfg) + 0.2
    y += milestones(slide, y, cfg) + 0.32
    y += example(slide, y, cfg) + 0.32
    y += features(slide, y, cfg) + 0.32
    y += evaluation(slide, y, cfg) + GAP
    if y + FOOTER_H > H - BOTTOM:
        raise ValueError(f"Nội dung tràn khổ A2: chân trang bắt đầu ở {y:.2f} in, khổ cao {H} in")
    footer(slide, y, cfg)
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
