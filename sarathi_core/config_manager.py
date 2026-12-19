import os
from pathlib import Path
import yaml

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = "config.yaml"


def get_package_root() -> Path:
    """Returns the installed Sarathi package/repo root directory."""
    return PACKAGE_ROOT

DEFAULT_CONFIG = {
    "server": {
        "base_url": "http://127.0.0.1:8082/v1",
        "model_name": "DeepSeek-Coder-V2-Lite-Instruct",
        "ctx_size": 16384,
        "compaction_threshold": 0.75,
        "active_provider": "local"
    },
    "providers": {
        "local": {
            "base_url": "http://127.0.0.1:8082/v1",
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
    "mcp_servers": {
        "context7": {
            "command": "npx",
            "args": ["-y", "@upstash/context7-mcp"]
        },
        "sequential-thinking": {
            "command": "npx",
            "args": ["-y", "@modelcontextprotocol/server-sequential-thinking"]
        },
        "playwright": {
            "command": "npx",
            "args": ["-y", "@playwright/mcp"]
        }
    },
    "paths": {
        "memory_dir": "./sarathi_memory",
        "skills_dir": "./sarathi_memory/skills",
        "custom_tools_dir": "./sarathi_memory/tools",
        "working_dir": "."
    },
    "search": {
        "firecrawl_api_key": "FIRECRAWL_API_KEY",
        "max_results": 5
    },
    "generation": {
        "temperature": 0.6,
        "dynatemp_range": 0.0,
        "dynatemp_exponent": 1.0,
        "top_k": 20,
        "top_p": 0.95,
        "min_p": 0.05,
        "xtc_probability": 0.0,
        "xtc_threshold": 0.1,
        "max_tokens": 2048,
        "system_prompt": ""
    },
    "agentic": {
        "max_iterations": 10,
        "mcp_timeout": 300,
        "mention_search_depth": 10
    },
    "webui": {
        "theme": "system",
        "send_on_enter": True,
        "show_generation_stats": True,
        "show_thought_in_progress": True,
        "always_show_tool_call": False,
        "render_user_markdown": True,
        "render_thinking_markdown": True,
        "use_full_height_code_blocks": True,
        "disable_automatic_scroll": False,
        "always_show_sidebar": True,
        "conversation_tabs": True,
        "show_raw_model_names": False,
        "show_model_quant_info": True,
        "show_model_tags": True,
        "custom_json": "",
        "custom_css": ""
    }
}

def load_config() -> dict:
    if not os.path.exists(CONFIG_PATH):
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or DEFAULT_CONFIG
            # Ensure top-level sections exist
            for section in ["server", "paths", "providers", "mcp_servers", "search", "generation", "agentic", "webui"]:
                if section not in cfg:
                    cfg[section] = dict(DEFAULT_CONFIG.get(section, {}))

            if "generation" in cfg:
                for k, v in DEFAULT_CONFIG["generation"].items():
                    if k not in cfg["generation"]:
                        cfg["generation"][k] = v
            if "agentic" in cfg:
                for k, v in DEFAULT_CONFIG["agentic"].items():
                    if k not in cfg["agentic"]:
                        cfg["agentic"][k] = v
            if "webui" in cfg:
                for k, v in DEFAULT_CONFIG["webui"].items():
                    if k not in cfg["webui"]:
                        cfg["webui"][k] = v
            if "paths" in cfg:
                for k, v in DEFAULT_CONFIG["paths"].items():
                    if k not in cfg["paths"]:
                        cfg["paths"][k] = v
            return cfg
    except Exception:
        return DEFAULT_CONFIG

def save_config(config_data: dict):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        yaml.dump(config_data, f, default_flow_style=False)
