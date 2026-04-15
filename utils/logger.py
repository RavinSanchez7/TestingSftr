import logging
import os
import json
from logging.handlers import RotatingFileHandler

_logger = None


def get_logger() -> logging.Logger:
    global _logger
    if _logger is not None:
        return _logger

    config = _load_config()
    log_cfg = config.get("log", {})
    log_path = log_cfg.get("path", "logs/diagnostic.log")
    max_bytes = log_cfg.get("max_bytes", 5_242_880)
    backup_count = log_cfg.get("backup_count", 3)

    os.makedirs(os.path.dirname(log_path), exist_ok=True)

    _logger = logging.getLogger("PCDiagTool")
    _logger.setLevel(logging.DEBUG)

    fmt = logging.Formatter(
        "[%(asctime)s] %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    fh = RotatingFileHandler(log_path, maxBytes=max_bytes, backupCount=backup_count)
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)

    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)

    _logger.addHandler(fh)
    _logger.addHandler(ch)
    return _logger


def _load_config() -> dict:
    config_path = os.path.join(os.path.dirname(__file__), "..", "config.json")
    try:
        with open(config_path, "r") as f:
            return json.load(f)
    except Exception:
        return {}
