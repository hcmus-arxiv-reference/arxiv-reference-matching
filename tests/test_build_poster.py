"""Poster A2: một trang dọc đúng khổ, dựng được từ configs/poster.json."""
import json
from pathlib import Path

import pytest

pptx = pytest.importorskip("pptx")
pytest.importorskip("segno")

from scripts.build_poster import BOTTOM, FOOTER_H, H, PENDING, W, build, mrr, so  # noqa: E402

CONFIG = Path(__file__).resolve().parents[1] / "configs" / "poster.json"


def test_vietnamese_number_format():
    assert so(25000) == "25.000"
    assert so(99.8, 1) == "99,8"
    assert so(1079898) == "1.079.898"


def test_single_portrait_a2_page(tmp_path):
    out = tmp_path / "poster.pptx"
    footer_y = build(json.loads(CONFIG.read_text(encoding="utf-8")), out)
    deck = pptx.Presentation(out)
    assert len(deck.slides) == 1
    # A2 dọc: 420 × 594 mm.
    assert round(deck.slide_width / 914400 * 25.4) == 420
    assert round(deck.slide_height / 914400 * 25.4) == 594
    assert footer_y + FOOTER_H <= H - BOTTOM and W < H
    texts = " ".join(s.text_frame.text for s in deck.slides[0].shapes if s.has_text_frame)
    assert "MRR@5" in texts and "25.000" in texts
    # Đề M3: poster phải trình bày định dạng nhãn.
    assert "Định dạng nhãn" in texts and "ref_arxiv_id" in texts


def test_dataset_link_points_to_public_dataset():
    links = json.loads(CONFIG.read_text(encoding="utf-8"))["links"]
    assert links["dataset"].endswith("/hcmus-arxiv-reference/arxiv_reference_matching_dataset")


def test_missing_measurement_is_marked_pending():
    assert mrr(None) == PENDING
    assert mrr(0.7323) == "0,732"



def test_text_is_readable_on_a2_and_mrr_labels_name_their_denominator(tmp_path):
    out = tmp_path / "poster.pptx"
    build(json.loads(CONFIG.read_text(encoding="utf-8")), out)
    shapes = pptx.Presentation(out).slides[0].shapes
    frames = [s.text_frame for s in shapes if s.has_text_frame]
    frames += [c.text_frame for s in shapes if s.has_table for row in s.table.rows for c in row.cells]
    sizes = [r.font.size.pt for tf in frames for p in tf.paragraphs for r in p.runs
             if r.font.size and r.text.strip()]
    # A2 đọc ở khoảng 1 m: chữ thường từ 14pt; riêng dòng CSV đơn cách 13pt cho vừa một dòng.
    assert min(sizes) >= 13 and sizes.count(13) <= 2
    texts = " ".join(tf.text for tf in frames)
    # Mẫu số MRR phụ chỉ thêm nhãn tay rỗng; entry tự động rỗng nằm ngoài.
    assert "nhãn tay rỗng" in texts and "Dữ liệu sạch" in texts and "Một ca khó" in texts


def test_every_highlight_names_its_source():
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    items = cfg["highlights"]["items"]
    # Mỗi milestone đúng một bản sửa dữ liệu.
    assert [it["stage"] for it in items] == ["M1", "M2", "M3"]
    assert all(it["title"] and it["result"] and it["src"] for it in items)


def test_example_marks_the_words_that_differ():
    from scripts.build_poster import marked
    runs = marked("in nlp: [[Benchmarks]], analysis")
    assert [r[0] for r in runs] == ["in nlp: ", "Benchmarks", ", analysis"]
    assert runs[1][1]["bold"] and not runs[0][1]
    ex = json.loads(CONFIG.read_text(encoding="utf-8"))["example"]
    assert ex["entry"]["title"].count("[[") == ex["ref"]["title"].count("[[") == 1
