import os
import pytest
from pathlib import Path
from sarathi_core.tools import replace_file_content

class DummyEngine:
    def __init__(self, working_dir):
        self.working_dir = str(working_dir)
        self.config = {"paths": {"memory_dir": "./sarathi_memory"}}
        from sarathi_core.guardrail import SarathiGuardrail
        self.guardrail = SarathiGuardrail(working_dir=self.working_dir)

def test_replace_file_content_success(tmp_path):
    target = tmp_path / "code.py"
    target.write_text("def old_func():\n    return 42\n", encoding="utf-8")
    
    eng = DummyEngine(tmp_path)
    res = replace_file_content(eng, file_path="code.py", target_content="old_func", replacement_content="new_func")
    
    assert "Successfully replaced" in res
    assert "new_func" in target.read_text(encoding="utf-8")
    assert "old_func" not in target.read_text(encoding="utf-8")

def test_replace_file_content_missing_target(tmp_path):
    target = tmp_path / "code.py"
    target.write_text("def existing_func():\n    pass\n", encoding="utf-8")
    
    eng = DummyEngine(tmp_path)
    res = replace_file_content(eng, file_path="code.py", target_content="non_existent_code", replacement_content="replacement")
    assert "Target content was not found" in res

def test_delegate_task_schema_and_model_param():
    from sarathi_core.tools import DelegateTaskInput
    # Test schema validates with model and provider
    inp = DelegateTaskInput(
        task="Test task",
        model="llama-3.3-70b-versatile",
        provider="groq",
        tools_subset="read_file,run_command"
    )
    assert inp.task == "Test task"
    assert inp.model == "llama-3.3-70b-versatile"
    assert inp.provider == "groq"
    assert inp.tools_subset == "read_file,run_command"

def test_subagent_slash_command(monkeypatch):
    import sys
    from sarathi_core.commands import commands
    from unittest.mock import MagicMock
    import sarathi_core.config_manager as cm

    # Mock save_config globally so tests never alter the real config.yaml
    monkeypatch.setattr(cm, "save_config", lambda cfg: None)

    engine = MagicMock()
    engine.model_name = "default-model"
    engine.active_provider = "local"
    engine.config = {
        "paths": {"working_dir": ".", "memory_dir": "./sarathi_memory"},
        "providers": {"groq": {"model_name": "llama-3"}, "local": {}},
        "agentic": {}
    }
    
    # 1. Test status
    res = commands.execute_capture("/subagent status", engine)
    assert "Subagent Execution Configuration" in res

    # 2. Test set model
    res = commands.execute_capture("/subagent model custom-coder-32b", engine)
    assert "Subagent model updated to: custom-coder-32b" in res
    assert engine.config["agentic"]["subagent_model"] == "custom-coder-32b"

    # 3. Test set provider
    res = commands.execute_capture("/subagent provider groq", engine)
    assert "Subagent provider updated to: groq" in res
    assert engine.config["agentic"]["subagent_provider"] == "groq"

    # 4. Test reset
    res = commands.execute_capture("/subagent reset", engine)
    assert "reset to inherit parent model" in res
    assert "subagent_model" not in engine.config["agentic"]
