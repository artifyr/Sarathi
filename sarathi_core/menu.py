
import os
import sys
from typing import List, Dict, Any, Optional

def get_key_windows() -> str:
    import msvcrt
    ch = msvcrt.getch()
    if ch in (b'\x00', b'\xe0'):
        ch2 = msvcrt.getch()
        if ch2 == b'H':
            return 'up'
        elif ch2 == b'P':
            return 'down'
        elif ch2 == b'K':
            return 'left'
        elif ch2 == b'M':
            return 'right'
        elif ch2 == b'I':
            return 'page_up'
        elif ch2 == b'Q':
            return 'page_down'
    elif ch in (b'\r', b'\n'):
        return 'enter'
    elif ch == b' ':
        return 'space'
    elif ch == b'\x1b':
        return 'escape'
    elif ch == b'\x03':
        return 'interrupt'
    elif ch in (b'\x08', b'\x7f'):
        return 'backspace'
    elif len(ch) == 1 and 32 <= ord(ch) <= 126:
        return 'char=' + ch.decode('latin1', 'replace')
    return ''

def get_key_unix() -> str:
    import termios, tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
        if ch == '\x1b':
            ch2 = sys.stdin.read(1)
            if ch2 == '[':
                ch3 = sys.stdin.read(1)
                if ch3 == 'A':
                    return 'up'
                elif ch3 == 'B':
                    return 'down'
                elif ch3 == '5':
                    _ = sys.stdin.read(1)
                    return 'page_up'
                elif ch3 == '6':
                    _ = sys.stdin.read(1)
                    return 'page_down'
            return 'escape'
        elif ch in ('\r', '\n'):
            return 'enter'
        elif ch == ' ':
            return 'space'
        elif ch == '\x03':
            return 'interrupt'
        elif ch in ('\x08', '\x7f'):
            return 'backspace'
        elif len(ch) == 1 and 32 <= ord(ch) <= 126:
            return 'char=' + ch
        return ''
    finally:
        termios.tcsetattr(fd, termios.TCSADIAN, old)

def run_interactive_model_menu(options: List[Dict[str, Any]], current_provider: str = '', current_model: str = '') -> Optional[Dict[str, Any]]:
    if not options:
        return None

    if not sys.stdin.isatty():
        return None

    from rich.live import Live
    from rich.console import Console, Group
    from rich.text import Text

    console = Console()
    search_text = ''
    active_list = options
    selected = 0

    for idx, opt in enumerate(options):
        if opt.get('provider') == current_provider:
            if current_model and opt.get('model_name') == current_model:
                selected = idx
                break
            elif not current_model:
                selected = idx
                break

    PAGE_SIZE = 14

    def refilter():
        nonlocal active_list, selected
        if not search_text.strip():
            active_list = options
        else:
            queries = search_text.lower().split()
            filtered = []
            for opt in options:
                c = opt.get('display_category', '')
                p = opt.get('provider', '')
                m = opt.get('model_name', '')
                t = opt.get('tag', '')
                full_str = f"{c} {p} {m} {t}".lower()
                if all(q in full_str for q in queries):
                    filtered.append(opt)
            active_list = filtered
        selected = max(0, min(selected, len(active_list) - 1)) if active_list else 0

    def build_renderable() -> Group:
        total = len(active_list)
        lines = []

        if total == 0:
            lines.append(Text.assemble(('[Interactive Model Selector] ', 'bold cyan'), ('(Type to search | Esc to exit)', 'dim')))
            lines.append(Text.assemble(('Search: ', 'bold yellow'), (search_text, 'bold white')))
            lines.append(Text('─' * 75, style='dim'))
            lines.append(Text('   No models found matching search. Press Backspace to reset.', style='bold red'))
            lines.append(Text('─' * 75, style='dim'))
            return Group(*lines)

        half = PAGE_SIZE // 2
        start_idx = max(0, min(selected - half, total - PAGE_SIZE))
        end_idx = min(total, start_idx + PAGE_SIZE)

        lines.append(Text.assemble(('[Interactive Model Selector] ', 'bold cyan'), ('(Type: Search | ↑/↓: Navigate | Enter/Space: Select | Esc: Exit)', 'dim')))
        srch_disp = ('> ' + search_text) if search_text else '(browsing all models)'
        lines.append(Text.assemble(('Search: ', 'bold yellow'), (srch_disp, 'bold white'), (f' ({total} models available)', 'dim')))
        lines.append(Text('─' * 75, style='dim'))

        for i in range(start_idx, end_idx):
            opt = active_list[i]
            p_name = opt.get('provider', '')
            m_name = opt.get('model_name', '-')
            tag = opt.get('tag', '')
            is_active = (opt.get('provider') == current_provider and (not current_model or opt.get('model_name') == current_model))

            parts = []
            if i == selected:
                parts.append((' > [x] ', 'bold cyan'))
                parts.append((f"{m_name:<46}", 'bold cyan'))
            else:
                parts.append(('   [ ] ', 'dim'))
                parts.append((f"{m_name:<46}", 'white'))

            if p_name:
                parts.append((f" ({p_name})", 'dim'))
            if tag:
                parts.append((f" [{tag}]", 'magenta'))
            if is_active:
                parts.append((' (active)', 'bold green'))

            lines.append(Text.assemble(*parts))

        lines.append(Text('─' * 75, style='dim'))
        return Group(*lines)

    chosen_model: Optional[Dict[str, Any]] = None

    try:
        with Live(build_renderable(), console=console, transient=True, auto_refresh=False) as live:
            while True:
                key = get_key_windows() if os.name == 'nt' else get_key_unix()
                total = len(active_list)

                if key == 'up':
                    if total > 0:
                        selected = (selected - 1) % total
                        live.update(build_renderable(), refresh=True)
                elif key == 'down':
                    if total > 0:
                        selected = (selected + 1) % total
                        live.update(build_renderable(), refresh=True)
                elif key == 'page_up':
                    if total > 0:
                        selected = max(0, selected - 10)
                        live.update(build_renderable(), refresh=True)
                elif key == 'page_down':
                    if total > 0:
                        selected = min(total - 1, selected + 10)
                        live.update(build_renderable(), refresh=True)
                elif key in ('enter', 'space'):
                    if total > 0:
                        chosen_model = active_list[selected]
                        break
                elif key == 'backspace':
                    if search_text:
                        search_text = search_text[:-1]
                        refilter()
                        live.update(build_renderable(), refresh=True)
                elif key.startswith('char='):
                    char_val = key.split('char=', 1)[1]
                    search_text += char_val
                    refilter()
                    live.update(build_renderable(), refresh=True)
                elif key in ('escape', 'interrupt'):
                    chosen_model = None
                    break
    except KeyboardInterrupt:
        chosen_model = None

    return chosen_model
