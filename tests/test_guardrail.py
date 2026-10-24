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

def test_guardrail_config_write_blocked(tmp_path):
    guardrail = SarathiGuardrail(working_dir=str(tmp_path))
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("server: test", encoding="utf-8")
    
    # Read is allowed
    assert guardrail.validate_path("config.yaml", write_mode=False) == cfg_file.resolve()
    
    # Write is strictly blocked by guardrail
    with pytest.raises(SecurityGuardrailError, match="strictly prohibited"):
        guardrail.validate_path("config.yaml", write_mode=True)

def test_guardrail_secrets_redaction():
    from sarathi_core.tinyjuice import tiny_juice
    sample = (
        "firecrawl_key: fc-dfdd598525094e8ba53e48a9a1ce325a\n"
        "openai_key: sk-1234567890abcdef1234567890\n"
        "nv_key: nvapi-abcdefghijklmnopqrstuvwxyz1234\n"
        "fake_skfc: skfc_7a8b9c0d1e2f3g4h5i6j7k8l9m0n1o2p3\n"
        "bearer: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.xyz\n"
        "apikey: API_KEY: 9876543210fedcba12345"
    )
    redacted = tiny_juice.redact_secrets(sample)
    assert "fc-dfdd" not in redacted
    assert "sk-1234567" not in redacted
    assert "nvapi-abc" not in redacted
    assert "skfc_7a8b" not in redacted
    assert "***REDACTED" in redacted
