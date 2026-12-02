import Link from 'next/link';
import { Landmark } from 'lucide-react';
export function Brand({ light = false }: { light?: boolean }) {
  return <Link href="/" className={`brand ${light ? 'brand-light' : ''}`} aria-label="NAME home">
    <span className="brand-mark"><Landmark size={18} strokeWidth={1.7} /></span>
    <span className="brand-word">NAME<span className="brand-period">.</span></span>
  </Link>;
}
