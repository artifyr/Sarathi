import os
import yaml

CONFIG_PATH = "config.yaml"

DEFAULT_CONFIG = {
    "server": {
        "base_url": "http://127.0.0.1:8080/v1",
        "model_name": "DeepSeek-Coder-V2-Lite-Instruct",
        "ctx_size": 16384,
        "compaction_threshold": 0.75,
        "active_provider": "local"
    },
    "providers": {
        "local": {
            "base_url": "http://127.0.0.1:8080/v1",
            "model_name": "DeepSeek-Coder-V2-Lite-Instruct",
            "api_key": "not-needed",
            "ctx_size": 16384
        },
        "openrouter": {
            "base_url": "https://openrouter.ai/api/v1",
            "model_name": "meta-llama/llama-3.3-70b-instruct",
            "api_key": "OPENROUTER_API_KEY",
            "ctx_size": 32768
        },
        "groq": {
            "base_url": "https://api.groq.com/openai/v1",
            "model_name": "llama-3.3-70b-versatile",
            "api_key": "GROQ_API_KEY",
            "ctx_size": 32768
        },
        "openai": {
            "base_url": "https://api.openai.com/v1",
            "model_name": "gpt-4o",
            "api_key": "OPENAI_API_KEY",
            "ctx_size": 16384
        }
    },
    "mcp_servers": {},
    "paths": {
        "memory_dir": "./sarathi_memory",
        "skills_dir": "./sarathi_memory/skills",
        "custom_tools_dir": "./sarathi_memory/tools",
        "working_dir": "."
    },
    "search": {
        "firecrawl_api_key": "FIRECRAWL_API_KEY",
        "max_results": 5
    }
}

def load_config() -> dict:
    if not os.path.exists(CONFIG_PATH):
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or DEFAULT_CONFIG
            if "providers" not in cfg:
                cfg["providers"] = DEFAULT_CONFIG["providers"]
            if "mcp_servers" not in cfg:
                cfg["mcp_servers"] = {}
            return cfg
    except Exception:
        return DEFAULT_CONFIG

def save_config(config_data: dict):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        yaml.dump(config_data, f, default_flow_style=False)
