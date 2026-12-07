import Link from 'next/link';
import Image from 'next/image';
export function Brand({ light = false }: { light?: boolean }) {
  return <Link href="/" className={`brand ${light ? 'brand-light' : ''}`} aria-label="Home">
    <Image className="brand-mark" src="/brand/logo.jpg" alt="" width={48} height={36} />
  </Link>;
}
