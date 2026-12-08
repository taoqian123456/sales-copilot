"""造演示数据：30 个客户 + ~80 条跟进 + 停滞样本 + 到期任务（docs/01 D20）。
确定性生成（固定 seed），反复跑不产生漂移；直接调用 services（业务层），
跑完的数据能被查询链路/扫描链路演示直接使用。

运行：cd server && .venv\\Scripts\\python.exe scripts\\seed_data.py
"""
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # server/

from crm import db, services  # noqa: E402

rng = random.Random(42)  # 固定种子：每次生成一样

CUSTOMERS = [  # (公司名, 行业, 规模)
    ("云杉科技", "软件SaaS", "中"), ("蓝海数据", "大数据", "小"), ("磐石制造", "制造业", "大"),
    ("知远咨询", "咨询", "小"), ("恒通物流", "物流", "中"), ("新芽教育", "教育", "小"),
    ("锐进医疗", "医疗器械", "中"), ("飞轮传媒", "广告传媒", "小"), ("青藤农业", "农业数字化", "中"),
    ("天工装备", "工业设备", "大"), ("星图测绘", "测绘地理", "小"), ("合众金融", "金融科技", "大"),
    ("白鹭酒店", "酒店文旅", "中"), ("金石矿业", "矿业", "大"), ("朗月家居", "家居", "中"),
    ("方舟保险", "保险", "中"), ("远望安防", "安防", "小"), ("启航会展", "会展服务", "小"),
    ("明灯能源", "新能源", "大"), ("千帆出海", "跨境电商", "中"), ("墨斗设计", "设计服务", "小"),
    ("回声公关", "公关", "小"), ("极光软件", "软件", "中"), ("北辰零售", "零售连锁", "大"),
    ("广厦地产", "地产", "大"), ("山谷旅游", "旅游", "小"), ("汉唐食品", "食品饮料", "中"),
    ("源点生物", "生物科技", "中"), ("绿洲环保", "环保", "中"), ("鹿鸣文创", "文创", "小"),
]

STAGES = list(services.STAGES[:5])  # 不含"输单"，演示期全是正面
CONTACTS = ["王经理", "李总", "张工", "陈主任", "刘总监", "赵老师", "周主管", "孙老板"]
ROLES = ["决策人", "影响者", "使用者"]

NEXT_ACTIONS = ["发送报价单", "约下周拜访", "补充技术方案", "安排产品演示", "发合同初稿"]


def rand_date_ago(max_days: int) -> date:
    return date.today() - timedelta(days=rng.randint(0, max_days))


def main() -> None:
    db.init_db()
    today = date.today()
    owners = ["demo"]  # 演示期单销售；M4 后按登录用户

    for idx, (name, industry, scale) in enumerate(CUSTOMERS):
        cid = services.create_customer(name, owner="demo", industry=industry, scale=scale,
                                       contact_name=rng.choice(CONTACTS), contact_role=rng.choice(ROLES))
        n = rng.randint(1, 5)                        # 每客户 1-5 条跟进
        stage = "初步接触"
        for j in range(n):
            # 停滞样本：idx%3==0 的客户，"最后一轮"跟进故意放 12~20 天前
            # （created_at 回填历史时间，扫描器/推荐链路才有真实素材）
            if j == n - 1 and idx % 3 == 0:
                days_ago = rng.randint(12, 20)
            else:
                days_ago = rng.randint(0, 35)
            fdate = today - timedelta(days=days_ago)
            # 阶段只前进不后退（demo 数据要讲得出逻辑）
            if rng.random() < 0.4 and stage in services.STAGES[:4]:
                stage = STAGES[STAGES.index(stage) + 1] if stage in STAGES else stage
            amount = rng.choice([None, 100000, 300000, 500000, 800000, 1200000])
            next_action = rng.choice(NEXT_ACTIONS) if j == n - 1 else None
            next_date = (fdate + timedelta(days=rng.randint(3, 10))).isoformat() if next_action else None
            created_at = f"{fdate.isoformat()} {rng.randint(9, 18):02d}:{rng.randint(0, 59):02d}:00"
            services.log_followup(
                cid, "demo",
                content=f"{fdate.isoformat()}：{name} 第{j+1}轮沟通，聊了产品与预算。",
                intent=f"{name} 关注{industry}场景的落地效果，意向{'强' if rng.random() > .5 else '中'}。",
                deal_stage=stage, amount=amount,
                next_action=next_action, next_date=next_date,
                created_at=created_at,
            )

    # 明确制造 2 个"方案报价 + 停滞 12 天"的高意向停滞客户（推荐链路演示素材）
    stagnant_day = today - timedelta(days=12)
    for name in ("云杉科技", "蓝海数据"):
        r = services.find_customer(name)
        if r:
            services.log_followup(
                r[0]["id"], "demo",
                content=f"{stagnant_day.isoformat()}：{name} 对报价方案提出修改意见，说内部要再过一遍。",
                intent="报价阶段，客户说要内部评估，等回复。",
                deal_stage="方案报价", amount=800000,
                next_action="跟进评估结果", next_date=today.isoformat(),
                created_at=f"{stagnant_day.isoformat()} 10:00:00",
            )

    print(f"seed 完成：{len(CUSTOMERS)} 客户 + 若干跟进/任务，可起服务演示查询与扫描。")
    print("试试：curl http://127.0.0.1:8000/api/scan-stagnant?days=7")


if __name__ == "__main__":
    main()