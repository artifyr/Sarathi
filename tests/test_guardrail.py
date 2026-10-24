import os
import pytest
from pathlib import Path
from sarathi_core.guardrail import SarathiGuardrail, SecurityGuardrailError

def test_guardrail_working_dir_validation(tmp_path):
    guardrail = SarathiGuardrail(working_dir=str(tmp_path))
    
    # Valid relative path inside CWD
    test_file = tmp_path / "sample.txt"
    test_file.write_text("hello", encoding="utf-8")
    
    validated = guardrail.validate_path("sample.txt")
    assert validated.resolve() == test_file.resolve()

def test_guardrail_path_traversal_blocked(tmp_path):
    guardrail = SarathiGuardrail(working_dir=str(tmp_path))
    
    # Path attempting traversal outside working dir
    with pytest.raises(SecurityGuardrailError):
        guardrail.validate_path("../../outside.txt")

def test_guardrail_command_classification(tmp_path):
    guardrail = SarathiGuardrail(working_dir=str(tmp_path))
    
    # Safe read command
    cat_safe, reason_safe = guardrail.classify_command("git status")
    assert cat_safe == "SAFE"
    
    # Destructive command
    cat_dang, reason_dang = guardrail.classify_command("rm -rf /")
    assert cat_dang in ["BLOCKED", "DANGEROUS"]
    
    # System modifications
    cat_mod, reason_mod = guardrail.classify_command("git reset --hard HEAD")
    assert cat_mod in ["DANGEROUS", "BLOCKED"]
