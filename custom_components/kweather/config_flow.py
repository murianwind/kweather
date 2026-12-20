"""Config flow for K-Weather."""
import logging

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback

from .const import AREAS, CONF_AREA, DOMAIN, area_names

# 추가 화면에서 미리 골라 둘 지역 (서울/경기)
DEFAULT_AREA = '01'

_LOGGER = logging.getLogger(__name__)

class KWeatherConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for K-Weather."""

    VERSION = 1
    CONNECTION_CLASS = config_entries.CONN_CLASS_CLOUD_POLL

    def __init__(self):
        """Initialize flow."""
        self._area: str | None = None

    async def async_step_user(self, user_input=None):
        """Handle the initial step."""
        errors = {}

        # 지역 하나만 설정한다. 먼저 열어 둔 화면을 나중에 제출해도 중복이 생기지 않게
        # 입력 처리보다 먼저 검사한다.
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        if user_input is not None:
            self._area          = user_input[CONF_AREA]

            uuid = 'kweather-area-{}'.format(self._area)
            await self.async_set_unique_id(uuid)

            return self.async_create_entry(title=AREAS[self._area].name, data=user_input)

        return self._show_user_form(errors)

    @callback
    def _show_user_form(self, errors=None):
        schema = vol.Schema(
            {
                vol.Required(CONF_AREA, default=DEFAULT_AREA): vol.In(area_names()),
            }
        )

        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors or {}
        )
