"""pytest 全局配置。

两条铁律（对应协作规则"风险节点先确认"在测试层的落地）：
1. 测试一律使用独立临时数据库，绝不碰 server/data/crm.db（真实演示数据）。
2. 每个测试函数一个全新库文件，互不污染。
"""
import os
import sys
import tempfile
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

# 必须在任何 crm/agent import 之前设置：整个 pytest 会话的默认路径指向临时库。
# （即使某个测试忘了用隔离 fixture，也不会碰演示库）
os.environ["DATABASE_PATH"] = str(Path(tempfile.gettempdir()) / "sales_copilot_pytest_session.db")

import pytest  # noqa: E402

from crm import db  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_db(monkeypatch, tmp_path):
    """每个测试函数一个独立 SQLite 文件（函数级隔离）。"""
    db_path = tmp_path / "test.db"
    monkeypatch.setattr("crm.db.DATABASE_PATH", str(db_path))
    db.init_db()
    yield