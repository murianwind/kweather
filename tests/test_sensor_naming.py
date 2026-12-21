"""Feature: 생활지수 센서는 늘 같은 ID와 이름을 쓴다

  새로 설치하면 엔티티 ID는 sensor.kweather_<항목>이고 이름은 "<항목>지수"이다.
  화면 이름(friendly_name)은 HA가 기기 이름을 앞에 붙인 "K-Weather 생활지수 <항목>지수"이다.
  이름은 언제 읽어도 같은 값이다.
"""
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.kweather.const import BASE_URL, DOMAIN, _ITEMS, area_code

AREA = "01"
# 센서가 붙는 기기 이름(sensor.py device_info)
DEVICE_NAME = "K-Weather 생활지수"


def _given_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, title="서울/경기", data={"area": AREA}, unique_id=f"kweather-area-{AREA}"
    )
    entry.add_to_hass(hass)
    return entry


async def _given_installed(
    hass: HomeAssistant, aioclient_mock, entry: MockConfigEntry | None = None
) -> None:
    aioclient_mock.get(
        BASE_URL.format(area_code(AREA)), json={f"{key}Factor": "50" for key in _ITEMS}
    )
    entry = entry or _given_entry(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_new_install_uses_item_entity_ids_and_names(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 새로 설치하면 항목마다 정해진 엔티티 ID와 '…지수' 이름이 붙는다.

    HA 2026.12부터 기기가 있는 엔티티의 화면 이름은 기기 이름 뒤에 엔티티 이름을 붙인다."""
    await _given_installed(hass, aioclient_mock)

    registry = er.async_get(hass)
    for key, (label, _icon) in _ITEMS.items():
        entity_id = f"sensor.kweather_{key.lower()}"
        state = hass.states.get(entity_id)
        assert state is not None, key
        # 센서 자체 이름은 "<항목>지수"이고, 화면 이름은 HA가 기기 이름을 앞에 붙인 것이다
        assert registry.async_get(entity_id).original_name == f"{label}지수"
        assert state.name == f"{DEVICE_NAME} {label}지수"


async def test_name_is_same_every_time(hass: HomeAssistant, aioclient_mock) -> None:
    """Scenario: 센서 이름은 몇 번을 읽어도 같은 값이다."""
    await _given_installed(hass, aioclient_mock)
    entity = hass.data["entity_components"]["sensor"].get_entity("sensor.kweather_picnic")

    assert [entity.name, entity.name, entity.name] == ["나들이지수"] * 3


async def test_registered_sensors_keep_their_entity_ids(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 이미 등록된 센서는 사용자가 바꾼 ID를 포함해 기존 엔티티 ID를 그대로 쓴다."""
    entry = _given_entry(hass)
    registry = er.async_get(hass)
    # 사용자가 ID를 바꾼 센서
    registry.async_get_or_create(
        "sensor", DOMAIN, "sensor.kweather_picnic",
        suggested_object_id="my_picnic", config_entry=entry,
    )
    # 이전 버전이 만든 ID 그대로인 센서
    registry.async_get_or_create(
        "sensor", DOMAIN, "sensor.kweather_lundary",
        suggested_object_id="kweather_lundary", config_entry=entry,
    )

    await _given_installed(hass, aioclient_mock, entry)

    assert hass.states.get("sensor.my_picnic").name == f"{DEVICE_NAME} 나들이지수"
    assert hass.states.get("sensor.kweather_picnic") is None
    assert hass.states.get("sensor.kweather_lundary").name == f"{DEVICE_NAME} 빨래지수"


async def test_user_renamed_sensor_keeps_its_name_after_reload(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 사용자가 바꾼 센서 이름은 통합을 다시 불러와도 덮어쓰지 않는다."""
    entry = _given_entry(hass)
    await _given_installed(hass, aioclient_mock, entry)
    registry = er.async_get(hass)
    registry.async_update_entity("sensor.kweather_picnic", name="소풍")

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    assert registry.async_get("sensor.kweather_picnic").name == "소풍"
    assert registry.async_get("sensor.kweather_picnic").original_name == "나들이지수"
