import { TopBar } from "@/components/TopBar";
import { ChatPanel } from "@/components/ChatPanel";
import { SidePanel } from "@/components/SidePanel";

// 布局：顶栏 + 左侧对话流 + 右侧面板（docs/frontend-layout.md）
export default function Page() {
  return (
    <div className="flex h-screen flex-col">
      <TopBar />
      {/* grid-rows-[minmax(0,1fr)]：把唯一的 grid 行高固化为确定高度，
          否则行按内容自适应（不定高），左右两栏的 h-full/overflow 都无法触发滚动
          （2026-11-22 右侧工作面板滚动问题实证） */}
      <main className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_360px] grid-rows-[minmax(0,1fr)] overflow-hidden">
        <ChatPanel />
        <SidePanel />
      </main>
    </div>
  );
}