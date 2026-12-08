"use client";

import React from "react";
import { useCopilotAction } from "@copilotkit/react-core";
import { ConfirmCard } from "@/components/ConfirmCard";
import type { ConfirmDraft } from "@/lib/types";

/** 后端 interrupt 载荷（与 server/copilotkit_runtime.py 对齐） */
export interface ConfirmCardPayload {
  type: string;
  draft: ConfirmDraft;
  is_new: boolean;
  missing_fields?: string[] | null;
  duplicate_hint?: string | null;
}

/**
 * 规格 05 的 CopilotKit 接入点：把后端的 confirm_customer_draft 中断
 * （GraphQL metaEvents: LangGraphInterruptEvent）渲染成可编辑确认卡片。
 * - args.payload = {draft, is_new, missing_fields, duplicate_hint}
 * - 确认 -> respond({confirmed: true, draft})；驳回 -> respond({confirmed: false, reason})
 *   （respond 即 /api/confirm 的 body，后端 resume(thread_id, payload) 恢复图）
 * - ConfirmCard 完整复用（字段可编辑/缺失标红/is_new 双形态/驳回带原因）
 */
export function CopilotActionCard() {
  useCopilotAction({
    name: "confirm_customer_draft",
    parameters: [
      {
        name: "payload",
        type: "object",
        required: true,
        description: "确认卡片载荷：抽取出的客户/跟进字段",
      },
    ],
    renderAndWaitForResponse({ args, status, respond }) {
      const payload = (args as { payload?: ConfirmCardPayload }).payload;
      // render 必须是 ReactElement（1.89 类型约束），空载荷时渲染占位
      return (
        <div className="my-2">
          {payload ? (
            <ConfirmCard
              draft={payload.draft}
              isNew={payload.is_new}
              missing={payload.missing_fields}
              duplicateHint={payload.duplicate_hint}
              // 参数还在流式到达（inProgress）时不可交互；executing 等确认可交互
              disabled={status === "inProgress"}
              onConfirm={(draft) => respond?.({ confirmed: true, draft })}
              onReject={(reason) => respond?.({ confirmed: false, reason })}
            />
          ) : (
            <p className="text-xs text-muted-foreground">正在生成确认卡片…</p>
          )}
        </div>
      );
    },
  });
  return null;
}