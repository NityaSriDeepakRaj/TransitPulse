import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        bg: "var(--tp-bg)",
        surface: "var(--tp-surface)",
        border: "var(--tp-border)",
        text: "var(--tp-text)",
        muted: "var(--tp-muted)",
        accent: "var(--tp-accent)",
        "accent-hover": "var(--tp-accent-hover)",
        "accent-soft": "var(--tp-accent-soft)",
        info: "var(--tp-info)",
        severity: {
          low: "var(--tp-severity-low)",
          moderate: "var(--tp-severity-moderate)",
          high: "var(--tp-severity-high)",
          critical: "var(--tp-severity-critical)",
        },
      },
      fontFamily: {
        sans: ["Inter", "Segoe UI", "system-ui", "-apple-system", "sans-serif"],
      },
      boxShadow: {
        soft: "0 1px 3px rgba(31, 41, 51, 0.06), 0 4px 12px rgba(31, 41, 51, 0.04)",
      },
      borderRadius: {
        card: "16px",
        control: "12px",
      },
    },
  },
  plugins: [],
};

export default config;
