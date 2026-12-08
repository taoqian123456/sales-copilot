/**
 * 顶部栏（规格 05 布局）。纯展示组件（Server Component），无交互。
 */
export function TopBar() {
  return (
    <header className="flex h-14 shrink-0 items-center justify-between border-b px-4">
      <div className="flex items-baseline gap-3">
        <span className="text-base font-semibold tracking-tight">SalesCopilot</span>
        <span className="hidden text-xs text-muted-foreground sm:inline">
          拜访完发段话，客户资产自动建档 —— 不随销售离职流失
        </span>
      </div>
      <span className="text-xs text-muted-foreground">演示账号：demo</span>
    </header>
  );
}