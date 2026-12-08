"""数据访问层：只做 SQLite 的读写，不含业务规则。
业务规则在 services.py —— 保持这一层"纯 SQL"，让它永远好读、好测。

约定：
- 所有函数返回 sqlite3.Row 或 list[sqlite3.Row]，由上层转 dict；
- 每个函数都有可选的 `conn` 参数：传了就复用外层事务的连接（不 commit、不 close），
  不传就自己开一个连接（写完即提交）。`transaction()` 用来把多次写包成一个事务。
"""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from settings import DATABASE_PATH

_SCHEMA = Path(__file__).resolve().parent / "schema.sql"


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row  # 按列名取（r["name"]），比元组下标好读
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def _cursor(conn: sqlite3.Connection | None = None):
    """传 conn 就复用（由外层决定提交/回滚）；不传就自建一个、用完提交并关闭。"""
    own = conn is None
    c = get_conn() if own else conn
    try:
        yield c
        if own:
            c.commit()
    except Exception:
        if own:
            c.rollback()
        raise
    finally:
        if own:
            c.close()


@contextmanager
def transaction():
    """显式事务：建客户 + 写跟进 + 建任务要么全成、要么全不成。

    用法：with db.transaction() as conn: db.insert_customer(..., conn=conn) ...
    """
    conn = get_conn()
    conn.isolation_level = None          # 关掉隐式事务，改用显式 BEGIN
    try:
        conn.execute("BEGIN")
        yield conn
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def init_db() -> None:
    """建表。幂等（CREATE TABLE IF NOT EXISTS），服务每次启动调用。"""
    with get_conn() as conn:
        conn.executescript(_SCHEMA.read_text(encoding="utf-8"))


def _fetch_all(sql: str, params: tuple = (), conn: sqlite3.Connection | None = None) -> list[sqlite3.Row]:
    with _cursor(conn) as c:
        return c.execute(sql, params).fetchall()


def _fetch_one(sql: str, params: tuple = (), conn: sqlite3.Connection | None = None) -> sqlite3.Row | None:
    with _cursor(conn) as c:
        return c.execute(sql, params).fetchone()


# ---------- customers ----------

def insert_customer(name: str, industry: str | None, scale: str | None, owner: str,
                    conn: sqlite3.Connection | None = None) -> int:
    with _cursor(conn) as c:
        cur = c.execute(
            "INSERT INTO customers (name, industry, scale, owner) VALUES (?, ?, ?, ?)",
            (name, industry, scale, owner),
        )
        return cur.lastrowid


def find_customers_by_name(name: str, owner: str | None = None,
                           conn: sqlite3.Connection | None = None) -> list[sqlite3.Row]:
    """精确命中优先；没有精确命中再退到包含匹配。真实"去重"的原始数据来源。

    owner 传入时只在该销售名下查——多租户下不能拿别人的客户做去重。
    """
    if owner:
        rows = _fetch_all("SELECT * FROM customers WHERE name = ? AND owner = ?", (name, owner), conn)
        if rows:
            return rows
        return _fetch_all("SELECT * FROM customers WHERE name LIKE ? AND owner = ?",
                          (f"%{name}%", owner), conn)
    rows = _fetch_all("SELECT * FROM customers WHERE name = ?", (name,), conn)
    if rows:
        return rows
    return _fetch_all("SELECT * FROM customers WHERE name LIKE ?", (f"%{name}%",), conn)


# ---------- contacts ----------

def insert_contact(customer_id: int, name: str, role: str | None, phone: str | None,
                   conn: sqlite3.Connection | None = None) -> int:
    with _cursor(conn) as c:
        cur = c.execute(
            "INSERT INTO contacts (customer_id, name, role, phone) VALUES (?, ?, ?, ?)",
            (customer_id, name, role, phone),
        )
        return cur.lastrowid


# ---------- deals ----------

def insert_deal(customer_id: int, title: str | None, stage: str, amount: float | None,
                conn: sqlite3.Connection | None = None) -> int:
    with _cursor(conn) as c:
        cur = c.execute(
            "INSERT INTO deals (customer_id, title, stage, amount) VALUES (?, ?, ?, ?)",
            (customer_id, title, stage, amount),
        )
        return cur.lastrowid


def get_deal_by_customer(customer_id: int, conn: sqlite3.Connection | None = None) -> sqlite3.Row | None:
    return _fetch_one("SELECT * FROM deals WHERE customer_id = ?", (customer_id,), conn)


def update_deal(customer_id: int, stage: str | None, amount: float | None,
                conn: sqlite3.Connection | None = None) -> None:
    """只更新传入的非空字段（粗粒度工具原则：log_followup 顺带更新阶段/金额）。"""
    with _cursor(conn) as c:
        if stage is not None:
            c.execute(
                "UPDATE deals SET stage = ?, updated_at = datetime('now','localtime') WHERE customer_id = ?",
                (stage, customer_id),
            )
        if amount is not None:
            c.execute(
                "UPDATE deals SET amount = ?, updated_at = datetime('now','localtime') WHERE customer_id = ?",
                (amount, customer_id),
            )


