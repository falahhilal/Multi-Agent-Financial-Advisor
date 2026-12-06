import { getUniverseSummary } from '@/lib/universe';
import { OverviewDashboard } from '@/components/overview-dashboard';

export default function OverviewPage() {
  return <OverviewDashboard universe={getUniverseSummary()}/>;
}
