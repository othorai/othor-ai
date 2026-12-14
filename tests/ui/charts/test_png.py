# SPDX-License-Identifier: Apache-2.0
import io

from PIL import Image

from othor.charts.png import render_png
from othor.web.components_demo import demo_specs


def test_png_is_2x_and_deterministic() -> None:
    spec = demo_specs()["bars_contribution"]
    a = render_png(spec, (380, 110))
    assert a == render_png(spec, (380, 110))
    img = Image.open(io.BytesIO(a))
    assert img.size == (760, 220)
    # the negative bar is drawn in the negative role colour
    assert (214, 69, 69) in {img.getpixel((x, 36))[:3] for x in range(0, 760, 4)}


def _colours(png: bytes) -> set[tuple[int, int, int]]:
    img = Image.open(io.BytesIO(png)).convert("RGB")
    w, h = img.size
    return {img.getpixel((x, y)) for x in range(0, w, 2) for y in range(0, h, 2)}


def test_the_041_sweep_charts_draw_as_email_pictures() -> None:
    """0.41: the new pieces through render_png at their email sizes, 2x, deterministic; the
    chosen lead in accent, a move the good way in green (the ok token), never otherwise."""
    s = demo_specs()
    for name, size, colour in (
        ("columns_lead", (620, 150), (44, 202, 255)),
        ("columns_limit", (520, 160), (214, 69, 69)),
        ("line_breach_good", (520, 150), (27, 138, 74)),
        ("sparkline_outside", (300, 56), (31, 42, 55)),
    ):
        a = render_png(s[name], size)
        assert a == render_png(s[name], size)
        assert Image.open(io.BytesIO(a)).size == (size[0] * 2, size[1] * 2)
        assert colour in _colours(a), name
    assert (27, 138, 74) not in _colours(render_png(s["columns_lead"], (620, 150)))
