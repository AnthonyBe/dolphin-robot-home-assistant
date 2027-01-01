from typing import Any

import probatio as vol
from homeassistant.const import CONF_USERNAME

from ..common.consts import CONF_OTP, CONF_TITLE, DEFAULT_NAME

DATA_KEYS = [CONF_USERNAME]


class ConfigData:
    _username: str | None

    def __init__(self) -> None:
        self._username = None

    @property
    def username(self) -> str | None:
        return self._username

    def update(self, data: dict[str, Any]) -> None:
        self._username = data.get(CONF_USERNAME)

    def to_dict(self) -> dict[str, str | None]:
        return {CONF_USERNAME: self.username}

    def __repr__(self) -> str:
        return f"{self.to_dict()}"

    @staticmethod
    def default_schema(user_input: dict[str, Any] | None) -> vol.Schema:
        if user_input is None:
            user_input = {}

        return vol.Schema(
            {
                vol.Required(
                    CONF_TITLE, default=user_input.get(CONF_TITLE, DEFAULT_NAME)
                ): str,
                vol.Required(CONF_USERNAME, default=user_input.get(CONF_USERNAME)): str,
            }
        )

    @staticmethod
    def otp_schema() -> vol.Schema:
        return vol.Schema({vol.Required(CONF_OTP): str})
