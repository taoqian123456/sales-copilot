"use client";

import React from "react";
import { CopilotKit } from "@copilotkit/react-core";
import { CopilotChat } from "@copilotkit/react-ui";
import { CopilotActionCard } from "@/components/CopilotActionCard";

// 自托管 copilotkit runtime 的 GraphQL 端点（server/copilotkit_runtime.py，/graphql）
const RUNTIME_URL =
  process.env.NEXT_PUBLIC_COPILOT_RUNTIME_URL ?? "http://127.0.0.1:8000/graphql";

/**
 * CopilotKit 演示页（规格 05 路径）：
 * CopilotKit(runtimeUrl) 直连我们自托管的 /graphql runtime，
 * useCopilotAction -> renderAndWaitForResponse 在聊天气泡流里渲染确认卡片。
 * Track A（首页）保留为"无框架版"对照。
 */
export default function CopilotPage() {
  return (
    <main className="mx-auto flex h-screen max-w-3xl flex-col">
      <header className="flex h-12 shrink-0 items-center justify-between border-b px-4">
        <span className="text-sm font-semibold">SalesCopilot × CopilotKit</span>
        <span className="text-xs text-muted-foreground">自托管 runtime：{RUNTIME_URL}</span>
      </header>
      <div className="min-h-0 flex-1">
        <CopilotKit runtimeUrl={RUNTIME_URL}>
          <CopilotActionCard />
          <CopilotChat
            instructions={
              "你是 SalesCopilot 销售跟进助手。用户发来拜访记录时抽取结构化信息，" +
              "需要用户确认后写入 CRM；也可以回答客户查询与跟进提醒。"
            }
          />
        </CopilotKit>
      </div>
    </main>
  );
}