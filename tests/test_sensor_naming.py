"""Feature: 생활지수 센서는 늘 같은 ID와 이름을 쓴다

  새로 설치하면 엔티티 ID는 sensor.kweather_<항목>이고 이름은 "<항목>지수"이다.
  이름은 언제 읽어도 같은 값이다.
"""
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kweather.const import BASE_URL, DOMAIN, _ITEMS, area_code

AREA = "01"


async def _given_installed(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(
        BASE_URL.format(area_code(AREA)), json={f"{key}Factor": "50" for key in _ITEMS}
    )
    entry = MockConfigEntry(
        domain=DOMAIN, title="서울/경기", data={"area": AREA}, unique_id=f"kweather-area-{AREA}"
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_new_install_uses_item_entity_ids_and_names(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 새로 설치하면 항목마다 정해진 엔티티 ID와 '…지수' 이름이 붙는다."""
    await _given_installed(hass, aioclient_mock)

    for key, (label, _icon) in _ITEMS.items():
        state = hass.states.get(f"sensor.kweather_{key.lower()}")
        assert state is not None, key
        assert state.name == f"{label}지수"


async def test_name_is_same_every_time(hass: HomeAssistant, aioclient_mock) -> None:
    """Scenario: 센서 이름은 몇 번을 읽어도 같은 값이다."""
    await _given_installed(hass, aioclient_mock)
    entity = hass.data["entity_components"]["sensor"].get_entity("sensor.kweather_picnic")

    assert [entity.name, entity.name, entity.name] == ["나들이지수"] * 3
