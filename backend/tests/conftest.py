"""pytest 全局夹具：统一入口，隔离 settings 与外部服务。

纪律：
- 纯函数测试不依赖 PostgreSQL / Redis / LLM；
- 门控阈值显式传参，不读全局 settings，避免 .env 改动导致测试漂移；
- fixture 内延迟 import，collection 阶段不触发重依赖加载。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# 让 `from app.xxx import ...` 在任意工作目录下都能解析
_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))


@pytest.fixture
def gate():
    """显式阈值的门控实例（enabled=None 不读 settings）。"""
    from app.rag.quality_gate import QualityGate

    return QualityGate(
        proceed_threshold=0.55,
        refuse_threshold=0.30,
        entity_coverage_min=0.60,
        enabled=True,
    )


@pytest.fixture
def verifier():
    """无状态规则质检器实例。"""
    from app.rag.answer_verify import AnswerVerifier

    return AnswerVerifier()
