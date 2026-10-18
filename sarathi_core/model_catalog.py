
import os
import json
import urllib.request
from typing import List, Dict, Any, Optional
from rich.console import Console
from rich.prompt import Prompt

console = Console()

BASE_CATALOG: List[Dict[str, Any]] = [
    {"provider": "local", "display_category": "Local", "model_name": "DeepSeek-Coder-V2-Lite-Instruct", "base_url": "http://127.0.0.1:8080/v1", "api_key": "not-needed", "env_key": None, "ctx_size": 16384, "tag": "Local"},
    {"provider": "ollama", "display_category": "Ollama", "model_name": "qwen3.8-27b-uncensored-mtp", "base_url": "https://YOUR-TUNNEL.trycloudflare.com/v1", "api_key": "none-reqd", "env_key": None, "ctx_size": 32768, "tag": "Tunnel"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen3.8-max-prime", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen3.8-flash", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen3.8-max", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen3.7-plus", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen3.7-max", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen3.7-flash", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen3.6-27b", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen3.6-plus", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen3.6-flash", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen3.5-plus", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen3.5-27b", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen3-coder-flash", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen3-coder-plus", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "puter", "display_category": "Qwen (puter.js)", "model_name": "qwen/qwen-2.5-coder-32b-instruct", "base_url": "https://api.puter.com/puterai/openai/v1", "api_key": "PUTER_AUTH_TOKEN", "env_key": "PUTER_AUTH_TOKEN", "ctx_size": 32768, "tag": "Free/Puter"},
    {"provider": "groq", "display_category": "Groq", "model_name": "llama-3.3-70b-versatile", "base_url": "https://api.groq.com/openai/v1", "api_key": "GROQ_API_KEY", "env_key": "GROQ_API_KEY", "ctx_size": 32768, "tag": "Fast"},
    {"provider": "groq", "display_category": "Groq", "model_name": "llama-3.1-8b-instant", "base_url": "https://api.groq.com/openai/v1", "api_key": "GROQ_API_KEY", "env_key": "GROQ_API_KEY", "ctx_size": 32768, "tag": "UltraFast"},
    {"provider": "gemini", "display_category": "Gemini", "model_name": "gemini-2.0-flash", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/", "api_key": "GEMINI_API_KEY", "env_key": "GEMINI_API_KEY", "ctx_size": 32768, "tag": "Google"},
    {"provider": "gemini", "display_category": "Gemini", "model_name": "gemini-1.5-pro", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/", "api_key": "GEMINI_API_KEY", "env_key": "GEMINI_API_KEY", "ctx_size": 65536, "tag": "Google"},
    {"provider": "grok", "display_category": "x Grok", "model_name": "grok-2-latest", "base_url": "https://api.x.ai/v1", "api_key": "XAI_API_KEY", "env_key": "XAI_API_KEY", "ctx_size": 32768, "tag": "xAI"},
    {"provider": "openai", "display_category": "OpenAI", "model_name": "gpt-4o", "base_url": "https://api.openai.com/v1", "api_key": "OPENAI_API_KEY", "env_key": "OPENAI_API_KEY", "ctx_size": 16384, "tag": "OpenAI"},
    {"provider": "openai", "display_category": "OpenAI", "model_name": "gpt-4o-mini", "base_url": "https://api.openai.com/v1", "api_key": "OPENAI_API_KEY", "env_key": "OPENAI_API_KEY", "ctx_size": 32768, "tag": "OpenAI"}
]

CACHE_FILE = os.path.join(os.path.dirname(__file__), 'or_models_cache.json')

def fetch_all_openrouter_models(api_key: Optional[str] = None) -> List[Dict[str, Any]]:
    results = []
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, 'r', encoding='utf-8') as f:
                cached = json.load(f)
                for item in cached:
                    m_id = item.get('id', '')
                    ctx = item.get('ctx', 32768)
                    tag = 'Free' if ':free' in m_id else 'OpenRouter'
                    results.append({
                        "provider": "openrouter",
                        "display_category": "OpenRouter",
                        "model_name": m_id,
                        "base_url": "https://openrouter.ai/api/v1",
                        "api_key": "OPENROUTER_API_KEY",
                        "env_key": "OPENROUTER_API_KEY",
                        "ctx_size": ctx,
                        "tag": tag
                    })
            return results
        except Exception:
            pass

    # Default fallback free models
    return [
        {"provider": "openrouter", "display_category": "OpenRouter", "model_name": "deepseek/deepseek-r1:free", "base_url": "https://openrouter.ai/api/v1", "api_key": "OPENROUTER_API_KEY", "env_key": "OPENROUTER_API_KEY", "ctx_size": 65536, "tag": "Free"},
        {"provider": "openrouter", "display_category": "OpenRouter", "model_name": "deepseek/deepseek-chat:free", "base_url": "https://openrouter.ai/api/v1", "api_key": "OPENROUTER_API_KEY", "env_key": "OPENROUTER_API_KEY", "ctx_size": 65536, "tag": "Free"},
        {"provider": "openrouter", "display_category": "OpenRouter", "model_name": "google/gemini-2.0-flash-exp:free", "base_url": "https://openrouter.ai/api/v1", "api_key": "OPENROUTER_API_KEY", "env_key": "OPENROUTER_API_KEY", "ctx_size": 32768, "tag": "Free"},
        {"provider": "openrouter", "display_category": "OpenRouter", "model_name": "qwen/qwen-2.5-coder-32b-instruct:free", "base_url": "https://openrouter.ai/api/v1", "api_key": "OPENROUTER_API_KEY", "env_key": "OPENROUTER_API_KEY", "ctx_size": 32768, "tag": "Free"},
        {"provider": "openrouter", "display_category": "OpenRouter", "model_name": "meta-llama/llama-3.3-70b-instruct:free", "base_url": "https://openrouter.ai/api/v1", "api_key": "OPENROUTER_API_KEY", "env_key": "OPENROUTER_API_KEY", "ctx_size": 32768, "tag": "Free"}
    ]

MODEL_CATALOG: List[Dict[str, Any]] = [dict(m) for m in BASE_CATALOG]
or_list = fetch_all_openrouter_models()
free = [m for m in or_list if m.get('tag') == 'Free']
others = [m for m in or_list if m.get('tag') != 'Free']
MODEL_CATALOG.extend(free)
MODEL_CATALOG.extend(others)

def ensure_provider_api_key(engine, option: Dict[str, Any]) -> Optional[str]:
    prov_id = option['provider']
    env_var_name = option.get('env_key')
    disp_name = option.get('display_category', prov_id)

    providers = engine.config.setdefault('providers', {})
    existing = providers.get(prov_id, {})

    if not env_var_name or option.get('api_key') in ('not-needed', 'none-reqd'):
        key_used = existing.get('api_key') or option.get('api_key') or 'not-needed'
        if prov_id not in providers:
            providers[prov_id] = {
                'base_url': option['base_url'],
                'model_name': option['model_name'],
                'api_key': key_used,
                'ctx_size': option['ctx_size']
            }
        return key_used

    curr_key = existing.get('api_key', '')
    if curr_key and curr_key != env_var_name and not curr_key.startswith('YOUR_') and curr_key not in ('not-needed', 'none-reqd'):
        return curr_key

    env_val = os.getenv(str(env_var_name), '').strip()
    if env_val and not env_val.startswith('YOUR_'):
        return env_val

    console.print(f"\n[bold yellow][!] API Key / Auth Token required for {disp_name}[/bold yellow]")
    if prov_id == "puter":
        console.print("[dim]Get free Puter auth token from https://puter.com/dashboard (or enter token):[/dim]")
    else:
        console.print(f"[dim]Expected Environment Variable: {env_var_name} or paste your key below:[/dim]")
    try:
        user_key = Prompt.ask(f"[bold cyan]Paste {env_var_name}[/bold cyan]", password=True)
        user_key = user_key.strip()
        if not user_key:
            console.print(f"[yellow]No key entered. Using default reference: {env_var_name}[/yellow]\n")
            return env_var_name

        os.environ[env_var_name] = user_key

        if prov_id not in providers:
            providers[prov_id] = {
                'base_url': option['base_url'],
                'model_name': option['model_name'],
                'api_key': user_key,
                'ctx_size': option['ctx_size']
            }
        else:
            providers[prov_id]['model_name'] = option['model_name']
            providers[prov_id]['api_key'] = user_key

        from sarathi_core.config_manager import save_config
        save_config(engine.config)
        console.print(f"[bold green][OK] Saved {env_var_name} to your config.yaml![/bold green]\n")
        return user_key
    except (KeyboardInterrupt, EOFError):
        console.print('\n[dim]API key prompt cancelled.[/dim]\n')
        return None
