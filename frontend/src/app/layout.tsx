import type { Metadata } from 'next';
import './globals.css';
export const metadata: Metadata = { title: 'PSX Portfolio Intelligence', description: 'Explainable portfolio analysis for Pakistan Stock Exchange investors.' };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) { return <html lang="en"><body>{children}</body></html>; }
