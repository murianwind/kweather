"""Feature: kweather 통합 추가

  kweather는 지역 하나만 설정한다.
  이미 설정된 항목이 있으면 새로 추가하지 않고 중단한다.
  지역은 서울/경기가 미리 골라져 있다.
"""
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kweather.const import AREAS, DOMAIN, Area, area_code


@pytest.fixture(autouse=True)
def _no_setup():
    """흐름만 검증한다. 항목이 만들어져도 API를 부르지 않는다."""
    with patch("custom_components.kweather.async_setup_entry", return_value=True):
        yield


def _existing_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, title="서울/경기", data={"area": "01"}, unique_id="kweather-area-01"
    )
    entry.add_to_hass(hass)
    return entry


def _area_choices(result: dict) -> dict[str, str]:
    """추가 화면의 지역 선택지(번호: 이름)."""
    return next(
        validator.container
        for key, validator in result["data_schema"].schema.items()
        if key == "area"
    )


async def _when_user_opens_flow(hass: HomeAssistant) -> dict:
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


async def test_first_setup_creates_entry_for_area(hass: HomeAssistant) -> None:
    """Scenario: 처음 추가하면 고른 지역으로 항목이 만들어진다."""
    result = await _when_user_opens_flow(hass)
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"area": "10"}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "제주도"
    assert result["data"] == {"area": "10"}


async def test_opening_flow_when_configured_aborts(hass: HomeAssistant) -> None:
    """Scenario: 이미 설정돼 있으면 추가 화면을 열자마자 중단한다."""
    _existing_entry(hass)

    result = await _when_user_opens_flow(hass)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_flow_opened_before_setup_does_not_add_second_entry(
    hass: HomeAssistant,
) -> None:
    """Scenario: 먼저 열어 둔 추가 화면을 다른 항목이 생긴 뒤 제출해도 중복이 생기지 않는다."""
    # Given 설정 항목이 없을 때 추가 화면을 열어 두었다
    result = await _when_user_opens_flow(hass)
    assert result["type"] is FlowResultType.FORM
    # And 그 사이 다른 화면에서 항목이 만들어졌다
    _existing_entry(hass)

    # When 먼저 열어 둔 화면에서 다른 지역을 골라 제출한다
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"area": "02"}
    )

    # Then 중단되고 항목은 하나뿐이다
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_area_defaults_to_seoul_gyeonggi(hass: HomeAssistant) -> None:
    """Scenario: 지역을 바꾸지 않고 제출하면 미리 골라진 서울/경기로 항목이 만들어진다."""
    # Given 추가 화면을 연다
    result = await _when_user_opens_flow(hass)
    assert result["type"] is FlowResultType.FORM

    # When 지역을 고르지 않은 채로 화면의 검증을 거친다
    validated = result["data_schema"]({})

    # Then 서울/경기(01)로 채워진다
    assert validated == {"area": "01"}

    # When 그 값으로 제출한다
    result = await hass.config_entries.flow.async_configure(result["flow_id"], validated)

    # Then 서울/경기 항목이 만들어진다
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "서울/경기"


async def test_every_area_on_form_has_area_code(hass: HomeAssistant) -> None:
    """Scenario: 설정 화면에서 고를 수 있는 지역마다 케이웨더 지역 코드가 있다."""
    result = await _when_user_opens_flow(hass)

    choices = _area_choices(result)
    assert choices
    assert all(area_code(area) is not None for area in choices)


async def test_area_added_to_table_appears_on_form_and_has_code(
    hass: HomeAssistant,
) -> None:
    """Scenario: 지역 표 한 곳에 지역을 더하면 설정 화면과 지역 코드에 함께 쓰인다."""
    # Given 지역 표에 새 지역을 더한다
    with patch.dict(AREAS, {"99": Area("시험지역", "11Z00000")}):
        # When 추가 화면을 연다
        result = await _when_user_opens_flow(hass)

        # Then 새 지역이 이름과 함께 선택지에 있다
        assert _area_choices(result)["99"] == "시험지역"
        # And 지역 코드도 그 표에서 찾는다
        assert area_code("99") == "11Z00000"

        # When 새 지역을 고른다
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"area": "99"}
        )

    # Then 항목 이름은 지역 이름이다
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "시험지역"
