"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchReminders, fetchTodayTasks } from "@/lib/api";
import type { Reminder, TodayTask } from "@/lib/types";

/**
 * 右侧面板（规格 05 布局）：
 * - 今日待跟进：/api/today-tasks（到期/逾期任务）
 * - 停滞客户提醒：/api/reminders 里 kind=stagnant 的条目
 * 两者都直连 REST（系统服务，不走 Agent —— docs/decisions.md 决策 6）。
 */
export function SidePanel() {
  const [tasks, setTasks] = useState<TodayTask[]>([]);
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [t, r] = await Promise.all([fetchTodayTasks(), fetchReminders()]);
      setTasks(t);
      setReminders(r);
      setError("");
    } catch (err) {
      setError(String(err));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const stagnant = reminders.filter((r) => r.kind === "stagnant");

  return (
    <aside className="flex h-full min-h-0 flex-col gap-3 overflow-y-auto border-l bg-muted/30 p-3">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold">工作面板</h2>
        <Button variant="outline" size="sm" onClick={() => void load()}>
          刷新
        </Button>
      </div>

      {/* shrink-0：卡片是 aside(flex-col) 的弹性子项，默认 flex-shrink 会把卡片压扁、
          内容被 Card 的 overflow-hidden 裁掉且无处滚动；固定自然高度让溢出交给 aside 滚动 */}
      <Card className="shrink-0">
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center gap-2 text-sm">
            今日待跟进
            <Badge variant="secondary">{tasks.length}</Badge>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          {tasks.length === 0 && <p className="text-xs text-muted-foreground">暂无到期任务</p>}
          {tasks.map((t) => (
            <div key={t.id} className="rounded-md border p-2 text-sm">
              <div className="font-medium">{t.title}</div>
              <div className="text-xs text-muted-foreground">
                {t.customer_name ?? "—"}
                {t.due_date ? ` · 到期 ${t.due_date}` : ""}
              </div>
            </div>
          ))}
        </CardContent>
      </Card>

      <Card className="shrink-0">
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center gap-2 text-sm">
            停滞客户提醒
            <Badge variant="secondary">{stagnant.length}</Badge>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          {stagnant.length === 0 && <p className="text-xs text-muted-foreground">无停滞客户</p>}
          {stagnant.map((r) => (
            <div key={`${r.kind}-${r.customer_id}-${r.customer_name}`} className="rounded-md border p-2 text-sm">
              <div className="flex items-center justify-between">
                <span className="font-medium">{r.customer_name}</span>
                <Badge variant="outline">{r.stage ?? "—"}</Badge>
              </div>
              <div className="mt-1 text-xs text-muted-foreground">{r.reason}</div>
            </div>
          ))}
        </CardContent>
      </Card>

      {error && <p className="text-xs text-destructive">{error}</p>}
    </aside>
  );
}