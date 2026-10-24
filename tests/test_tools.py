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
