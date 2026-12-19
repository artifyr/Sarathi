import secrets
import threading
import time
from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, Iterable, Optional, Set, Tuple


class BaseGatewayAdapter(ABC):
    """
    Base interface for external chat gateway adapters (Telegram, Discord, Slack).
    Enforces:
    - Strict `allowed_user_ids` verification before touching `SarathiEngine`.
    - Single-use HITL approval nonces so stale buttons/callbacks cannot be replayed.
    """

    def __init__(
        self,
        allowed_user_ids: Iterable[str],
        engine_handler: Optional[Callable[[str, str], str]] = None,
        nonce_ttl_seconds: int = 300,
    ):
        self.allowed_user_ids: Set[str] = {str(uid).strip() for uid in allowed_user_ids if str(uid).strip()}
        self.engine_handler = engine_handler
        self.nonce_ttl_seconds = max(10, int(nonce_ttl_seconds))
        self._lock = threading.Lock()
        self._pending_hitl: Dict[str, Dict[str, Any]] = {}

    def is_authorized(self, user_id: Any) -> bool:
        """Returns True only if `user_id` is explicitly in `allowed_user_ids`."""
        uid = str(user_id).strip()
        return bool(uid) and uid in self.allowed_user_ids

    def create_hitl_request(
        self,
        user_id: Any,
        tool_name: str,
        summary: str,
    ) -> Optional[str]:
        """Creates a single-use approval nonce scoped to an authorized user_id."""
        uid = str(user_id).strip()
        if not self.is_authorized(uid):
            return None
        nonce = secrets.token_urlsafe(16)
        with self._lock:
            self._pending_hitl[nonce] = {
                "user_id": uid,
                "tool_name": tool_name,
                "summary": summary,
                "created_at": time.monotonic(),
                "used": False,
            }
        return nonce

    def resolve_hitl_callback(
        self,
        user_id: Any,
        nonce: str,
        approved: bool,
    ) -> Tuple[bool, str]:
        """
        Validates both the user_id allowlist and single-use nonce before resolving HITL.
        Prevents unauthorized clicks and stale/replayed approval buttons.
        """
        uid = str(user_id).strip()
        if not self.is_authorized(uid):
            return False, "Unauthorized user."

        with self._lock:
            entry = self._pending_hitl.get(nonce)
            if not entry:
                return False, "Invalid or unknown approval nonce."
            if entry["used"]:
                return False, "Approval nonce has already been used (replay rejected)."
            if entry["user_id"] != uid:
                return False, "Approval nonce belongs to a different user."
            if time.monotonic() - entry["created_at"] > self.nonce_ttl_seconds:
                entry["used"] = True
                return False, "Approval nonce has expired."
            entry["used"] = True

        decision = "APPROVED" if approved else "DENIED"
        return True, f"{decision} ({entry['tool_name']})"

    async def handle_incoming_message(self, user_id: Any, text: str) -> Optional[str]:
        """Drops unauthorized users immediately before touching SarathiEngine."""
        if not self.is_authorized(user_id):
            return None
        clean_text = (text or "").strip()
        if not clean_text:
            return None
        if not self.engine_handler:
            return "Gateway adapter ready, but no engine_handler is attached."
        return self.engine_handler(str(user_id), clean_text)

    @abstractmethod
    async def send_message(self, chat_id: str, text: str) -> bool:
        """Send a message back to the chat platform."""

    @abstractmethod
    async def send_hitl_prompt(self, chat_id: str, user_id: str, tool_name: str, summary: str) -> Optional[str]:
        """Send an interactive Approve / Deny HITL prompt and return its nonce."""
