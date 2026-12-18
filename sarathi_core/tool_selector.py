import re
from typing import Dict, Any, Optional, List, Set

CORE_ALWAYS_ON = {'read_file', 'write_file', 'replace_file_content', 'run_command', 'list_files', 'get_runtime_info', 'set_cwd', 'web_search', 'browse_page', 'delegate_task', 'delegate_tasks', 'execute_code', 'get_repo_map'}

# Known profiles for on-demand MCP servers
MCP_SERVER_PROFILES = {
    'git_inspector': {
        'keywords': ['git', 'commit', 'branch', 'repo', 'repository', 'status', 'diff', 'log', 'stash', 'checkout', 'clone', 'push', 'pull'],
        'tools': ['git_status', 'git_log', 'git_branch']
    },
    'system_monitor': {
        'keywords': ['cpu', 'ram', 'memory usage', 'disk', 'hardware', 'system usage', 'snapshot', 'utilization', 'partition', 'storage space', 'telemetry', 'load'],
        'tools': ['cpu_memory_snapshot', 'disk_usage']
    }
}

TOOL_TRIGGERS = {
    ('subagent', 'delegate', 'sub-agent', 'parallel research', 'isolated task', 'background task', 'spawn agent', 'parallel subagents', 'swarm'): {'delegate_task', 'delegate_tasks'},
    ('execute code', 'run python', 'python script', 'sandbox', 'execute_code', 'data analysis'): {'execute_code'},
    ('memory', 'remember', 'recall', 'fact', 'preference', 'note down', 'store fact', 'save fact'): {'update_memory', 'search_memory'},
    ('clear memory', 'reset memory', 'wipe memory', 'delete fact', 'forget', 'erase memory', 'remove fact'): {'clear_memory'},
    ('search past', 'history', 'conversation', 'previous', 'recall past', 'search memory', 'rag', 'knowledge'): {'search_memory'},
    ('skill', 'workflow', 'teach', 'procedure', 'how to'): {'create_skill', 'list_skills', 'read_skill'},
    ('custom tool', 'dynamic tool', 'create tool', 'new tool', 'python tool'): {'create_dynamic_tool'},
    ('web', 'search web', 'google', 'browse', 'online', 'internet', 'url', 'http', 'https', 'scrape', 'fetch url', 'latest news'): {'web_search', 'browse_page'},
    ('cwd', 'working directory', 'change directory', 'set directory', 'cd ', 'switch directory', 'change path'): {'set_cwd'},
    ('replace', 'patch', 'edit line', 'edit block', 'substitute', 'modify file', 'diff'): {'replace_file_content', 'write_file'},
    ('run', 'exec', 'execute', 'terminal', 'shell', 'command', 'powershell', 'bash', 'npm', 'pip', 'python', 'pytest', 'build'): {'run_command'},
    ('cylinder', 'cylinders', 'dasd', 'mainframe', '3390'): {'cyl_to_gb', 'gb_to_cyl'},
    ('git', 'commit', 'branch', 'repo', 'repository', 'status', 'diff', 'log', 'stash'): {'git_status', 'git_log', 'git_branch', 'run_command'},
    ('cpu', 'ram', 'memory usage', 'disk', 'hardware', 'system usage', 'snapshot', 'partitions', 'storage'): {'cpu_memory_snapshot', 'disk_usage'},
}

def identify_needed_mcp_servers(query: str, available_mcp_servers: List[str]) -> List[str]:
    query_lower = query.lower()
    needed: List[str] = []
    for srv_name in available_mcp_servers:
        profile = MCP_SERVER_PROFILES.get(srv_name, {})
        keywords = profile.get('keywords', [srv_name.replace('_', ' '), srv_name])
        tools = profile.get('tools', [])
        if any(kw in query_lower for kw in keywords) or any(t in query_lower for t in tools):
            needed.append(srv_name)
        elif srv_name.lower() in query_lower:
            needed.append(srv_name)
    return needed

def find_mcp_server_for_tool(tool_name: str, available_mcp_servers: List[str]) -> Optional[str]:
    for srv_name in available_mcp_servers:
        profile = MCP_SERVER_PROFILES.get(srv_name, {})
        if tool_name in profile.get('tools', []):
            return srv_name
        if tool_name.startswith(f'mcp_{srv_name}_'):
            return srv_name
    return None

def select_dynamic_tools(all_tools: Dict[str, Any], query: str, active_tool_name: Optional[str] = None) -> Dict[str, Any]:
    query_lower = query.lower()
    selected = {k: v for k, v in all_tools.items() if k in CORE_ALWAYS_ON}
    if active_tool_name and active_tool_name in all_tools:
        selected[active_tool_name] = all_tools[active_tool_name]
    for keywords, tool_names in TOOL_TRIGGERS.items():
        if any(kw in query_lower for kw in keywords):
            for t in tool_names:
                if t in all_tools:
                    selected[t] = all_tools[t]
    for t_name, t_info in all_tools.items():
        if t_name in selected:
            continue
        clean_name = t_name.replace('_', ' ')
        if t_name.lower() in query_lower or clean_name in query_lower:
            selected[t_name] = t_info
        else:
            tokens = [w for w in t_name.lower().split('_') if len(w) > 3]
            if any(tok in query_lower for tok in tokens):
                selected[t_name] = t_info
    return selected if selected else {k: v for k, v in all_tools.items() if k in CORE_ALWAYS_ON}
