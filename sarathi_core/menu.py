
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

    search_text = ''
    active_list = options
    selected = 0

    for idx, opt in enumerate(options):
        if opt.get('provider') == current_provider:
            if current_model and opt.get('model_name') == current_model:
                selected = idx
                break;
            elif not current_model:
                selected = idx
                break

    ESC = chr(27)
    HIDE_CURSOR = ESC + '[?25l'
    SHOW_CURSOR = ESC + '[?25h'
    UP_LINE = ESC + 'A'
    CLEAR_LINE = ESC + '[2K\r'
    PAGE_SIZE = 14

    last_printed_lines = 0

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

    def render_menu(first: bool = False):
        nonlocal last_printed_lines
        total = len(active_list)

        if not first and last_printed_lines > 0:
            sys.stdout.write(UP_LINE * last_printed_lines)

        if total == 0:
            display_lines = 5
            sys.stdout.write(CLEAR_LINE + ESC + '[1;36m[Interactive Model Selector]' + ESC + '[0m ' + ESC + '[2m(Type to search | Esc to exit)' + ESC + '[0m\n')
            sys.stdout.write(CLEAR_LINE + ESC + '[33mSearch: ' + ESC + '[1m' + search_text + ESC + '[0m\n')
            sys.stdout.write(CLEAR_LINE + ESC + '[2m' + ('-' * 75) + ESC + '[0m\n')
            sys.stdout.write(CLEAR_LINE  + '   ' + ESC + '[31mNo models found matching search. Press Backspace to reset.[0m\n')
            sys.stdout.write(CLEAR_LINE + ESC + '[2m' + ('-' * 75) + ESC + '[0m\n')
            sys.stdout.flush()
            last_printed_lines = display_lines
            return

        half = PAGE_SIZE // 2
        start_idx = max(0, min(selected - half, total - PAGE_SIZE))
        end_idx = min(total, start_idx + PAGE_SIZE)

        # Precompute lines to render with section headers
        rendered_rows = []
        prev_cat = None
        for i in range(start_idx, end_idx):
            opt = active_list[i]
            cat_name = opt.get('display_category') or opt.get('provider', '').capitalize()
            if cat_name != prev_cat:
                rendered_rows.append(('header', cat_name))
                prev_cat = cat_name
            rendered_rows.append(('item', i, opt))

        lines_count = 4 + len(rendered_rows)

        for row in rendered_rows:
            if row[0] == 'header':
                c_title = row[1]
                sys.stdout.write(CLEAR_LINE + ESC + '[1;34m─── ' + c_title + ' ───' + ESC + '[0m\n')
            else:
                idx = row[1]
                opt = row[2]
                p_name = opt.get('display_category') or opt.get('provider', '')
                m_name = opt.get('model_name', '-')
                tag = opt.get('tag', '')
                tag_str = (' ' + ESC + '[35m[' + tag + ']' + ESC + '[0m') if tag else ''
                is_active = (opt.get('provider') == current_provider and (not current_model or opt.get('model_name') == current_model))
                active_badge = (' ' + ESC + '[32m(active)' + ESC + '[0m') if is_active else ''

                if idx == selected:
                    sys.stdout.write(CLEAR_LINE + ' ' + ESC + '[1;36m> [x] ' + f"{m_name:<46}" + ESC + '[0m' + tag_str + active_badge + '\n')
                else:
                    sys.stdout.write(CLEAR_LINE + '   [ ] ' + ESC + '[2m' + f"{m_name:<46}" + ESC + '[0m' + tag_str + active_badge + '\n')

        sys.stdout.write(CLEAR_LINE + ESC + '[2m' + ('─' * 75) + ESC + '[0m\n')
        sys.stdout.flush()
        last_printed_lines = lines_count

    sys.stdout.write(HIDE_CURSOR)
    sys.stdout.flush()
    try:
        render_menu(first=True)
        while True:
            key = get_key_windows() if os.name == 'nt' else get_key_unix()
            total = len(active_list)

            if key == 'up':
                if total > 0:
                    selected = (selected - 1) % total
                    render_menu()
            elif key == 'down':
                if total > 0:
                    selected = (selected + 1) % total
                    render_menu()
            elif key == 'page_up':
                if total > 0:
                    selected = max(0, selected - 10)
                    render_menu()
            elif key == 'page_down':
                if total > 0:
                    selected = min(total - 1, selected + 10)
                    render_menu()
            elif key in ('enter', 'space'):
                if total > 0:
                    sys.stdout.write(SHOW_CURSOR + '\n')
                    sys.stdout.flush()
                    return active_list[selected]
            elif key == 'backspace':
                if search_text:
                    search_text = search_text[:-1]
                    refilter()
                    render_menu()
            elif key.startswith('char='):
                char_val = key.split('char=', 1)[1]
                search_text += char_val
                refilter()
                render_menu()
            elif key in ('escape', 'interrupt'):
                sys.stdout.write(SHOW_CURSOR + '\n')
                sys.stdout.flush()
                return None
    finally:
        sys.stdout.write(SHOW_CURSOR)
        sys.stdout.flush()
