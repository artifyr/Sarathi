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

TOOL_NAME_ALIASES = {
    'firecrawl_search': 'web_search',
    'firecrawl_web_search': 'web_search',
    'search_web': 'web_search',
    'google_search': 'web_search',
    'bash': 'run_command',
    'terminal': 'run_command',
    'shell': 'run_command',
    'execute_command': 'run_command',
    'edit_file': 'replace_file_content',
    'patch_file': 'replace_file_content',
    'replace_content': 'replace_file_content',
    'change_dir': 'set_cwd',
    'change_directory': 'set_cwd',
    'cd': 'set_cwd',
}

def normalize_tool_name(name: Any) -> str:
    s = re.sub(r'[ _]+', '_', str(name).strip()).lower()
    return TOOL_NAME_ALIASES.get(s, s)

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

    tool_markers = ['<tool_call', '<tool', '<|tool', 'tool calls begin', 'tool call begin', 'tool sep', '```json', '"tool":', '"function":', '"name":']
    return any(marker in norm for marker in tool_markers)

def strip_markdown(text: str) -> str:
    """
    Cleans markdown headers and list styling for display while strictly preserving code fences
    (```lang ... ```) and inline code (`...`) so syntax highlighting and copy buttons function properly.
    """
    if not text:
        return text

    # Protect fenced code blocks and inline code with token placeholders that contain no underscores or asterisks
    code_blocks = []
    def save_block(m):
        code_blocks.append(m.group(0))
        return f"\x00SARATHICODEBLOCK{len(code_blocks)-1}\x00"

    # 1. Match fenced code blocks (supporting any language tag, optional whitespace, and \r?\n)
    t = re.sub(r'```[a-zA-Z0-9_\-]*[ \t]*\r?\n[\s\S]*?```', save_block, text)

    # 2. Match inline code snippets
    t = re.sub(r'`[^`\r\n]+`', save_block, t)

    # 3. Remove markdown headers: e.g. ## Title -> Title
    t = re.sub(r'^(?:[ \t]*#+[ \t]+)', '', t, flags=re.MULTILINE)

    # 4. Remove bold & italics: e.g. **bold**, *italic*, __bold__, _italic_
    t = re.sub(r'[*_]{2,3}(.*?)[*_]{2,3}', r'\1', t)
    t = re.sub(r'[*_](.*?)[*_]', r'\1', t)

    # 5. Convert markdown bullet points (* or +) to standard clean hyphens
    t = re.sub(r'^[ \t]*[*+][ \t]+', '- ', t, flags=re.MULTILINE)

    # 6. Restore preserved code blocks
    for idx, cb in enumerate(code_blocks):
        t = t.replace(f"\x00SARATHICODEBLOCK{idx}\x00", cb)

    return t

def remove_tool_call_artifacts(text: str) -> str:
    """Removes JSON tool codeblocks and raw tool call signatures from display text."""
    if not text:
        return text
    # 1. Remove markdown fenced json code blocks containing "tool": or "function":
    t = re.sub(r'```+(?:json)?\s*\{[\s\S]*?"(?:tool|function|name)"[\s\S]*?\}\s*```+', '', text, flags=re.IGNORECASE)
    # 2. Remove unclosed or malformed tool json blocks with backticks
    t = re.sub(r'```+(?:json)?\s*\{[\s\S]*?"(?:tool|function|name)"[\s\S]*$', '', text, flags=re.IGNORECASE)
    # 3. Remove standalone balanced json blocks containing "tool":
    t = re.sub(r'\{[\s\r\n]*"(?:tool|function|name)"\s*:[\s\S]*?\}', '', t, flags=re.IGNORECASE)
    # 4. Remove unclosed standalone tool call JSON
    t = re.sub(r'\{[\s\r\n]*"(?:tool|function|name)"\s*:[\s\S]*$', '', t, flags=re.IGNORECASE)
    # 5. Remove DeepSeek/LLaMA tool call tags
    t = re.sub(r'<\|(?:tool|action)[^>]*\|>[\s\S]*?<\|(?:tool|action)[^>]*\|>', '', t, flags=re.IGNORECASE)
    t = re.sub(r'<\|.*?\|>', '', t)
    return t.strip()

def clean_model_output_for_display(text: str) -> str:
    t = text.replace('\uff5c', '|').replace('\u2581', ' ')
    t = remove_tool_call_artifacts(t)
    t = re.sub(r'^\s*assistant\s*[:\n]?', '', t, flags=re.IGNORECASE)
    t = strip_markdown(t)
    return t.strip()
