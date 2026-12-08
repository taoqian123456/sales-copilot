import { Suspense } from "react";
import type { ReactNode } from "react";

// /copilot：CopilotKit 内部 threadId 用 randomUUID()，Next 16 cacheComponents 下预渲染会炸，
// 官方解法（blocking-prerender-random-client）= 用 Suspense 包客户端子树流式渲染。
export default function CopilotLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense
      fallback={
        <div className="flex h-screen items-center justify-center text-sm text-muted-foreground">
          正在加载 CopilotKit…（自托管 runtime 流式渲染）
        </div>
      }
    >
      {children}
    </Suspense>
  );
}