# ---------- followups ----------

def insert_followup(customer_id: int, deal_id: int | None, owner: str, content: str,
                    intent: str | None, next_action: str | None, next_date: str | None,
                    created_at: str | None = None,
                    conn: sqlite3.Connection | None = None) -> int:
    """created_at 可选回填（种子脚本/测试制造历史时间线用；线上默认当前时间）。"""
    if created_at:
        sql = """INSERT INTO followups
                 (customer_id, deal_id, owner, content, intent, next_action, next_date, created_at)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?)"""
        params = (customer_id, deal_id, owner, content, intent, next_action, next_date, created_at)
    else:
        sql = """INSERT INTO followups
                 (customer_id, deal_id, owner, content, intent, next_action, next_date)
                 VALUES (?, ?, ?, ?, ?, ?, ?)"""
        params = (customer_id, deal_id, owner, content, intent, next_action, next_date)
    with _cursor(conn) as c:
        cur = c.execute(sql, params)
        return cur.lastrowid


def get_followups(customer_id: int, conn: sqlite3.Connection | None = None) -> list[sqlite3.Row]:
    """时间线：按时间正序拉全部跟进。"""
    return _fetch_all(
        "SELECT * FROM followups WHERE customer_id = ? ORDER BY created_at, id", (customer_id,), conn
    )


# ---------- tasks ----------

def insert_task(customer_id: int, owner: str, title: str, due_date: str | None,
                conn: sqlite3.Connection | None = None) -> int:
    with _cursor(conn) as c:
        cur = c.execute(
            "INSERT INTO tasks (customer_id, owner, title, due_date) VALUES (?, ?, ?, ?)",
            (customer_id, owner, title, due_date),
        )
        return cur.lastrowid


def list_pending_tasks(owner: str | None, due_on_or_before: str | None,
                       conn: sqlite3.Connection | None = None) -> list[sqlite3.Row]:
    """今日面板数据：status=pending，截止日期在 due_on_or_before（含）之前。
    due_on_or_before 传今天日期字符串时 = "今日到期 + 已逾期"。
    """
    where, params = ["t.status = 'pending'"], []
    if owner:
        where.append("t.owner = ?")
        params.append(owner)
    if due_on_or_before:
        where.append("date(t.due_date) <= ?")
        params.append(due_on_or_before)
    sql = f"""
        SELECT t.*, c.name AS customer_name
        FROM tasks t JOIN customers c ON c.id = t.customer_id
        WHERE {' AND '.join(where)} ORDER BY date(t.due_date), t.id
    """
    return _fetch_all(sql, tuple(params), conn)


# ---------- 组合查询（query_customers / 停滞） ----------

# 每个客户的"最近一条跟进"子查询（SQLite 标量子查询）
_LAST_FOLLOWUP = """
    SELECT id FROM followups WHERE customer_id = c.id
    ORDER BY created_at DESC, id DESC LIMIT 1
"""


def query_customers(owner: str | None = None, stage: str | None = None,
                    min_amount: float | None = None, keyword: str | None = None,
                    conn: sqlite3.Connection | None = None) -> list[sqlite3.Row]:
    """主查询：客户卡片 + deal 阶段/金额 + 最近一条跟进 + 停滞天数。
    停滞天数 = 今天 - max(最近跟进时间, 建档时间)，用 julianday 做日期差。
    """
    where, params = ["1=1"], []
    if owner:
        where.append("c.owner = ?"); params.append(owner)
    if stage:
        if isinstance(stage, (list, tuple)):   # 多阶段并集："高意向" = 需求确认/方案报价/谈判
            where.append(f"d.stage IN ({','.join('?' * len(stage))})")
            params.extend(stage)
        else:
            where.append("d.stage = ?")
            params.append(stage)
    if min_amount is not None:
        where.append("d.amount >= ?"); params.append(min_amount)
    if keyword:
        where.append("(c.name LIKE ? OR c.industry LIKE ? OR f.intent LIKE ?)")
        params += [f"%{keyword}%"] * 3

    sql = f"""
        SELECT c.id, c.name, c.industry, c.scale, c.owner, c.created_at,
               d.stage, d.amount,
               f.content AS last_content, f.intent AS last_intent, f.created_at AS last_followup_at,
               CAST(julianday('now','localtime') - julianday(COALESCE(f.created_at, c.created_at)) AS INT)
                  AS stagnant_days
        FROM customers c
        LEFT JOIN deals d ON d.customer_id = c.id
        LEFT JOIN followups f ON f.id = ({_LAST_FOLLOWUP})
        WHERE {' AND '.join(where)}
        ORDER BY d.stage IS NOT NULL DESC, c.created_at DESC, c.id
    """
    return _fetch_all(sql, tuple(params), conn)