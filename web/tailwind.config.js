/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["IBM Plex Sans", "ui-sans-serif", "system-ui"],
      },
      colors: {
        surface: {
          page: "#fafafa",
          card: "#ffffff",
          muted: "#f4f4f5",
          border: "#e4e4e7",
        },
        severity: {
          critical: "#dc2626",
          high: "#f59e0b",
          medium: "#71717a",
          info: "#e4e4e7",
        },
      },
    },
  },
  plugins: [],
};
