"""Feature: Home Assistant 기기 화면에서 kweather 기기 삭제

  사용자는 기기 화면의 삭제 버튼으로 kweather 기기를 지울 수 있어야 한다.
  지금 쓰는 기기와, 식별자가 바뀌기 전에 남은 옛 기기 모두 지울 수 있다.
  지운 기기는 통합을 다시 불러오면 다시 만들어진다.
"""
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import MAJOR_VERSION, MINOR_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.kweather.const import BASE_URL, DOMAIN, _ITEMS, area_code

AREA = "01"
CURRENT_DEVICE = (DOMAIN, "living_jisu")
# cf9a62b 이전 sensor.py의 device_info가 쓰던 식별자 {(DOMAIN,)} 그대로다.
OLD_DEVICE = (DOMAIN,)

# HA 2026.9에서 config/device_registry/remove가 생기고
# remove_config_entry는 2027.9 제거 예정으로 남았다.
# 두 명령 모두 통합의 async_remove_config_entry_device를 거친다.
HAS_REMOVE_COMMAND = (MAJOR_VERSION, MINOR_VERSION) >= (2026, 9)


def _api_response() -> dict:
    """케이웨더 API가 돌려주는 모양의 응답."""
    data = {}
    for key in _ITEMS:
        data[f"{key}Factor"] = "50"
        data[f"{key}Name"] = _ITEMS[key][0]
        data[f"{key}Discription"] = "보통"
    return data


async def _given_kweather_is_set_up(hass: HomeAssistant, aioclient_mock) -> MockConfigEntry:
    """Given kweather 통합이 설정되어 센서가 동작 중이다."""
    aioclient_mock.get(BASE_URL.format(area_code(AREA)), json=_api_response())
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="서울/경기",
        data={"area": AREA},
        unique_id=f"kweather-area-{AREA}",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert await async_setup_component(hass, "config", {})
    return entry


async def _when_user_removes_device(hass: HomeAssistant, hass_ws_client, entry, device) -> dict:
    """When 사용자가 기기 화면에서 삭제 버튼을 누른다.

    설치된 HA 버전에서 기기 화면이 쓰는 명령을 보낸다.
    """
    client = await hass_ws_client(hass)
    if HAS_REMOVE_COMMAND:
        message = {"type": "config/device_registry/remove", "device_id": device.id}
    else:
        message = {
            "type": "config/device_registry/remove_config_entry",
            "config_entry_id": entry.entry_id,
            "device_id": device.id,
        }
    await client.send_json_auto_id(message)
    return await client.receive_json()


def _kweather_entities(hass: HomeAssistant, device_id: str) -> list:
    return er.async_entries_for_device(er.async_get(hass), device_id)


async def test_integration_offers_device_removal(hass: HomeAssistant, aioclient_mock) -> None:
    """Scenario: 기기 화면에 삭제 버튼이 나온다."""
    entry = await _given_kweather_is_set_up(hass, aioclient_mock)

    # Then 이 통합은 기기 삭제를 지원한다고 HA에 알린다
    assert entry.supports_remove_device is True


async def test_user_can_remove_current_device(
    hass: HomeAssistant, aioclient_mock, hass_ws_client
) -> None:
    """Scenario: 지금 쓰는 기기를 지우면 기기와 센서가 함께 사라진다."""
    entry = await _given_kweather_is_set_up(hass, aioclient_mock)
    device_registry = dr.async_get(hass)
    device = device_registry.async_get_device_by_identifier(CURRENT_DEVICE, entry.entry_id)
    assert device is not None
    assert len(_kweather_entities(hass, device.id)) == len(_ITEMS)
    assert len(hass.states.async_entity_ids("sensor")) == len(_ITEMS)

    response = await _when_user_removes_device(hass, hass_ws_client, entry, device)

    # Then 삭제가 성공하고 기기와 센서가 레지스트리에서 사라진다
    assert response["success"], response
    assert device_registry.async_get(device.id) is None
    assert _kweather_entities(hass, device.id) == []
    # And 센서 상태도 화면에서 사라진다
    await hass.async_block_till_done()
    assert hass.states.async_entity_ids("sensor") == []


async def test_user_can_remove_old_device_left_by_identifier_change(
    hass: HomeAssistant, aioclient_mock, hass_ws_client
) -> None:
    """Scenario: 식별자가 바뀌기 전에 남은 옛 기기를 지울 수 있다."""
    entry = await _given_kweather_is_set_up(hass, aioclient_mock)
    device_registry = dr.async_get(hass)
    # And 옛 식별자 기기가 센서 없이 남아 있다
    old_device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={OLD_DEVICE},
        name="K-Weather 생활지수",
    )

    response = await _when_user_removes_device(hass, hass_ws_client, entry, old_device)

    # Then 옛 기기만 사라지고 지금 기기와 센서는 그대로다
    assert response["success"], response
    assert device_registry.async_get(old_device.id) is None
    current = device_registry.async_get_device_by_identifier(CURRENT_DEVICE, entry.entry_id)
    assert current is not None
    assert len(_kweather_entities(hass, current.id)) == len(_ITEMS)


async def test_removed_device_comes_back_after_reload(
    hass: HomeAssistant, aioclient_mock, hass_ws_client
) -> None:
    """Scenario: 지운 기기는 통합을 다시 불러오면 센서와 함께 돌아온다."""
    entry = await _given_kweather_is_set_up(hass, aioclient_mock)
    device_registry = dr.async_get(hass)
    device = device_registry.async_get_device_by_identifier(CURRENT_DEVICE, entry.entry_id)
    response = await _when_user_removes_device(hass, hass_ws_client, entry, device)
    assert response["success"], response

    # When 통합을 다시 불러온다
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    # Then 기기와 센서 12개가 다시 만들어진다
    restored = device_registry.async_get_device_by_identifier(CURRENT_DEVICE, entry.entry_id)
    assert restored is not None
    assert len(_kweather_entities(hass, restored.id)) == len(_ITEMS)


async def test_unload_and_setup_again(hass: HomeAssistant, aioclient_mock) -> None:
    """Scenario: 통합을 언로드했다가 다시 설정하면 센서가 다시 등록된다."""
    entry = await _given_kweather_is_set_up(hass, aioclient_mock)

    # When 통합을 언로드한다
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    # Then 오류 없이 언로드된다
    assert entry.state is ConfigEntryState.NOT_LOADED

    # When 다시 설정한다
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then 다시 로드되고 센서 12개가 등록된다
    assert entry.state is ConfigEntryState.LOADED
    assert len(hass.states.async_entity_ids("sensor")) == len(_ITEMS)
