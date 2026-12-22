"use client";

import type { ReactNode, SelectHTMLAttributes } from "react";
import { AlertCircle, Check, ChevronDown, X } from "lucide-react";

interface TopBarProps {
  title: string;
  meta?: ReactNode;
  center?: ReactNode;
  actions?: ReactNode;
}

export function TopBar({ title, meta, center, actions }: TopBarProps) {
  return (
    <header className="sticky top-0 z-20 h-12 shrink-0 border-b border-[#EAEAEA] bg-white/95 backdrop-blur-sm px-8 flex items-center justify-between gap-4">
      <div className="flex items-center gap-4 min-w-0">
        <h1 className="text-[16px] font-semibold tracking-[-0.01em] text-[#0A0A0A] truncate">
          {title}
        </h1>
        {meta && (
          <div className="flex items-center gap-2 text-[12px] text-[#737373] tabular-nums shrink-0">
            {meta}
          </div>
        )}
      </div>

      {center && <div className="flex items-center">{center}</div>}

      {actions && (
        <div className="flex items-center gap-2 shrink-0">{actions}</div>
      )}
    </header>
  );
}

interface SelectFieldProps extends SelectHTMLAttributes<HTMLSelectElement> {
  wrapperClassName?: string;
}

export function SelectField({
  wrapperClassName = "",
  className = "",
  children,
  ...props
}: SelectFieldProps) {
  return (
    <div className={`relative ${wrapperClassName}`}>
      <select
        {...props}
        className={`h-8 w-full appearance-none rounded-md border border-[#E5E5E5] bg-white pl-2 pr-8 text-[12px] text-[#171717] transition-colors duration-150 hover:border-[#D4D4D4] focus:border-[#0F766E] focus:outline-none cursor-pointer ${className}`}
      >
        {children}
      </select>
      <ChevronDown
        size={14}
        strokeWidth={1.5}
        className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-[#737373]"
      />
    </div>
  );
}

interface ToggleSwitchProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label?: string;
  id?: string;
}

export function ToggleSwitch({
  checked,
  onChange,
  label,
  id,
}: ToggleSwitchProps) {
  return (
    <label
      htmlFor={id}
      className="inline-flex items-center gap-2 cursor-pointer select-none"
    >
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={`relative inline-flex h-4 w-8 shrink-0 items-center rounded-full transition-colors duration-150 ${
          checked ? "bg-accent" : "bg-[#E5E5E5]"
        }`}
      >
        <span
          className={`inline-block h-3 w-3 rounded-full bg-white transition-transform duration-150 ${
            checked ? "translate-x-[18px]" : "translate-x-[2px]"
          }`}
        />
      </button>
      {label && <span className="text-[14px] text-[#171717]">{label}</span>}
    </label>
  );
}

interface NoticeBannerProps {
  tone: "error" | "success";
  message: string;
  onDismiss?: () => void;
}

export function NoticeBanner({ tone, message, onDismiss }: NoticeBannerProps) {
  const isSuccess = tone === "success";
  return (
    <div
      className={`flex items-center justify-between gap-4 border-l-2 py-2 pl-4 pr-2 text-[12px] ${
        isSuccess
          ? "border-accent bg-accent-subtle text-accent"
          : "border-[#0A0A0A] bg-[#FAFAFA] text-[#0A0A0A]"
      }`}
    >
      <div className="flex items-center gap-2 min-w-0">
        {isSuccess ? (
          <Check size={14} strokeWidth={1.5} className="shrink-0" />
        ) : (
          <AlertCircle size={14} strokeWidth={1.5} className="shrink-0" />
        )}
        <span className="truncate">{message}</span>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="关闭提示"
          className="text-[#737373] hover:text-[#0A0A0A] shrink-0"
        >
          <X size={14} strokeWidth={1.5} />
        </button>
      )}
    </div>
  );
}
