/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    // Flat design: every box shadow utility is disabled.  Depth comes from
    // borders and surface contrast, never from a glow.
    boxShadow: {
      DEFAULT: "none",
    },
    extend: {
      colors: {
        brand: {
          // Graphite — application background
          base: "#141415",
          // Raised graphite — cards, modals, elevated surfaces
          surface: "#1C1C1F",
          // Flat hairline borders (no glow)
          edge: "#2B2B30",
          "edge-strong": "#3F3F46",
          // Vivid Amber — XP progress + primary accents
          accent: "#F59E0B",
          "accent-soft": "#FBBF24",
          "accent-dim": "#B45309",
          // Slate Blue — action buttons + challenge highlights
          action: "#3B82F6",
          "action-dark": "#2563EB",
          "action-soft": "#1D4ED8",
        },
      },
    },
  },
  plugins: [],
};
