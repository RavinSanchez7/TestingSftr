import json
import os

_config: dict | None = None


def load_config() -> dict:
    global _config
    if _config is not None:
        return _config
    config_path = os.path.join(os.path.dirname(__file__), "..", "config.json")
    with open(config_path, "r") as f:
        _config = json.load(f)
    return _config
