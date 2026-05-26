/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // Step 8 palette per spec §0
        base: { 900: '#0b1220', 800: '#0f172a', 700: '#1e293b' },
        accent: { red: '#ee1515', yellow: '#ffcb05' },
        data: {
          1: '#3b82f6',
          2: '#10b981',
          3: '#a855f7',
          4: '#f97316',
        },
      },
      fontFamily: {
        pixel: ['"Press Start 2P"', 'monospace'],
        pixelBig: ['"VT323"', 'monospace'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
        sans: ['system-ui', '-apple-system', 'sans-serif'],
      },
    },
  },
  plugins: [],
}
