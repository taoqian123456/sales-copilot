"use client";

import React, { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { postConfirm, streamChat } from "@/lib/api";
import type { ChatMessage, ConfirmDraft, ConfirmResponse, InterruptPayload } from "@/lib/types";
import { ConfirmCard } from "@/components/ConfirmCard";

type ChatStatus = "idle" | "working" | "awaiting_confirm" | "error";

// 后端 node 名 -> 前端提示文案（/api/chat-stream 的 node 事件）
const NODE_LABELS: Record<string, string> = {
  router: "判断意图…",
  extract: "正在抽取结构化信息…",
  check_missing: "检查必需字段…",
  clarify: "追问补充信息…",
  merge: "合并补充信息…",
  confirm: "生成确认卡片…",
  revise: "重新抽取…",
  mcp_write: "写入 CRM…",
  query_agent: "查询客户…",
  recommend: "生成推荐话术…",
  chat_reply: "思考回复…",
};

/**
 * 左侧对话流（规格 05 布局）：
 * 发拜访记录 -> SSE 流式显示节点进度 -> interrupt 到达时渲染确认卡片
 * -> 确认/驳回走 /api/confirm 恢复同一 thread（唯一 HITL 机制）。
 */
export function ChatPanel() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [status, setStatus] = useState<ChatStatus>("idle");
  const [node, setNode] = useState("");
  const [card, setCard] = useState<InterruptPayload | null>(null);
  // thread_id 懒生成（??=）：避免 useRef(crypto.randomUUID()) 在静态预渲染阶段执行
  const threadId = useRef<string | null>(null);
  const getThreadId = () => (threadId.current ??= crypto.randomUUID());

  const busy = status === "working" || status === "awaiting_confirm";

  const send = async () => {
    const text = input.trim();
    if (!text || busy) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", content: text }]);
    setStatus("working");
    setNode("router");
    setCard(null);
    try {
      await streamChat(getThreadId(), text, {
        onNode: (n) => setNode(n),
        onInterrupt: (p) => {
          setCard(p);
          setStatus("awaiting_confirm");
        },
        onDone: (reply) => {
          setMessages((m) => [...m, { role: "assistant", content: reply }]);
          setStatus("idle");
        },
      });
    } catch (err) {
      setStatus("error");
      setMessages((m) => [...m, { role: "assistant", content: `❌ 调用失败：${String(err)}` }]);
    }
  };

  const handleConfirmResponse = (res: ConfirmResponse) => {
    if (res.status === "awaiting_confirm" && res.interrupt) {
      // 驳回后 revise 重抽 -> 再次挂起 -> 换一张新卡片
      setCard(res.interrupt);
      setStatus("awaiting_confirm");
      return;
    }
    setCard(null);
    setStatus("idle");
    const reply = res.reply;                 // 先提局部变量：TS 的属性收窄不进回调闭包
    if (reply) setMessages((m) => [...m, { role: "assistant", content: reply }]);
  };

  const confirm = async (draft: ConfirmDraft) => {
    setStatus("working");
    try {
      handleConfirmResponse(await postConfirm(getThreadId(), { confirmed: true, draft }));
    } catch (err) {
      setStatus("error");
    }
  };

  const reject = async (reason: string) => {
    setStatus("working");
    try {
      handleConfirmResponse(await postConfirm(getThreadId(), { confirmed: false, reason }));
    } catch (err) {
      setStatus("error");
    }
  };

  const busyText = node ? NODE_LABELS[node] ?? `${node}…` : "处理中…";

  // 对话容器自动滚到底：卡片/回复到达时，确认按钮必须直接可见（录屏实证：
  // 之前停在卡片顶部，折叠线以下的"确认入库/驳回"从不出现在视口内）
  const chatScrollRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = chatScrollRef.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }, [messages, status, card]);

  return (
    <section className="flex h-full min-w-0 min-h-0 flex-col">
      {/* min-h-0 关键：flex 子项默认 min-height:auto，会按内容撑高导致 overflow 永不触发、
          聊天区无法滚动（录屏复盘 2026-11-22 实证：小窗口下滚轮无效，只能缩放页面） */}
      <div ref={chatScrollRef} className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
        {messages.length === 0 && (
          <div className="mx-auto mt-12 max-w-md rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">
            发一段拜访记录试试，例如：
            <br />
            「今天见了聚力软件的刘总，他们对我们的数据分析平台有兴趣，
            预算60万左右，说下周一前要初步方案」
            <br />
            <br />
            系统会抽取客户 / 联系人 / 意向阶段 / 预算 / 承诺事项，
            经你确认后写入 CRM 并自动安排跟进。
          </div>
        )}
        {messages.map((msg, i) => (
          <div key={i} className={msg.role === "user" ? "flex justify-end" : "flex justify-start"}>
            <div
              className={
                msg.role === "user"
                  ? "max-w-[80%] whitespace-pre-wrap rounded-2xl rounded-br-sm bg-primary px-4 py-2 text-sm text-primary-foreground"
                  : "max-w-[80%] whitespace-pre-wrap rounded-2xl rounded-bl-sm bg-muted px-4 py-2 text-sm"
              }
            >
              {msg.content}
            </div>
          </div>
        ))}
        {status === "working" && (
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <span className="inline-block size-2 animate-pulse rounded-full bg-primary" />
            {busyText}
          </div>
        )}
        {status === "awaiting_confirm" && card && (
          <ConfirmCard
            draft={card.draft}
            isNew={card.is_new}
            missing={card.missing_fields}
            duplicateHint={card.duplicate_hint}
            onConfirm={confirm}
            onReject={reject}
          />
        )}
        {status === "error" && (
          <p className="text-xs text-destructive">出错了，请检查后端服务是否在 8000 端口。</p>
        )}
      </div>

      <div className="flex items-center gap-2 border-t p-3">
        <Input
          value={input}
          placeholder="输入拜访记录，或问『有哪些高意向客户』"
          disabled={busy}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void send()}
        />
        <Button disabled={busy || !input.trim()} onClick={() => void send()}>
          发送
        </Button>
      </div>
    </section>
  );
}