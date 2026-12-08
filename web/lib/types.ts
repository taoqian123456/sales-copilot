// 前后端共享的类型定义（与 server/agent/nodes.py::confirm_node 的 interrupt 载荷对齐）

export const DEAL_STAGES = [
  "初步接触",
  "需求确认",
  "方案报价",
  "谈判",
  "赢单",
  "输单",
] as const;

export type DealStage = (typeof DEAL_STAGES)[number];

export interface ConfirmDraft {
  customer_name?: string | null;
  contact_name?: string | null;
  contact_role?: string | null;
  contact_phone?: string | null;
  industry?: string | null;
  scale?: string | null;
  needs?: string | null;
  intent?: string | null;
  deal_stage?: DealStage | null;
  amount?: number | null;
  /** 模型给的金额解析不出来时的提示（后端 nodes.py::_amount_warning） */
  amount_warning?: string | null;
  next_action?: string | null;
  next_date?: string | null;
}

/** /api/chat-stream 的 interrupt 事件载荷（== /api/chat 的 interrupt.value） */
export interface InterruptPayload {
  type: string;
  draft: ConfirmDraft;
  is_new: boolean;
  missing_fields?: string[] | null;
  duplicate_hint?: string | null;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface ConfirmResponse {
  status: "done" | "awaiting_confirm";
  reply?: string | null;
  interrupt?: InterruptPayload | null;
}

export interface TodayTask {
  id: number;
  title: string;
  due_date?: string | null;
  customer_id?: number | null;
  customer_name?: string | null;
}

export interface Reminder {
  kind: "stagnant" | "task_due";
  customer_id?: number | null;
  customer_name?: string | null;
  title?: string | null;
  due_date?: string | null;
  stage?: string | null;
  days?: number | null;
  reason?: string | null;
}