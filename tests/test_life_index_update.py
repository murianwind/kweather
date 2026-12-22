"""Feature: 생활지수는 한 시간마다 고른 지역의 값으로 갱신한다

  지역 코드로 케이웨더 API를 불러 센서 값을 채운다.
  알 수 없는 지역이거나 응답 모양이 다르면 원인이 드러나는 오류를 남긴다.
"""
from datetime import timedelta
import logging

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import REQUEST_REFRESH_DEFAULT_COOLDOWN
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.kweather.const import BASE_URL, DOMAIN, _ITEMS, area_code

AREA = "01"
URL_API = BASE_URL.format(area_code(AREA))


def _api_response() -> dict:
    """케이웨더 API가 돌려주는 모양의 응답."""
    return {f"{key}Factor": "50" for key in _ITEMS}


def _given_entry(hass: HomeAssistant, area: str = AREA) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="서울/경기",
        data={"area": area},
        unique_id=f"kweather-area-{area}",
    )
    entry.add_to_hass(hass)
    return entry


def _sensor_states(hass: HomeAssistant) -> set[str]:
    return {state.state for state in hass.states.async_all("sensor")}


async def _when_entry_is_set_up(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _when_time_passes(hass: HomeAssistant, delta: timedelta) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + delta)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_values_refresh_every_hour(hass: HomeAssistant, aioclient_mock) -> None:
    """Scenario: 설정한 뒤 한 시간이 지나면 값을 다시 받는다."""
    aioclient_mock.get(URL_API, json=_api_response())
    entry = _given_entry(hass)
    await _when_entry_is_set_up(hass, entry)
    assert aioclient_mock.call_count == 1

    await _when_time_passes(hass, timedelta(minutes=59))
    assert aioclient_mock.call_count == 1

    await _when_time_passes(hass, timedelta(hours=1, seconds=1))
    assert aioclient_mock.call_count == 2


