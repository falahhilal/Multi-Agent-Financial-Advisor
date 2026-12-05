const baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, '');
export const isDemoMode = process.env.NEXT_PUBLIC_DEMO_MODE !== 'false' || !baseUrl;

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  if (!baseUrl) throw new Error('NEXT_PUBLIC_API_BASE_URL is not configured. Start in demo mode or configure the FastAPI URL.');
  const response = await fetch(`${baseUrl}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers }
  });
  if (!response.ok) {
    let message = `Backend request failed (${response.status}).`;
    try {
      const body = await response.json() as { detail?: string | { message?: string } };
      if (typeof body.detail === 'string') message = body.detail;
      else if (body.detail?.message) message = body.detail.message;
    } catch {
      // Keep the HTTP status message when the backend did not return JSON.
    }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}
