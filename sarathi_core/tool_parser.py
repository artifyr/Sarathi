import json
import re
from typing import Optional, Dict, Any

def extract_balanced_json(text: str) -> Optional[dict]:
    start_idx = -1
    brace_depth = 0
    in_string = False
    escape = False

    for i, char in enumerate(text):
        if char == '"' and not escape:
            in_string = not in_string
        elif char == '\\' and in_string:
            escape = not escape
            continue
        elif not in_string:
            if char == '{':
                if brace_depth == 0:
                    start_idx = i
                brace_depth += 1
            elif char == '}':
                if brace_depth > 0:
                    brace_depth -= 1
                    if brace_depth == 0 and start_idx != -1:
                        candidate = text[start_idx:i+1]
                        try:
                            data = json.loads(candidate)
                            if isinstance(data, dict):
                                return data
                        except Exception:
                            pass

        escape = False
    return None

def normalize_tool_name(name: Any) -> str:
    s = re.sub(r'[ _]+', '_', str(name).strip())
    return s

def parse_deepseek_or_json_tool_call(response_text: str) -> Optional[Dict[str, Any]]:
    if not response_text:
        return None

    clean_text = response_text.replace('\uff5c', '|').replace('\u2581', ' ')
    clean_text = re.sub(r'<\|.*?\|>', '', clean_text)
    clean_text = re.sub(r'^(?:\s+assistant\s*[:\n]?)+', '', clean_text.strip(), flags=re.IGNORECASE)

    extracted = extract_balanced_json(clean_text)
    if extracted:
        if 'tool' in extracted:
            return {'tool': normalize_tool_name(extracted['tool']), 'args': extracted.get('args', {})}
        if 'function' in extracted:
            return {'tool': normalize_tool_name(extracted['function']), 'args': extracted.get('arguments', extracted.get('parameters', {}))}
        if 'name' in extracted:
            a = extracted.get('args', extracted.get('arguments', extracted.get('parameters', {})))
            return {'tool': normalize_tool_name(extracted['name']), 'args': a}

    return None

def is_potential_tool_call(accumulated_text: str) -> bool:
    norm = accumulated_text.replace('\uff5c', '|').replace('\u2581', ' ')
    stripped = re.sub(r'<\|.*?\|>', '', norm).strip()
    stripped = re.sub(r'^(?:\s*assistant\s*[:\n]?)+', '', stripped, flags=re.IGNORECASE).strip()

    if stripped.startswith(chr(123)) or stripped.startswith(chr(96) * 3):
        return True

    tool_markers = ['<|tool', 'tool calls begin', 'tool call begin', 'tool sep', '```json', '"tool":', '"function":', '"name":']
    return any(marker in norm for marker in tool_markers)

def strip_markdown(text: str) -> str:
    """Strips Markdown syntax (headers, bold, italics, inline backticks, bullet symbols) into clean terminal text."""
    if not text:
        return text
    # Remove markdown headers: e.g. ## Title -> Title
    t = re.sub(r'^(?:[ \t]*#+[ \t]+)', '', text, flags=re.MULTILINE)
    # Remove bold & italics: e.g. **bold**, *italic*, __bold__, _italic_
    t = re.sub(r'[*_]{2,3}(.*?)[*_]{2,3}', r'\1', t)
    t = re.sub(r'[*_](.*?)[*_]', r'\1', t)
    # Remove inline backticks: e.g. `code` -> code
    t = re.sub(r'`([^`]+)`', r'\1', t)
    # Convert markdown bullet points (* or +) to standard clean hyphens
    t = re.sub(r'^[ \t]*[*+][ \t]+', '- ', t, flags=re.MULTILINE)
    return t

def clean_model_output_for_display(text: str) -> str:
    t = text.replace('\uff5c', '|').replace('\u2581', ' ')
    t = re.sub(r'<\|.*?\|>', '', t)
    t = re.sub(r'^\s*assistant\s*[:\n]?', '', t, flags=re.IGNORECASE)
    t = strip_markdown(t)
    return t
