import type { Metadata, Viewport } from "next";
import "./globals.css";
import { Sidebar } from "@/components/Sidebar";

export const metadata: Metadata = {
  title: "PlantLab",
  description:
    "Open-source plant molecular biology literature discovery, institutional-access deep reading, and experiment planning.",
  manifest: "/manifest.json",
};

export const viewport: Viewport = {
  themeColor: "#0F766E",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN">
      <body className="min-h-screen bg-white text-zinc-950 text-[14px]">
        <div className="flex min-h-screen">
          <Sidebar />
          <main className="flex-1 min-w-0 bg-white">{children}</main>
        </div>
      </body>
    </html>
  );
}
