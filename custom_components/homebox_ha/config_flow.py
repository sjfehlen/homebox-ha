"""Set up Homebox-ha: the server address and an API key."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import HomeboxClient, HomeboxError
from .const import (
    CONF_API_KEY,
    CONF_COLLECTION,
    CONF_URL,
    CONF_VERIFY_SSL,
    DEFAULTS,
    DOMAIN,
    OPT_ADMIN_ONLY,
    OPT_ALLOW_EDITS,
    OPT_FOLLOW,
    OPT_LINK_URL,
    OPT_SCAN_INTERVAL,
    OPT_WARRANTY_DAYS,
)

# Kept out of the translations, which may not contain addresses
PLACEHOLDERS = {"example_url": "https://homebox.example.com"}
LINK_URL = re.compile(r"https?://[^\s/]\S*", re.IGNORECASE)


def _link_field(value: str | None) -> dict[vol.Optional, Any]:
    return {vol.Optional(OPT_LINK_URL, description={"suggested_value": value}): str}


def _link_url(user_input: Mapping[str, Any], errors: dict[str, str]) -> str:
    """The address for links, or "" to use the server address."""
    url = user_input.get(OPT_LINK_URL, "").strip().rstrip("/")
    if url and not LINK_URL.fullmatch(url):
        errors[OPT_LINK_URL] = "invalid_url"
    return url


PASSWORD = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)


def _schema(defaults: Mapping[str, Any], link_url: str | None) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_URL, default=defaults.get(CONF_URL, "http://")): str,
            vol.Required(CONF_API_KEY): PASSWORD,
            vol.Required(
                CONF_VERIFY_SSL, default=defaults.get(CONF_VERIFY_SSL, True)
            ): bool,
            **_link_field(link_url),
        }
    )


class HomeboxConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._link_url = ""
        self._collections: dict[str, str] = {}  # id -> name

    async def _check(
        self, data: dict[str, Any], errors: dict[str, str]
    ) -> dict[str, str] | None:
        """The collections this key can reach."""
        client = HomeboxClient(
            async_get_clientsession(self.hass, data[CONF_VERIFY_SSL]),
            data[CONF_URL],
            data[CONF_API_KEY],
        )
        try:
            return {g["id"]: g["name"] for g in await client.collections()}
        except HomeboxError as err:
            errors["base"] = err.key
            return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            link_url = _link_url(user_input, errors)
            data = _clean(user_input)
            if not errors and (found := await self._check(data, errors)):
                self._data, self._collections = data, found
                self._link_url = link_url
                if len(found) == 1:
                    return await self._async_add(next(iter(found)))
                return await self.async_step_collection()
        return self.async_show_form(
            step_id="user",
            description_placeholders=PLACEHOLDERS,
            data_schema=_schema(user_input or {}, (user_input or {}).get(OPT_LINK_URL)),
            errors=errors,
        )

    async def async_step_collection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return await self._async_add(user_input[CONF_COLLECTION])
        options = [
            selector.SelectOptionDict(value=key, label=name)
            for key, name in self._collections.items()
        ]
        return self.async_show_form(
            step_id="collection",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_COLLECTION): selector.SelectSelector(
                        selector.SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    async def _async_add(self, collection: str) -> ConfigFlowResult:
        await self.async_set_unique_id(collection)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=self._collections[collection],
            data=self._data,
            options={OPT_LINK_URL: self._link_url},
        )

    async def _async_update(
        self,
        entry: ConfigEntry,
        step_id: str,
        user_input: dict[str, Any] | None,
        schema: vol.Schema,
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            options = dict(entry.options)
            # Only reconfigure shows the field; reauth leaves it alone
            if step_id == "reconfigure":
                options[OPT_LINK_URL] = _link_url(user_input, errors)
            data = _clean({**entry.data, **user_input})
            if not errors and (found := await self._check(data, errors)):
                if entry.unique_id in found:
                    return self.async_update_reload_and_abort(
                        entry, data=data, options=options
                    )
                errors["base"] = "wrong_collection"
        return self.async_show_form(
            step_id=step_id,
            data_schema=schema,
            errors=errors,
            description_placeholders=PLACEHOLDERS,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_update(
            self._get_reauth_entry(),
            "reauth_confirm",
            user_input,
            vol.Schema({vol.Required(CONF_API_KEY): PASSWORD}),
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        link_url = (user_input or entry.options).get(OPT_LINK_URL)
        return await self._async_update(
            entry, "reconfigure", user_input, _schema(entry.data, link_url)
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HomeboxOptionsFlow()


def _clean(data: Mapping[str, Any]) -> dict[str, Any]:
    """The connection details; the link address is kept in the options."""
    return {
        **{k: v for k, v in data.items() if k != OPT_LINK_URL},
        CONF_URL: data[CONF_URL].strip().rstrip("/"),
        CONF_API_KEY: data[CONF_API_KEY].strip(),
    }


class HomeboxOptionsFlow(OptionsFlow):
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        options = self.config_entry.options
        errors: dict[str, str] = {}
        if user_input is not None:
            # A cleared box is left out of the input, which reads as empty
            link_url = _link_url(user_input, errors)
            if not errors:
                return self.async_create_entry(
                    data={**options, **user_input, OPT_LINK_URL: link_url}
                )

        def required(key: str) -> vol.Required:
            return vol.Required(key, default=options.get(key, DEFAULTS[key]))

        return self.async_show_form(
            step_id="init",
            description_placeholders=PLACEHOLDERS,
            data_schema=vol.Schema(
                {
                    required(OPT_SCAN_INTERVAL): vol.All(
                        vol.Coerce(int), vol.Range(min=1, max=1440)
                    ),
                    required(OPT_WARRANTY_DAYS): vol.All(
                        vol.Coerce(int), vol.Range(min=1, max=730)
                    ),
                    required(OPT_ADMIN_ONLY): bool,
                    required(OPT_ALLOW_EDITS): bool,
                    required(OPT_FOLLOW): bool,
                    **_link_field((user_input or options).get(OPT_LINK_URL)),
                }
            ),
            errors=errors,
        )
