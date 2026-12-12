"use client";

import { useEffect, useRef } from "react";
import {
  isTuziPromptEditMode,
  type PromptEditMode,
  type PromptEditPreset,
  type TuziPromptEditMode,
} from "../lib/processing";

const TUZI_SIZES = [
  ["tuzi_banana_2k", "2K"],
  ["tuzi_banana_4k", "4K"],
  ["tuzi_banana_8k", "8K"],
] as const;
const TUZI_PRESETS = [
  ["seamless_fill", "接循环"],
  ["remove_background", "去除底色"],
] as const satisfies ReadonlyArray<readonly [PromptEditPreset, string]>;

interface Props {
  value: PromptEditMode;
  onChange?: (value: PromptEditMode) => void;
  preset?: PromptEditPreset | null;
  onPresetChange?: (preset: PromptEditPreset | null) => void;
  disabled?: boolean;
}

export default function PromptEditModelSelector({ value, onChange, preset, onPresetChange, disabled = false }: Props) {
  const legacyMode = useRef<"standard" | "pro_4k">("standard");
  const tuziMode = useRef<TuziPromptEditMode>("tuzi_banana_2k");
  const isPro = value === "seedream_pro";
  const isTuzi = isTuziPromptEditMode(value);
  const isLegacy = !isPro && !isTuzi;
  useEffect(() => {
    if (value === "standard" || value === "pro_4k") legacyMode.current = value;
    if (isTuziPromptEditMode(value)) tuziMode.current = value;
  }, [value]);

  const style = (active: boolean) =>
    `min-h-11 rounded-lg border px-1 py-2 text-sm font-semibold transition-all ${active
      ? "border-blue-500 bg-blue-50 text-blue-600 shadow-sm"
      : "border-gray-200 text-gray-700 hover:border-blue-300"} disabled:opacity-50`;

  return (
    <div className="space-y-3">
      <h4 className="text-sm md:text-base font-semibold text-gray-900">模型选择</h4>
      <div className="grid grid-cols-[1fr_1fr_1.35fr] gap-2">
        <button type="button" aria-pressed={isLegacy} disabled={disabled}
          className={style(isLegacy)} onClick={() => onChange?.(legacyMode.current)}>
          模型1
        </button>
        <button type="button" aria-pressed={isPro} disabled={disabled}
          className={style(isPro)} onClick={() => onChange?.("seedream_pro")}>
          模型pro
        </button>
        <button type="button" aria-pressed={isTuzi} disabled={disabled}
          className={`${style(isTuzi)} whitespace-nowrap`} onClick={() => onChange?.(tuziMode.current)}>
          多功能模型
        </button>
      </div>
      {isPro ? (
        <p className="text-xs text-gray-500">当前实测输出2K；积分与模型1的2K模式相同。</p>
      ) : isTuzi ? (
        <div className="space-y-3">
          <div className="space-y-2">
            <h4 className="text-sm font-semibold text-gray-700">多功能模型分辨率</h4>
            <div className="grid grid-cols-3 gap-2">
              {TUZI_SIZES.map(([mode, label]) => (
                <button key={mode} type="button" aria-pressed={value === mode}
                  disabled={disabled} className={style(value === mode)}
                  onClick={() => onChange?.(mode)}>
                  {label}
                </button>
              ))}
            </div>
          </div>
          {onPresetChange && (
            <div className="space-y-2">
              <h4 className="text-sm font-semibold text-gray-700">快捷指令</h4>
              <div className="grid grid-cols-2 gap-2">
                {TUZI_PRESETS.map(([key, label]) => (
                  <button key={key} type="button" disabled={disabled} aria-pressed={preset === key}
                    className={style(preset === key)} onClick={() => onPresetChange(preset === key ? null : key)}>
                    {label}
                  </button>
                ))}
              </div>
              <p className="text-xs text-gray-500">快捷指令不填入输入框。手写指令会取消选中，需手动点击生成。</p>
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-2">
          <h4 className="text-sm font-semibold text-gray-700">模型1输出模式</h4>
          <div className="grid grid-cols-2 gap-3">
            {(["standard", "pro_4k"] as const).map((mode) => (
              <button key={mode} type="button" aria-pressed={value === mode}
                disabled={disabled} className={style(value === mode)}
                onClick={() => onChange?.(mode)}>
                {mode === "standard" ? "2K" : "4K"}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
