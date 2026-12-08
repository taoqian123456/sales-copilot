-- SalesCopilot CRM Schema（SQLite）
-- 对应 docs/04：字段刻意精简，每个字段都要能讲出业务含义。
-- 时间统一 datetime('now','localtime')：demo 显示不怕差 8 小时。

CREATE TABLE IF NOT EXISTS customers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,                  -- 客户公司名
  industry TEXT,                       -- 行业
  scale TEXT,                          -- 规模：小/中/大
  owner TEXT NOT NULL DEFAULT 'demo',  -- 归属销售：团队视角/离职交接的灵魂字段
  created_at TEXT DEFAULT (datetime('now','localtime'))
);
-- 演示期故意不设 UNIQUE(name)：重名/同音的现实由 find_customer 模糊匹配兜底

CREATE TABLE IF NOT EXISTS contacts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  name TEXT NOT NULL,
  role TEXT,                           -- 决策人/影响者/使用者
  phone TEXT
);

CREATE TABLE IF NOT EXISTS deals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  title TEXT,
  stage TEXT DEFAULT '初步接触',       -- 初步接触/需求确认/方案报价/谈判/赢单/输单
  amount REAL,                         -- 预计金额（元）
  updated_at TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS followups (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  deal_id INTEGER REFERENCES deals(id),
  owner TEXT NOT NULL DEFAULT 'demo',  -- 跟进人（会话上下文取，不由模型发挥）
  content TEXT NOT NULL,               -- 跟进内容（保留销售原文）
  intent TEXT,                         -- 客户意向摘要
  next_action TEXT,                    -- 承诺事项/下一步
  next_date TEXT,                      -- 下次跟进日期（"下周三"已解析成具体日期）
  created_at TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  owner TEXT NOT NULL DEFAULT 'demo',  -- 责任人（自动建任务继承 followup.owner）
  title TEXT NOT NULL,
  due_date TEXT,
  status TEXT DEFAULT 'pending'        -- pending/done
);

-- 常用查询索引
CREATE INDEX IF NOT EXISTS idx_followups_customer ON followups(customer_id);
CREATE INDEX IF NOT EXISTS idx_tasks_owner_status ON tasks(owner, status);
CREATE INDEX IF NOT EXISTS idx_customers_owner ON customers(owner);