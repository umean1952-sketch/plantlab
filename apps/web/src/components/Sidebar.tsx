"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import {
  BookOpen,
  Building2,
  CalendarClock,
  Newspaper,
  Settings,
  Sprout,
} from "lucide-react";
import {
  apiFetch,
  type AccessMode,
  type AuthMeResponse,
  type InstitutionProfile,
} from "@/lib/api";

const PRIMARY_NAV = [
  { href: "/", label: "每日推荐", icon: Newspaper },
  { href: "/read", label: "论文精读", icon: BookOpen },
  { href: "/plan", label: "实验规划", icon: CalendarClock },
];

const ACCESS_LABELS: Record<AccessMode, string> = {
  none: "直链访问",
  carsi: "CARSI",
  ezproxy: "EZproxy",
  vpn: "校园 VPN",
  zotero: "Zotero",
};

export function Sidebar() {
  const pathname = usePathname();
  const [workspaceName, setWorkspaceName] = useState<string>("PlantLab");
  const [accessMode, setAccessMode] = useState<AccessMode | null>(null);

  useEffect(() => {
    let active = true;

    apiFetch<AuthMeResponse>("/api/auth/me")
      .then((me) => {
        if (active && me.workspace?.name) {
          setWorkspaceName(me.workspace.name);
        }
      })
      .catch(() => {});

    apiFetch<InstitutionProfile>("/api/institution")
      .then((inst) => {
        if (active) setAccessMode(inst.access_mode);
      })
      .catch(() => {});

    return () => {
      active = false;
    };
  }, [pathname]);

  const settingsActive = pathname.startsWith("/settings");

  return (
    <aside className="sticky top-0 h-screen w-[240px] shrink-0 border-r border-[#EAEAEA] bg-[#FAFAFA] flex flex-col justify-between">
      <div className="flex flex-col">
        {/* Brand Header aligned to 48px TopBar */}
        <div className="h-12 px-4 flex items-center border-b border-[#EAEAEA]">
          <Link
            href="/"
            className="flex items-center gap-2 text-[#0A0A0A] font-semibold text-[14px] tracking-[-0.01em]"
          >
            <span className="flex h-6 w-6 items-center justify-center rounded-md bg-accent text-white shrink-0">
              <Sprout size={14} strokeWidth={1.75} />
            </span>
            <span className="truncate">{workspaceName}</span>
          </Link>
        </div>

        {/* Primary Navigation */}
        <nav className="p-2 space-y-2 mt-2" aria-label="主导航">
          {PRIMARY_NAV.map(({ href, label, icon: Icon }) => {
            const isActive =
              href === "/" ? pathname === "/" : pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                className={`flex h-8 items-center gap-2 px-2 rounded-md text-[14px] transition-colors duration-150 ${
                  isActive
                    ? "bg-[#EFEFEF] text-[#0A0A0A] font-medium"
                    : "text-[#525252] hover:bg-[#F5F5F5] hover:text-[#0A0A0A]"
                }`}
              >
                <Icon
                  size={16}
                  strokeWidth={1.5}
                  className={isActive ? "text-accent shrink-0" : "text-[#737373] shrink-0"}
                />
                <span className="truncate">{label}</span>
              </Link>
            );
          })}
        </nav>
      </div>

      {/* Bottom Utility Area */}
      <div className="p-2 border-t border-[#EAEAEA] space-y-2">
        <Link
          href="/settings"
          className={`flex h-8 items-center justify-between gap-2 px-2 rounded-md text-[14px] transition-colors duration-150 ${
            settingsActive
              ? "bg-[#EFEFEF] text-[#0A0A0A] font-medium"
              : "text-[#525252] hover:bg-[#F5F5F5] hover:text-[#0A0A0A]"
          }`}
        >
          <span className="flex items-center gap-2 min-w-0">
            <Settings
              size={16}
              strokeWidth={1.5}
              className={
                settingsActive
                  ? "text-accent shrink-0"
                  : "text-[#737373] shrink-0"
              }
            />
            <span className="truncate">设置</span>
          </span>
          {accessMode && (
            <span className="inline-flex items-center gap-2 text-[12px] text-[#737373] shrink-0">
              <Building2 size={12} strokeWidth={1.5} className="text-[#737373]" />
              <span>{ACCESS_LABELS[accessMode]}</span>
            </span>
          )}
        </Link>
      </div>
    </aside>
  );
}
