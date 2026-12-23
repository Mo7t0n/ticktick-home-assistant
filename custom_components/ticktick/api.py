"""API for TickTick Integration bound to Home Assistant OAuth."""

from homeassistant.helpers import config_entry_oauth2_flow


class AsyncConfigEntryAuth:
    """Provide TickTick authentication tied to an OAuth2 based config entry."""

    def __init__(self, oauth_session: config_entry_oauth2_flow.OAuth2Session) -> None:
        """Initialize TickTick auth."""
        self._oauth_session = oauth_session

    async def async_get_access_token(self) -> str:
        """Return a valid access token, refreshing it first when needed."""
        await self._oauth_session.async_ensure_token_valid()
        return self._oauth_session.token["access_token"]
