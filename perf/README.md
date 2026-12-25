# perf：JMeter 压测脚本

## 这是什么

`today-tasks.jmx`：只压只读接口的 JMeter 5.6 计划。

| 项 | 值 |
|---|---|
| 线程数 | 20 |
| Ramp-up | 5 秒 |
| 循环 | 10 次（总请求 ≈ 200） |
| 目标 | `GET /api/today-tasks` |
| 鉴权 | Header `X-Demo-Token: ${token}` |
| 断言 | 响应码 200 |

**为什么不压 `/api/chat`**：那条链路含 Agent + 写库，波动大；先用只读接口摸服务端底座。

## 跑法

```powershell
# 1) 后端用 mock 模式起（不调真实模型）
cd ..\server
$env:LLM_MOCK="1"
.\.venv\Scripts\python.exe -m uvicorn main:app --port 8000

# 2) 另开窗口，跑到 perf/ 下执行
cd ..\perf
C:\tools\apache-jmeter-5.6.3\bin\jmeter.bat -n -t today-tasks.jmx -l result.jtl -e -o html-report

# 3) 打开报告
start html-report\index.html
```

> `-o` 要求目录不存在或为空；重跑前先删 `html-report` 和 `result.jtl`。

## 看哪几个数

| 指标 | 含义 | 参考 |
|---|---|---|
| `90% Line` / `99% Line` | 90%/99% 请求在多少毫秒内完成 | P95 < 100ms 算好 |
| `Error %` | 非 2xx 比例 | 0% |
| `Throughput` | 每秒请求数 | 越高越好 |

## 下载

- 官方：<https://jmeter.apache.org/download_jmeter.cgi> → `apache-jmeter-5.6.3.zip`
- 国内镜像（下不动时）：<https://mirrors.tuna.tsinghua.edu.cn/apache/jmeter/binaries/>

解压即可用，需要 Java 8+（本机已有 1.8）。
