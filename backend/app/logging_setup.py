"""集中日志配置：默认输出到控制台，可选同时写入文件（LOG_FILE）。"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from .config import BACKEND_DIR, settings

_configured = False


def setup_logging() -> None:
    """初始化根日志器；重复调用不会重复添加 handler。"""
    global _configured
    if _configured:
        return

    level = getattr(logging, (settings.log_level or "INFO").upper(), logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")

    root = logging.getLogger()
    root.setLevel(level)
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(formatter)
    root.addHandler(stream)

    log_file = (settings.log_file or "").strip()
    if log_file:
        path = Path(log_file)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    _configured = True
