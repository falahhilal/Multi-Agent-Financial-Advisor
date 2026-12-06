const baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, '');
const REQUEST_TIMEOUT_MS = 720_000;

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  if (!baseUrl) throw new Error('NEXT_PUBLIC_API_BASE_URL is not configured. Set it to the local recommendation service URL.');
  let response: Response;
  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...init,
      signal: init?.signal ?? AbortSignal.timeout(REQUEST_TIMEOUT_MS),
      headers: { 'Content-Type': 'application/json', ...init?.headers }
    });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === 'TimeoutError') {
      throw new Error('The recommendation service did not respond within 12 minutes. Check the backend and try again.');
    }
    throw new Error(`Could not reach the recommendation service at ${baseUrl}. Check that the local API is running and that the browser is using localhost or 127.0.0.1 consistently.`);
  }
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
