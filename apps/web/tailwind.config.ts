import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        accent: {
          DEFAULT: "#0F766E",
          hover: "#0D5E58",
          subtle: "#F2FAF9",
          border: "#CBE8E4",
        },
        surface: {
          DEFAULT: "#FFFFFF",
          subtle: "#FAFAFA",
          hover: "#F5F5F5",
          active: "#EFEFEF",
        },
        line: {
          DEFAULT: "#EAEAEA",
          subtle: "#EFEFEF",
          strong: "#D4D4D4",
        },
        ink: {
          DEFAULT: "#0A0A0A",
          primary: "#171717",
          secondary: "#525252",
          muted: "#737373",
          faint: "#A3A3A3",
        },
      },
      fontFamily: {
        sans: [
          "Inter",
          "-apple-system",
          "BlinkMacSystemFont",
          "PingFang SC",
          "Hiragino Sans GB",
          "Noto Sans CJK SC",
          "Microsoft YaHei",
          "sans-serif",
        ],
        mono: [
          "ui-monospace",
          "SFMono-Regular",
          "SF Mono",
          "Menlo",
          "Monaco",
          "Consolas",
          "monospace",
        ],
      },
    },
  },
  plugins: [],
};

export default config;
