/** Refresh once on an expired access token, but never on auth endpoints. */
export function shouldAttemptRefresh(status: number, path: string, retried: boolean): boolean {
  return status === 401 && !retried && !path.startsWith("/auth/");
}
