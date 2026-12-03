import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-jakarta)", "ui-sans-serif", "system-ui", "sans-serif"],
      },
      colors: {
        canvas: {
          light: "#F5F7FB",
          dark: "#0B101B",
        },
        ink: {
          DEFAULT: "#181C25",
          muted: "#64748B",
        },
        brand: {
          indigo: "#6E78F7",
          sky: "#6FB8F8",
          lavender: "#EEF0FF",
        },
      },
      boxShadow: {
        soft: "0 4px 24px -6px rgba(15, 23, 42, 0.06), 0 1px 3px rgba(15, 23, 42, 0.03)",
        card: "0 10px 35px -12px rgba(79, 86, 217, 0.09), 0 1px 2px rgba(15, 23, 42, 0.04)",
      },
    },
  },
  plugins: [],
};

export default config;
