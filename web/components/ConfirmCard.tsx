"use client";

import React, { useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { DEAL_STAGES, type ConfirmDraft } from "@/lib/types";

interface ConfirmCardProps {
  draft: ConfirmDraft;
  isNew: boolean;
  missing?: string[] | null;
  duplicateHint?: string | null;
  disabled?: boolean;
  onConfirm: (draft: ConfirmDraft) => void;
  onReject: (reason: string) => void;
}

// 建档字段：is_new=true 才展示（规格 05：新客户 = 建档 + 首条跟进）
const PROFILE_FIELDS: { key: keyof ConfirmDraft; label: string; placeholder?: string }[] = [
  { key: "customer_name", label: "客户公司", placeholder: "公司全称" },
  { key: "contact_name", label: "联系人", placeholder: "姓名" },
  { key: "contact_role", label: "角色", placeholder: "如：采购/负责人" },
  { key: "contact_phone", label: "电话", placeholder: "选填" },
  { key: "industry", label: "行业", placeholder: "选填" },
  { key: "scale", label: "规模", placeholder: "小/中/大" },
];

// 跟进字段：两种形态都展示（既有客户只给这些，客户档案字段不重复录入）
const FOLLOWUP_FIELDS: { key: keyof ConfirmDraft; label: string }[] = [
  { key: "needs", label: "需求" },
  { key: "intent", label: "意向摘要" },
  { key: "deal_stage", label: "意向阶段" },
  { key: "amount", label: "预算（元）" },
  { key: "next_action", label: "承诺 / 下一步" },
  { key: "next_date", label: "下次跟进日期" },
];

/**
 * 确认卡片（规格 05 的核心组件）：
 * - 每个字段可直接编辑，缺失字段标红（missing_fields 命中 <-> 输入框红边 + "缺"徽标）
 * - is_new=true 显示"客户建档"组；false 只显示跟进组
 * - duplicate_hint 存在时显示琥珀色提示条（疑似已有客户）
 * - 底部：确认入库 / 驳回（驳回展开原因输入，触发后端 revise 重抽）
 * 注：演示期 deal_stage 用原生 select，避免 Base UI Select 的版本差异踩坑。
 */
export function ConfirmCard({
  draft,
  isNew,
  missing,
  duplicateHint,
  disabled,
  onConfirm,
  onReject,
}: ConfirmCardProps) {
  const [edited, setEdited] = useState<ConfirmDraft>(draft);
  const [showReject, setShowReject] = useState(false);
  const [reason, setReason] = useState("");
  const missingSet = useMemo(() => new Set(missing ?? []), [missing]);

  const set = (key: keyof ConfirmDraft, value: string | number | null) =>
    setEdited((d) => ({
      ...d,
      [key]: value,
      // 用户手动改了金额，就清掉"无法识别"的提示
      ...(key === "amount" ? { amount_warning: null } : null),
    }));

  // 文本字段行
  const textRow = (key: keyof ConfirmDraft, label: string, placeholder?: string) => {
    const isMissing = missingSet.has(key as string);
    return (
      <div key={key} className="grid grid-cols-[100px_1fr] items-center gap-2">
        <Label className={isMissing ? "font-semibold text-destructive" : undefined}>
          {label}
          {isMissing && (
            <Badge variant="destructive" className="ml-1">
              缺
            </Badge>
          )}
        </Label>
        <Input
          value={edited[key] == null ? "" : String(edited[key])}
          disabled={disabled}
          placeholder={placeholder}
          className={isMissing ? "border-destructive" : undefined}
          onChange={(e) => set(key, e.target.value)}
        />
      </div>
    );
  };

  const profileRows = PROFILE_FIELDS.map((f) => textRow(f.key, f.label, f.placeholder));
  const followupRows = FOLLOWUP_FIELDS.map((f) => {
    if (f.key === "deal_stage") {
      return (
        <div key={f.key} className="grid grid-cols-[100px_1fr] items-center gap-2">
          <Label>{f.label}</Label>
          <select
            value={edited.deal_stage ?? ""}
            disabled={disabled}
            className="h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
            onChange={(e) => set("deal_stage", e.target.value || null)}
          >
            <option value="">（未确定）</option>
            {DEAL_STAGES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>
      );
    }
    if (f.key === "amount") {
      return (
        <div key={f.key} className="grid grid-cols-[100px_1fr] items-center gap-2">
          <Label>{f.label}</Label>
          <Input
            type="number"
            value={edited.amount == null ? "" : edited.amount}
            disabled={disabled}
            placeholder="500000 = 50万"
            onChange={(e) => set("amount", e.target.value === "" ? null : Number(e.target.value))}
          />
        </div>
      );
    }
    if (f.key === "next_date") {
      return (
        <div key={f.key} className="grid grid-cols-[100px_1fr] items-center gap-2">
          <Label>{f.label}</Label>
          <Input
            type="date"
            value={edited.next_date ?? ""}
            disabled={disabled}
            onChange={(e) => set("next_date", e.target.value || null)}
          />
        </div>
      );
    }
    return textRow(f.key, f.label);
  });

  return (
    <Card className="w-full">
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle className="text-base">{isNew ? "确认建档" : "确认跟进记录"}</CardTitle>
          <Badge variant={isNew ? "default" : "secondary"}>
            {isNew ? "新客户" : "既有客户"}
          </Badge>
        </div>
        <CardDescription>已自动抽取以下字段，可直接编辑后确认入库；若信息不对，点"驳回"并说明原因。</CardDescription>
      </CardHeader>
      {duplicateHint && (
        <div className="mx-4 mb-2 rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-800 ring-1 ring-amber-200">
          ⚠️ {duplicateHint}
        </div>
      )}
      <CardContent className="space-y-4">
        {edited.amount_warning && (
          <div className="rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-800 ring-1 ring-amber-200">
            ⚠️ {edited.amount_warning}
          </div>
        )}
        {isNew && (
          <div className="space-y-2">
            <div className="text-xs font-semibold text-muted-foreground">客户建档</div>
            <div className="space-y-2">{profileRows}</div>
          </div>
        )}
        <div className="space-y-2">
          <div className="text-xs font-semibold text-muted-foreground">本次跟进</div>
          <div className="space-y-2">{followupRows}</div>
        </div>
      </CardContent>
      <CardFooter className="justify-end gap-2">
        {!showReject ? (
          <>
            <Button variant="outline" disabled={disabled} onClick={() => setShowReject(true)}>
              驳回
            </Button>
            <Button disabled={disabled} onClick={() => onConfirm(edited)}>
              确认入库
            </Button>
          </>
        ) : (
          <div className="flex w-full flex-col gap-2">
            <Textarea
              rows={2}
              value={reason}
              placeholder="驳回原因（将触发重新抽取，最多 2 次）"
              onChange={(e) => setReason(e.target.value)}
            />
            <div className="flex justify-end gap-2">
              <Button variant="ghost" disabled={disabled} onClick={() => setShowReject(false)}>
                返回
              </Button>
              <Button
                variant="destructive"
                disabled={disabled || !reason.trim()}
                onClick={() => onReject(reason)}
              >
                提交驳回
              </Button>
            </div>
          </div>
        )}
      </CardFooter>
    </Card>
  );
}