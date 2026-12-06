import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

export type UniverseCompany = { ticker: string; name: string; sector: string };
export type UniverseSummary = { version: string; companies: UniverseCompany[]; sectors: string[]; hasCash: boolean };

export function getUniverseSummary(): UniverseSummary {
  const path = resolve(process.cwd(), '..', 'backend', 'universe', 'psx_v1.yaml');
  const source = readFileSync(path, 'utf8');
  const version = source.match(/^version:\s*(\S+)/m)?.[1] ?? 'unknown';
  const companies = source.split(/^  - ticker:\s*/m).slice(1).map((block) => ({
    ticker: block.match(/^([^\r\n]+)/)?.[1]?.trim() ?? '',
    name: block.match(/^    name:\s*(.+)$/m)?.[1]?.trim() ?? '',
    sector: block.match(/^    sector:\s*(.+)$/m)?.[1]?.trim() ?? ''
  })).filter((company) => company.ticker && company.name && company.sector);
  const sectors = [...new Set(companies.map((company) => company.sector))];
  const hasCash = /^  ticker:\s*CASH\s*$/m.test(source);
  return { version, companies, sectors, hasCash };
}
