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

