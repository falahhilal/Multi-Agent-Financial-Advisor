'use client';

import { useEffect, useState } from 'react';
import type { components } from '@/types/api.generated';

export type RunResult = components['schemas']['RunResult'];
export const RUN_STORAGE_KEY = 'psx-advisor-run';

const stepNames = new Set([
  'risk_profiler', 'macro', 'sector', 'debate', 'portfolio_constructor'
]);
const stepStatuses = new Set(['succeeded', 'failed', 'skipped']);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isRunResult(value: unknown): value is RunResult {
  if (!isRecord(value) || !isRecord(value.metadata)) return false;
  if (value.status !== 'succeeded' && value.status !== 'failed') return false;
  if (typeof value.as_of_date !== 'string' || typeof value.metadata.run_id !== 'string') return false;
  if (!Array.isArray(value.steps) || !value.steps.every((step) =>
    isRecord(step) && typeof step.step === 'string' && stepNames.has(step.step) &&
    typeof step.status === 'string' && stepStatuses.has(step.status)
  )) return false;
  if (!['risk_profile', 'macro', 'sector', 'debate', 'portfolio'].every((key) =>
    !(key in value) || value[key] === null || isRecord(value[key])
  )) return false;
  const portfolio = value.portfolio;
  const debate = value.debate;
  const risk = value.risk_profile;
  return (!portfolio || isRecord(portfolio) && Array.isArray(portfolio.allocations) && Array.isArray(portfolio.audit_trail)) &&
    (!debate || isRecord(debate) && Array.isArray(debate.arguments)) &&
    (!risk || isRecord(risk) && isRecord(risk.constraints));
}

export function clearLatestRun(): void {
  if (typeof window !== 'undefined') window.sessionStorage.removeItem(RUN_STORAGE_KEY);
}

export function saveLatestRun(run: RunResult): void {
  window.sessionStorage.setItem(RUN_STORAGE_KEY, JSON.stringify(run));
}

export function readLatestRun(): RunResult | null {
  if (typeof window === 'undefined') return null;
  const saved = window.sessionStorage.getItem(RUN_STORAGE_KEY);
  if (!saved) return null;
  try {
    const parsed: unknown = JSON.parse(saved);
    if (isRunResult(parsed)) return parsed;
  } catch {
    // Invalid session data is cleared below.
  }
  clearLatestRun();
  return null;
}

export function useLatestRun(): { run: RunResult | null; ready: boolean } {
  const [run, setRun] = useState<RunResult | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    setRun(readLatestRun());
    setReady(true);
  }, []);
  return { run, ready };
}
