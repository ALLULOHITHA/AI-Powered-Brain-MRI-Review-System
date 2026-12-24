/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
      colors: {
        navy: {
          50: '#f0f4f8',
          100: '#d9e2ec',
          200: '#bcccdc',
          300: '#9fb3c8',
          400: '#829ab1',
          500: '#627d98',
          600: '#486581',
          700: '#334e68',
          800: '#1e3a5f',
          900: '#0f2544',
          950: '#0a192f',
        },
        clinical: {
          50: '#f0f7ff',
          100: '#e0effe',
          200: '#bae0fd',
          300: '#7cc8fb',
          400: '#36acf6',
          500: '#0c90e6',
          600: '#0272c4',
          700: '#035b9f',
          800: '#074e83',
          900: '#0c416d',
        },
      },
      boxShadow: {
        card: '0 1px 3px rgba(15, 37, 68, 0.06), 0 4px 12px rgba(15, 37, 68, 0.04)',
        'card-hover': '0 4px 12px rgba(15, 37, 68, 0.08), 0 12px 28px rgba(15, 37, 68, 0.06)',
      },
    },
  },
  plugins: [],
}
