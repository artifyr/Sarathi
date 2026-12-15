import pytest
from fastapi.testclient import TestClient
from sarathi_gateway.server import app
from sarathi_core.config_manager import load_config

@pytest.fixture
def client(tmp_path, monkeypatch):
    import sarathi_core.config_manager as cm
    import sarathi_gateway.server as srv_mod
    # Route all config read/write operations during tests to an isolated temporary file
    temp_config_path = str(tmp_path / "config.test.yaml")
    monkeypatch.setattr(cm, "CONFIG_PATH", temp_config_path)

    # Initialize temporary test config from default
    cm.save_config(cm.DEFAULT_CONFIG)

    return TestClient(app)

def test_get_config_endpoint(client):
    res = client.get("/api/config")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert "generation" in data
    assert "webui" in data
    assert "agentic" in data
    assert "providers" in data

def test_update_config_endpoint(client):
    payload = {
        "generation": {
            "temperature": 0.75,
            "top_p": 0.90,
            "max_tokens": 1024,
            "system_prompt": "You are a test system prompt."
        },
        "webui": {
            "show_generation_stats": True,
            "theme": "dark"
        },
        "agentic": {
            "max_iterations": 12,
            "subagent_model": "meta-llama/llama-3.3-70b-instruct:free",
            "subagent_provider": "openrouter"
        }
    }
    res = client.post("/api/config", json=payload)
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    # Verify updated values in GET /api/config
    check_res = client.get("/api/config")
    assert check_res.status_code == 200
    check_data = check_res.json()
    assert check_data["generation"]["temperature"] == 0.75
    assert check_data["generation"]["top_p"] == 0.90
    assert check_data["generation"]["system_prompt"] == "You are a test system prompt."
    assert check_data["agentic"]["max_iterations"] == 12
    assert check_data["agentic"]["subagent_model"] == "meta-llama/llama-3.3-70b-instruct:free"
    assert check_data["agentic"]["subagent_provider"] == "openrouter"

def test_reset_config_endpoint(client):
    res = client.post("/api/config/reset")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert "config" in data
    assert data["config"]["generation"]["temperature"] == 0.6

def test_get_tools_endpoint(client):
    res = client.get("/api/tools")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert "categories" in data
    assert "core" in data["categories"]
    assert "browser" in data["categories"]
    assert "memory" in data["categories"]
    assert data["total_tools"] > 0
    # Core tools should have list_files, read_file, run_command, etc.
    core_tool_names = [t["name"] for t in data["categories"]["core"]["tools"]]
    assert "list_files" in core_tool_names
    assert "read_file" in core_tool_names
