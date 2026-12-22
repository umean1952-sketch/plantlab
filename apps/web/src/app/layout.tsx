import type { Metadata, Viewport } from "next";
import "./globals.css";
import { Sidebar } from "@/components/Sidebar";

export const metadata: Metadata = {
  title: "PlantLab",
  description:
    "Plant molecular biology literature discovery, deep reading, and experiment planning.",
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
      <body className="min-h-screen bg-white text-[#171717] text-[14px] font-sans">
        <div className="flex min-h-screen">
          <Sidebar />
          <main className="flex-1 min-w-0 bg-white flex flex-col">
            {children}
          </main>
        </div>
      </body>
    </html>
  );
}