async def test_unknown_area_fails_setup_with_clear_reason(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 알 수 없는 지역 코드가 저장되어 있으면 그 코드를 밝히며 설정에 실패한다."""
    entry = _given_entry(hass, area="99")

    await _when_entry_is_set_up(hass, entry)

    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert "알 수 없는 지역 코드" in entry.reason
    assert "99" in entry.reason
    assert aioclient_mock.call_count == 0


async def test_unexpected_response_shape_is_reported(
    hass: HomeAssistant, aioclient_mock, caplog: pytest.LogCaptureFixture
) -> None:
    """Scenario: 응답이 생활지수 목록 모양이 아니면 센서를 사용할 수 없음으로 두고 이유를 남긴다."""
    aioclient_mock.get(URL_API, json=_api_response())
    entry = _given_entry(hass)
    await _when_entry_is_set_up(hass, entry)
    assert _sensor_states(hass) == {"50"}

    aioclient_mock.clear_requests()
    aioclient_mock.get(URL_API, json=["점검 중"])
    caplog.set_level(logging.ERROR)
    await _when_time_passes(hass, timedelta(hours=1, seconds=1))

    assert _sensor_states(hass) == {STATE_UNAVAILABLE}
    assert "응답 형식이 올바르지 않습니다" in caplog.text


async def test_response_without_life_index_values_is_reported(
    hass: HomeAssistant, aioclient_mock, caplog: pytest.LogCaptureFixture
) -> None:
    """Scenario: 응답에 생활지수 값이 하나도 없으면 센서를 사용할 수 없음으로 두고 이유를 남긴다."""
    aioclient_mock.get(URL_API, json=_api_response())
    entry = _given_entry(hass)
    await _when_entry_is_set_up(hass, entry)

    aioclient_mock.clear_requests()
    aioclient_mock.get(URL_API, json={"error": "점검 중"})
    caplog.set_level(logging.ERROR)
    await _when_time_passes(hass, timedelta(hours=1, seconds=1))

    assert _sensor_states(hass) == {STATE_UNAVAILABLE}
    assert "생활지수 값이 없습니다" in caplog.text


async def test_entry_without_area_fails_setup_with_clear_reason(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 저장된 항목에 지역이 없으면 그 사실을 밝히며 설정에 실패한다."""
    entry = MockConfigEntry(domain=DOMAIN, title="서울/경기", data={})
    entry.add_to_hass(hass)

    await _when_entry_is_set_up(hass, entry)

    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert "알 수 없는 지역 코드" in entry.reason
    assert aioclient_mock.call_count == 0


async def test_bad_response_at_first_setup_creates_no_sensors(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 처음 설정할 때 응답 형식이 잘못되면 센서를 만들지 않고 이유를 남긴다.

    첫 갱신에 실패한 항목은 '다시 시도' 상태가 되어 Home Assistant가 나중에 다시 설정한다.
    이유는 통합 화면의 항목에 보인다.
    """
    aioclient_mock.get(URL_API, json=["점검 중"])
    entry = _given_entry(hass)

    await _when_entry_is_set_up(hass, entry)

    assert _sensor_states(hass) == set()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert "응답 형식이 올바르지 않습니다" in entry.reason


async def test_sensors_appear_after_first_refresh_recovers(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 시작할 때 API가 잠시 실패해도 나중에 응답하면 다시 불러오지 않아도 센서가 생긴다."""
    # Given 처음 설정할 때 API가 실패한다
    aioclient_mock.get(URL_API, status=503)
    entry = _given_entry(hass)
    await _when_entry_is_set_up(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert _sensor_states(hass) == set()

    # When API가 다시 응답하고 재시도 시간이 지나면
    aioclient_mock.clear_requests()
    aioclient_mock.get(URL_API, json=_api_response())
    await _when_time_passes(hass, timedelta(minutes=10))

    # Then 항목이 로드되고 센서가 값을 보여 준다
    assert entry.state is ConfigEntryState.LOADED
    assert _sensor_states(hass) == {"50"}


async def test_ongoing_outage_at_startup_does_not_pile_up_error_logs(
    hass: HomeAssistant, aioclient_mock, caplog: pytest.LogCaptureFixture
) -> None:
    """Scenario: 시작할 때부터 API 장애가 이어지면 다시 시도할 때마다 ERROR 로그를 쌓지 않는다."""
    # Given API가 계속 실패한다
    aioclient_mock.get(URL_API, status=503)
    caplog.set_level(logging.DEBUG)
    entry = _given_entry(hass)
    await _when_entry_is_set_up(hass, entry)

    # When 재시도 시간이 여러 번 지나도
    for _ in range(3):
        await _when_time_passes(hass, timedelta(minutes=10))

    # Then 항목은 다시 시도 상태를 유지하고, 실제로 여러 번 다시 시도했지만 ERROR 로그는 없다
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert aioclient_mock.call_count > 1
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == []


async def test_partial_response_fills_only_received_values(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 생활지수 값이 일부만 오면 받은 값만 채우고 나머지 센서는 '-'로 둔다."""
    aioclient_mock.get(URL_API, json={"picnicFactor": "70"})
    entry = _given_entry(hass)

    await _when_entry_is_set_up(hass, entry)

    assert sorted(_sensor_states(hass)) == ["-", "70"]


async def test_setup_fetches_values_once(hass: HomeAssistant, aioclient_mock) -> None:
    """Scenario: 설정할 때 값은 한 번만 받는다."""
    aioclient_mock.get(URL_API, json=_api_response())
    entry = _given_entry(hass)

    await _when_entry_is_set_up(hass, entry)
    await _when_time_passes(hass, timedelta(seconds=30))

    assert aioclient_mock.call_count == 1


async def test_update_entity_service_fetches_new_values(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 센서 업데이트 서비스를 부르면 새 값을 받아 보여 준다."""
    assert await async_setup_component(hass, "homeassistant", {})
    aioclient_mock.get(URL_API, json=_api_response())
    entry = _given_entry(hass)
    await _when_entry_is_set_up(hass, entry)
    entity_id = hass.states.async_entity_ids("sensor")[0]

    aioclient_mock.clear_requests()
    aioclient_mock.get(URL_API, json={f"{key}Factor": "80" for key in _ITEMS})
    await hass.services.async_call(
        "homeassistant", "update_entity", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()

    assert aioclient_mock.call_count == 1
    assert _sensor_states(hass) == {"80"}


async def test_updating_all_sensors_fetches_once(hass: HomeAssistant, aioclient_mock) -> None:
    """Scenario: 센서 여러 개에 한꺼번에 업데이트 서비스를 불러도 값은 한 번만 받는다."""
    assert await async_setup_component(hass, "homeassistant", {})
    aioclient_mock.get(URL_API, json=_api_response())
    entry = _given_entry(hass)
    await _when_entry_is_set_up(hass, entry)
    entity_ids = hass.states.async_entity_ids("sensor")
    assert len(entity_ids) == len(_ITEMS)

    aioclient_mock.clear_requests()
    aioclient_mock.get(URL_API, json=_api_response())
    await hass.services.async_call(
        "homeassistant", "update_entity", {"entity_id": entity_ids}, blocking=True
    )
    await hass.async_block_till_done()

    assert aioclient_mock.call_count == 1


async def test_failed_update_recovers_on_next_update(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 업데이트 때 API가 실패하면 사용할 수 없음이 되고, 다음 업데이트에 값이 돌아온다."""
    assert await async_setup_component(hass, "homeassistant", {})
    aioclient_mock.get(URL_API, json=_api_response())
    entry = _given_entry(hass)
    await _when_entry_is_set_up(hass, entry)
    entity_id = hass.states.async_entity_ids("sensor")[0]

    async def when_update_is_requested() -> None:
        await hass.services.async_call(
            "homeassistant", "update_entity", {"entity_id": entity_id}, blocking=True
        )
        await hass.async_block_till_done()

    aioclient_mock.clear_requests()
    aioclient_mock.get(URL_API, status=500)
    await when_update_is_requested()
    assert _sensor_states(hass) == {STATE_UNAVAILABLE}

    aioclient_mock.clear_requests()
    aioclient_mock.get(URL_API, json=_api_response())
    # 업데이트 요청은 정해진 대기 시간 안에 다시 오면 묶이므로, 그 시간이 지난 뒤 다시 부른다.
    await _when_time_passes(hass, timedelta(seconds=REQUEST_REFRESH_DEFAULT_COOLDOWN + 1))
    await when_update_is_requested()
    assert _sensor_states(hass) == {"50"}
