"""Locust 压测脚本：只压只读接口，避免把 LLM 延迟算进服务端性能。

用法（服务需以 LLM_MOCK=1 起，避免触发真实模型）：
    python -m locust -f locustfile.py --headless -u 20 -r 2 -t 30s \
        --host http://127.0.0.1:8013 --csv r20 --only-summary

指标读法：
- 90%/95% 分位看尾部延迟，平均会骗人
- 错误率 = 非 2xx 占比
- 本脚本不压 /api/chat：那条链路含 Agent + 写库，波动大，压不出服务端底
"""
from locust import HttpUser, between, task


class SalesUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        # 最小鉴权：token -> owner
        self.client.headers.update({"X-Demo-Token": "demo-token"})

    @task(5)
    def today_tasks(self):
        self.client.get("/api/today-tasks", name="/api/today-tasks")

    @task(2)
    def reminders(self):
        self.client.get("/api/reminders", name="/api/reminders")

    @task(1)
    def health(self):
        self.client.get("/health", name="/health")
