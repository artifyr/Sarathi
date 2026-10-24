import pytest
from sarathi_core.tool_parser import parse_deepseek_or_json_tool_call, clean_model_output_for_display, is_potential_tool_call

def test_parse_deepseek_xml_tool_call():
    raw_output = """I need to check the files first.
<tool_call>
{"tool": "list_files", "args": {"directory_path": "."}}
</tool_call>
Here are the files."""
    call = parse_deepseek_or_json_tool_call(raw_output)
    assert call is not None
    assert call["tool"] == "list_files"
    assert call["args"]["directory_path"] == "."

def test_parse_markdown_json_tool_call():
    raw_output = """```json
{
    "tool": "read_file",
    "args": {
        "file_path": "config.yaml"
    }
}
```"""
    call = parse_deepseek_or_json_tool_call(raw_output)
    assert call is not None
    assert call["tool"] == "read_file"
    assert call["args"]["file_path"] == "config.yaml"

def test_parse_raw_json_tool_call():
    raw_output = '{"name": "run_command", "arguments": {"command": "git status"}}'
    call = parse_deepseek_or_json_tool_call(raw_output)
    assert call is not None
    assert call["tool"] == "run_command"
    assert call["args"]["command"] == "git status"

def test_is_potential_tool_call():
    assert is_potential_tool_call("<tool_call>") is True
    assert is_potential_tool_call('```json\n{"tool": "run_command"}') is True
    assert is_potential_tool_call("Just a casual chat message.") is False

def test_clean_model_output_for_display():
    raw = "Prefix text.<tool_call>{\"tool\": \"test\"}</tool_call>Postfix explanation."
    cleaned = clean_model_output_for_display(raw)
    assert "<tool_call>" not in cleaned
    assert "Prefix text" in cleaned
    assert "Postfix explanation" in cleaned

def test_clean_model_output_preserves_codeblocks():
    raw = (
        "Here is the code snippet:\n\n"
        "```html\n"
        "<!DOCTYPE html>\n"
        "<html>\n"
        "  <button onclick=\"alert('hi')\">Click</button>\n"
        "</html>\n"
        "```\n\n"
        "Also see `config.yaml` for options.\n"
        "**Important:** do not edit directly."
    )
    cleaned = clean_model_output_for_display(raw)
    assert "```html" in cleaned
    assert "button onclick" in cleaned
    assert "```" in cleaned
    assert "`config.yaml`" in cleaned
    assert "**Important:**" not in cleaned
    assert "Important: do not edit directly." in cleaned

