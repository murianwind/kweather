"""Feature: kweather는 통합 구성 요소 화면으로만 설정한다

  YAML(configuration.yaml) 설정은 지원하지 않는다.
  YAML에 kweather가 있으면 설정 항목을 만들지 않고, 지우라고 알린다.
"""
import pytest
from homeassistant import config_entries, data_entry_flow
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_MONITORED_CONDITIONS
from homeassistant.core import DOMAIN as HOMEASSISTANT_DOMAIN, HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kweather.const import BASE_URL, CONF_AREA, DOMAIN, _ITEMS, area_code


async def test_yaml_config_is_reported_and_ignored(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Scenario: YAML에 kweather가 있으면 항목을 만들지 않고 지우라고 알린다."""
    # Given configuration.yaml에 kweather 설정이 있다
    config = {DOMAIN: {CONF_AREA: "01", CONF_MONITORED_CONDITIONS: ["picnic"]}}

    # When Home Assistant가 kweather를 불러온다
    assert await async_setup_component(hass, DOMAIN, config)
    await hass.async_block_till_done()

    # Then 설정 항목은 생기지 않는다
    assert hass.config_entries.async_entries(DOMAIN) == []
    assert hass.config_entries.flow.async_progress_by_handler(DOMAIN) == []
    # And YAML 설정을 지우라는 오류 로그와 수리 알림이 남는다
    assert "does not support YAML setup" in caplog.text
    issue = ir.async_get(hass).async_get_issue(
        HOMEASSISTANT_DOMAIN, f"config_entry_only_{DOMAIN}"
    )
    assert issue is not None


async def test_import_flow_is_not_offered(hass: HomeAssistant) -> None:
    """Scenario: YAML 가져오기 단계로는 설정 흐름을 시작할 수 없다."""
    with pytest.raises(data_entry_flow.UnknownStep):
        await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_IMPORT},
            data={CONF_AREA: "01"},
        )


async def test_entry_imported_earlier_still_loads_and_unloads(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """Scenario: 예전에 YAML 가져오기로 만든 항목도 그대로 불러오고 내릴 수 있다."""
    # Given 가져오기 단계로 만들어진 kweather 항목이 있다
    aioclient_mock.get(
        BASE_URL.format(area_code("01")),
        json={f"{key}Factor": "50" for key in _ITEMS},
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        source=config_entries.SOURCE_IMPORT,
        data={CONF_AREA: "01"},
        unique_id="kweather-area-01",
    )
    entry.add_to_hass(hass)

    # When 불러온다
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Then 센서가 값을 보여 준다
    assert entry.state is ConfigEntryState.LOADED
    assert [s.state for s in hass.states.async_all("sensor")] == ["50"] * len(_ITEMS)

    # When 내린다
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    # Then 항목은 내려간 상태가 된다
    assert entry.state is ConfigEntryState.NOT_LOADED
