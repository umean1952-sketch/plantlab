"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import {
  BookOpen,
  CalendarClock,
  Newspaper,
  Settings,
  Sprout,
} from "lucide-react";
import { apiFetch, type AuthMeResponse, type HealthInfo } from "@/lib/api";

const NAV_ITEMS = [
  { href: "/", label: "每日推荐", icon: Newspaper },
  { href: "/read", label: "论文精读", icon: BookOpen },
  { href: "/plan", label: "实验规划", icon: CalendarClock },
  { href: "/settings", label: "设置", icon: Settings },
];

export function Sidebar() {
  const pathname = usePathname();
  const [workspaceName, setWorkspaceName] = useState<string | null>(null);
  const [authMode, setAuthMode] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    apiFetch<HealthInfo>("/api/health")
      .then((h) => {
        if (active) setAuthMode(h.auth_mode);
      })
      .catch(() => {});

    apiFetch<AuthMeResponse>("/api/auth/me")
      .then((me) => {
        if (active) setWorkspaceName(me.workspace.name);
      })
      .catch(() => {
        if (active) setWorkspaceName(null);
      });
    return () => {
      active = false;
    };
  }, [pathname]);

  return (
    <aside className="w-[224px] shrink-0 border-r border-zinc-200 bg-zinc-50 flex flex-col justify-between p-4">
      <div className="space-y-6">
        <Link
          href="/"
          className="flex items-center gap-2 px-2 py-2 text-zinc-950 font-semibold text-[16px]"
        >
          <Sprout size={16} className="text-accent shrink-0" />
          <span>PlantLab</span>
        </Link>

        <nav className="space-y-2" aria-label="Primary">
          {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
            const isActive =
              href === "/" ? pathname === "/" : pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                className={`flex items-center gap-2 px-2 py-2 rounded text-[14px] transition-colors ${
                  isActive
                    ? "bg-accent-subtle text-accent font-medium"
                    : "text-zinc-700 hover:bg-zinc-100 hover:text-zinc-950"
                }`}
              >
                <Icon size={16} className="shrink-0" />
                <span>{label}</span>
              </Link>
            );
          })}
        </nav>
      </div>

      <div className="border-t border-zinc-200 pt-4 px-2 space-y-2">
        <div className="text-[12px] text-zinc-950 font-medium truncate">
          {workspaceName || (authMode === "multi" ? "未登录工作区" : "Local PlantLab")}
        </div>
        <div className="text-[12px] text-zinc-500">
          {authMode === "multi" ? "多用户隔离模式" : "单机默认模式"}
        </div>
      </div>
    </aside>
  );
}
