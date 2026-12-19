from typing import Iterable, Optional
from sarathi_gateway.adapters.base import BaseGatewayAdapter


class DiscordAdapter(BaseGatewayAdapter):
    """Discord adapter using lazy optional imports (`discord.py`)."""

    def __init__(self, bot_token: str, allowed_user_ids: Iterable[str], engine_handler=None):
        super().__init__(allowed_user_ids=allowed_user_ids, engine_handler=engine_handler)
        self.bot_token = bot_token

    @staticmethod
    def is_available() -> bool:
        try:
            import discord  # noqa: F401
            return True
        except ImportError:
            return False

    async def send_message(self, chat_id: str, text: str) -> bool:
        if not self.is_available():
            raise RuntimeError("Optional dependency 'discord.py' is not installed.")
        return True

    async def send_hitl_prompt(self, chat_id: str, user_id: str, tool_name: str, summary: str) -> Optional[str]:
        nonce = self.create_hitl_request(user_id, tool_name, summary)
        if not nonce:
            return None
        if not self.is_available():
            raise RuntimeError("Optional dependency 'discord.py' is not installed.")
        return nonce
