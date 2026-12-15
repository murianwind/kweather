"""Feature: 통합 아이콘

  HA 2026.3부터 custom_components/<domain>/brand/의 이미지를 아이콘으로 쓴다.
  아이콘은 brands 저장소 규정을 따른다: PNG, 1:1, 256px과 512px(@2x),
  투명 배경, 가장자리 여백 없이 잘라냄.
  다크·라이트 모드 모두 같은 파일을 쓰므로 dark_ 파일은 두지 않는다.
"""
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageStat

BRAND_DIR = Path(__file__).parent.parent / "custom_components" / "kweather" / "brand"
ICONS = {"icon.png": 256, "icon@2x.png": 512}


@pytest.mark.parametrize(("name", "size"), ICONS.items())
def test_icon_is_square_png_of_required_size(name: str, size: int) -> None:
    """Scenario: 아이콘은 규정 크기의 정사각형 PNG다."""
    with Image.open(BRAND_DIR / name) as image:
        assert image.format == "PNG"
        assert image.size == (size, size)


@pytest.mark.parametrize("name", ICONS)
def test_icon_background_is_transparent(name: str) -> None:
    """Scenario: 배경이 투명해서 어떤 테마 색 위에서도 네모 상자가 보이지 않는다."""
    with Image.open(BRAND_DIR / name) as image:
        rgba = image.convert("RGBA")
        width, height = rgba.size
        corners = [(0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)]
        assert all(rgba.getpixel(corner)[3] == 0 for corner in corners)


@pytest.mark.parametrize("name", ICONS)
def test_icon_is_trimmed(name: str) -> None:
    """Scenario: 그림이 가로나 세로 한쪽 끝까지 닿아 여백이 없다."""
    with Image.open(BRAND_DIR / name) as image:
        rgba = image.convert("RGBA")
        bbox = rgba.getchannel("A").getbbox()
        assert bbox is not None, f"{name} 아이콘이 비어 있습니다"
        left, top, right, bottom = bbox
        width, height = rgba.size
        assert (left, right) == (0, width) or (top, bottom) == (0, height)


def test_both_sizes_show_same_picture() -> None:
    """Scenario: 256px과 512px 아이콘은 같은 그림이다."""
    with Image.open(BRAND_DIR / "icon.png") as small, Image.open(BRAND_DIR / "icon@2x.png") as large:
        small_rgba = small.convert("RGBA")
        shrunk = large.convert("RGBA").resize(small_rgba.size, Image.LANCZOS)
        diff = ImageChops.difference(small_rgba, shrunk)
        mean = sum(ImageStat.Stat(diff).mean) / 4
        assert mean < 2, f"두 크기의 그림이 다릅니다 (평균 차이 {mean:.1f})"


def test_one_icon_serves_both_themes() -> None:
    """Scenario: dark_ 파일이 없으면 HA가 다크 모드에서도 icon.png를 쓴다."""
    assert sorted(p.name for p in BRAND_DIR.glob("*.png")) == sorted(ICONS)
