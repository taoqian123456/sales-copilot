// 后端 API 客户端：全部走真实 REST/SSE 端点（对应 docs/frontend-layout.md 的契约）
import type { ConfirmDraft, ConfirmResponse, InterruptPayload, Reminder, TodayTask } from "@/lib/types";

// 本地开发约定后端 uvicorn 起在 8000；部署时用 NEXT_PUBLIC_API_BASE 覆盖
const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://127.0.0.1:8000";

// 最小鉴权：后端把 X-Demo-Token 映射成 owner（多租户）。
// 演示默认 token 与 server/settings.py::DEMO_USERS 的默认值一致；
// 部署时用 NEXT_PUBLIC_DEMO_TOKEN 覆盖（构建期注入）。
const DEMO_TOKEN = process.env.NEXT_PUBLIC_DEMO_TOKEN ?? "demo-token";
const AUTH_HEADERS: Record<string, string> = { "X-Demo-Token": DEMO_TOKEN };

export async function fetchTodayTasks(): Promise<TodayTask[]> {
  const resp = await fetch(`${API_BASE}/api/today-tasks`, { headers: AUTH_HEADERS });
  if (!resp.ok) throw new Error(`today-tasks HTTP ${resp.status}`);
  return resp.json();
}

export async function fetchReminders(): Promise<Reminder[]> {
  const resp = await fetch(`${API_BASE}/api/reminders`, { headers: AUTH_HEADERS });
  if (!resp.ok) throw new Error(`reminders HTTP ${resp.status}`);
  return resp.json();
}

export async function postConfirm(
  threadId: string,
  body: { confirmed: boolean; draft?: ConfirmDraft; reason?: string },
): Promise<ConfirmResponse> {
  const resp = await fetch(`${API_BASE}/api/confirm?thread_id=${encodeURIComponent(threadId)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...AUTH_HEADERS },
    body: JSON.stringify(body),
  });
  if (!resp.ok) throw new Error(`confirm HTTP ${resp.status}`);
  return resp.json();
}

/**
 * SSE 流式对话：解析 /api/chat-stream 的 `event: node|interrupt|done` 帧。
 * 事件顺序：node(router) -> node(extract) -> ... -> interrupt(确认卡片) 或 done(最终回复)。
 */
export async function streamChat(
  threadId: string,
  message: string,
  handlers: {
    onNode?: (node: string) => void;
    onInterrupt?: (payload: InterruptPayload) => void;
    onDone?: (reply: string) => void;
  },
): Promise<void> {
  const resp = await fetch(
    `${API_BASE}/api/chat-stream?thread_id=${encodeURIComponent(threadId)}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", ...AUTH_HEADERS },
      body: JSON.stringify({ message }),
    },
  );
  if (!resp.ok) throw new Error(`chat-stream HTTP ${resp.status}`);
  if (!resp.body) throw new Error("chat-stream: 无响应体");

  const reader = resp.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const handleFrame = (frame: string) => {
    const lines = frame.split("\n");
    const eventLine = lines.find((l) => l.startsWith("event:"));
    const dataLine = lines.find((l) => l.startsWith("data:"));
    if (!eventLine || !dataLine) return;
    const event = eventLine.slice(6).trim();
    const data = dataLine.slice(5).trim();
    if (event === "node") handlers.onNode?.(JSON.parse(data).node);
    else if (event === "interrupt") handlers.onInterrupt?.(JSON.parse(data));
    else if (event === "done") handlers.onDone?.(JSON.parse(data).reply ?? "");
  };

  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx = buffer.indexOf("\n\n");
    while (idx >= 0) {
      const frame = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      if (frame.trim()) handleFrame(frame);
      idx = buffer.indexOf("\n\n");
    }
  }
}