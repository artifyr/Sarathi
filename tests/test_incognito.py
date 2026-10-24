import pytest
from unittest.mock import MagicMock
from sarathi_core.commands import commands
from sarathi_core.tools import update_memory

class MockEngine:
    def __init__(self):
        self.incognito_mode = False
        self.system_memory = {}
        self.conversation_history = [{"role": "user", "content": "hi"}]
        self.config = {"paths": {"memory_dir": "./sarathi_memory"}}
        self.save_long_term_memory = MagicMock()
        self.memory_search = MagicMock()

    def clear_session(self):
        self.conversation_history.clear()

def test_incognito_command_toggle():
    eng = MockEngine()
    dummy_render = MagicMock()

    # Turn on
    commands.handlers["/incognito"]["func"](eng, "on", dummy_render)
    assert eng.incognito_mode is True
    assert len(eng.conversation_history) == 0

    # Turn off
    commands.handlers["/incognito"]["func"](eng, "off", dummy_render)
    assert eng.incognito_mode is False

def test_update_memory_blocked_in_incognito():
    eng = MockEngine()
    eng.incognito_mode = True

    res = update_memory(eng, key="user_name", value="Shivaji")
    assert "[Incognito Mode]" in res
    assert len(eng.system_memory) == 0
    assert not eng.save_long_term_memory.called
    assert not eng.memory_search.index_interaction.called
