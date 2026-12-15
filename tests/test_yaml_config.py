"""Feature: kweather는 통합 구성 요소 화면으로만 설정한다

  YAML(configuration.yaml) 설정은 지원하지 않는다.
  YAML에 kweather가 있으면 설정 항목을 만들지 않고, 지우라고 알린다.
"""
import pytest
from homeassistant import config_entries, data_entry_flow
from homeassistant.const import CONF_MONITORED_CONDITIONS
from homeassistant.core import DOMAIN as HOMEASSISTANT_DOMAIN, HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from custom_components.kweather.const import CONF_AREA, DOMAIN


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
