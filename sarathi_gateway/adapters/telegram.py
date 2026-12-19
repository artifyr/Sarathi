from typing import Iterable, Optional
from sarathi_gateway.adapters.base import BaseGatewayAdapter


class TelegramAdapter(BaseGatewayAdapter):
    """Telegram Bot API adapter using lazy optional imports (`python-telegram-bot`)."""

    def __init__(self, bot_token: str, allowed_user_ids: Iterable[str], engine_handler=None):
        super().__init__(allowed_user_ids=allowed_user_ids, engine_handler=engine_handler)
        self.bot_token = bot_token

    @staticmethod
    def is_available() -> bool:
        try:
            import telegram  # noqa: F401
            return True
        except ImportError:
            return False

    async def send_message(self, chat_id: str, text: str) -> bool:
        if not self.is_available():
            raise RuntimeError("Optional dependency 'python-telegram-bot' is not installed.")
        from telegram import Bot
        bot = Bot(token=self.bot_token)
        await bot.send_message(chat_id=chat_id, text=text)
        return True

    async def send_hitl_prompt(self, chat_id: str, user_id: str, tool_name: str, summary: str) -> Optional[str]:
        nonce = self.create_hitl_request(user_id, tool_name, summary)
        if not nonce:
            return None
        if not self.is_available():
            raise RuntimeError("Optional dependency 'python-telegram-bot' is not installed.")
        from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
        markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("Approve", callback_data=f"hitl:approve:{nonce}"),
                InlineKeyboardButton("Deny", callback_data=f"hitl:deny:{nonce}"),
            ]
        ])
        bot = Bot(token=self.bot_token)
        await bot.send_message(
            chat_id=chat_id,
            text=f"[HITL Approval Required]\nTool: {tool_name}\n{summary}",
            reply_markup=markup,
        )
        return nonce
