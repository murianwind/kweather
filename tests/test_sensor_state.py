"""Feature: 생활지수 센서는 받은 값과 설명을 보여 준다

  센서 상태는 그 항목의 지수 값이다.
  속성으로 항목 이름, 지수 값, 설명, 마지막으로 받은 시각을 보여 준다.
  받지 못한 값은 '-'로 보여 준다.
"""
from datetime import datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.kweather.const import BASE_URL, DOMAIN, _ITEMS, area_code

AREA = "01"
SYNCDATE_FORMAT = "%Y-%m-%d %H:%M:%S"
# 'lundary'는 원래 철자 그대로다. 엔티티 ID라 고치면 기존 사용자의 자동화가
# 깨지므로, 이 테스트가 그대로 유지되는지 지킨다.
# 응답의 'Discription'은 케이웨더 API의 키 이름이고, 속성 이름은 'description'이다.
PICNIC = "sensor.kweather_picnic"
LAUNDRY = "sensor.kweather_lundary"


URL_API = BASE_URL.format(area_code(AREA))


async def _given_installed_with(hass: HomeAssistant, aioclient_mock, response: dict) -> None:
    aioclient_mock.get(URL_API, json=response)
    entry = MockConfigEntry(
        domain=DOMAIN, title="서울/경기", data={"area": AREA}, unique_id=f"kweather-area-{AREA}"
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_sensor_shows_index_value_and_details(hass: HomeAssistant, aioclient_mock) -> None:
    """Scenario: 받은 지수 값이 상태가 되고, 이름·설명·받은 시각이 속성에 담긴다."""
    await _given_installed_with(
        hass,
        aioclient_mock,
        {
            "picnicName": "나들이",
            "picnicFactor": "75",
            "picnicDiscription": "나들이하기 좋은 날씨",
            "lundaryFactor": "40",
        },
    )

    state = hass.states.get(PICNIC)
    assert state.state == "75"
    assert state.attributes["Name"] == "나들이"
    assert state.attributes["Factor"] == "75"
    assert state.attributes["description"] == "나들이하기 좋은 날씨"
    datetime.strptime(state.attributes["syncdate"], SYNCDATE_FORMAT)
    assert state.attributes["icon"] == _ITEMS["picnic"][1]


async def test_missing_details_are_shown_as_dash(hass: HomeAssistant, aioclient_mock) -> None:
    """Scenario: 응답에 없는 지수 값, 이름, 설명은 '-'로 보여 준다."""
    await _given_installed_with(hass, aioclient_mock, {"lundaryFactor": "40"})

    state = hass.states.get(LAUNDRY)
    assert state.state == "40"
    assert state.attributes["Name"] == "-"
    assert state.attributes["description"] == "-"
    assert hass.states.get(PICNIC).state == "-"


async def test_description_is_not_exposed_under_api_key_spelling(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 설명 속성은 'description' 하나이고 API 키 철자 'Discription'은 내보내지 않는다."""
    await _given_installed_with(
        hass, aioclient_mock, {"picnicFactor": "75", "picnicDiscription": "나들이하기 좋은 날씨"}
    )

    attributes = hass.states.get(PICNIC).attributes
    assert "description" in attributes
    assert "Discription" not in attributes


async def test_refresh_shows_new_value_and_time(
    hass: HomeAssistant, aioclient_mock, freezer: FrozenDateTimeFactory
) -> None:
    """Scenario: 한 시간 뒤 새 값을 받으면 상태와 받은 시각이 바뀐다."""
    freezer.move_to("2026-12-15 09:00:00")
    await _given_installed_with(hass, aioclient_mock, {"picnicFactor": "75"})
    first = hass.states.get(PICNIC)

    aioclient_mock.clear_requests()
    aioclient_mock.get(URL_API, json={"picnicFactor": "30"})
    freezer.tick(timedelta(hours=1, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get(PICNIC)
    assert state.state == "30"
    assert first.attributes["syncdate"] == "2026-12-15 09:00:00"
    assert state.attributes["syncdate"] == "2026-12-15 10:00:01"
