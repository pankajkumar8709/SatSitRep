/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#07131F", navy: "#0B1F33", navy2: "#12304D", hair: "#24465F", teal: "#0E7C86", tealhi: "#37C2CC",
        amber: "#F28C28", signal: "#E5483A", water: "#2F6FDE", paper: "#EAF2F5", mute: "#8FA6B8",
      },
      fontFamily: {
        display: ["Barlow Condensed", "IBM Plex Sans", "sans-serif"],
        sans: ["IBM Plex Sans", "Noto Sans Devanagari", "sans-serif"],
        mono: ["IBM Plex Mono", "monospace"],
        deva: ["Noto Sans Devanagari", "IBM Plex Sans", "sans-serif"],
      },
      borderRadius: { DEFAULT: "4px" },
      transitionTimingFunction: { out: "cubic-bezier(0.2, 0.8, 0.2, 1)" },
    },
  },
  plugins: [],
};