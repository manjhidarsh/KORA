/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', '"Inter"', "ui-sans-serif", "system-ui", "sans-serif"],
        display: ['"Space Grotesk"', '"Plus Jakarta Sans"', "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        // WHITE theme surfaces. Canvas is white; cards are a hair off-white so
        // they separate cleanly; borders are clearly visible (not faint).
        base: {
          950: "#EEF1F5", // rail + inset toggles
          900: "#FFFFFF", // app canvas (full white)
          800: "#F7F8FA", // cards / panels / bubbles (pops on white)
          700: "#D5DAE3", // borders / dividers / avatar chips (visible)
          600: "#BCC3CF", // skeletons / hover fills / scrollbar
        },
        // Orange — the hero accent.
        accent: {
          DEFAULT: "#EA580C", // button fills (white text)
          hover: "#C2410C",
          soft: "#C2410C", // accent text / icons (readable on white)
        },
        // Blue — secondary / informational.
        info: {
          DEFAULT: "#2563EB",
          soft: "#1D4ED8",
        },
        // Red — danger. Clear and visible on white.
        red: {
          300: "#FCA5A5",
          400: "#F05252",
          500: "#E02424",
          600: "#C81E1E",
        },
        // Gray scale INVERTED for a white theme and biased DARK for visibility:
        // low numbers = near-black (strong) text, high numbers = faint.
        gray: {
          100: "#0A0A0B", // primary text (near black)
          200: "#16161A",
          300: "#232327", // secondary text
          400: "#34343A", // muted text (clearly visible)
          500: "#46464E", // faint text / placeholders
          600: "#5C5C66", // faintest
          700: "#232327",
          800: "#16161A",
          900: "#000000", // strongest headings (pure black)
        },
      },
      keyframes: {
        "fade-in": {
          "0%": { opacity: "0", transform: "translateY(4px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        "pulse-soft": {
          "0%, 100%": { opacity: "0.4" },
          "50%": { opacity: "1" },
        },
        "slide-in-right": {
          "0%": { transform: "translateX(100%)" },
          "100%": { transform: "translateX(0)" },
        },
        "slide-in-left": {
          "0%": { transform: "translateX(-100%)" },
          "100%": { transform: "translateX(0)" },
        },
      },
      animation: {
        "fade-in": "fade-in 0.25s ease-out",
        "pulse-soft": "pulse-soft 1.2s ease-in-out infinite",
        "slide-in-right": "slide-in-right 0.22s cubic-bezier(0.22,1,0.36,1)",
        "slide-in-left": "slide-in-left 0.22s cubic-bezier(0.22,1,0.36,1)",
      },
    },
  },
  plugins: [],
};
