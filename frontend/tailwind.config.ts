import type { Config } from 'tailwindcss';
const config: Config = {
  content: ['./src/**/*.{js,ts,jsx,tsx,mdx}'],
  theme: { extend: { colors: { navy: '#09182B', gold: '#B69A68', paper: '#F4F3EF' } } },
  plugins: []
};
export default config;
