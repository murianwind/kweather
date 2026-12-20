"""Feature: 지역 표

  지역 번호마다 이름과 케이웨더 지역 코드를 const.py의 한 표에 둔다.
"""
import pytest

from custom_components.kweather.const import AREAS, area_code


def test_every_area_has_unique_non_empty_code() -> None:
    """Scenario: 표의 지역 코드는 비어 있지 않고 서로 겹치지 않는다."""
    codes = [area.code for area in AREAS.values()]

    assert all(codes)
    assert len(set(codes)) == len(codes)


@pytest.mark.parametrize("area", [None, "", "99"], ids=["none", "empty", "unknown"])
def test_unknown_area_has_no_code(area: str | None) -> None:
    """Scenario: 모르는 지역 번호나 None이면 지역 코드가 없다."""
    assert area_code(area) is None
