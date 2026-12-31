// Files the API serves (uploaded avatars are stored as "/uploads/<name>"): on the API's own host
// when the frontend is hosted elsewhere (VITE_API_BASE_URL), as in the Vercel deployment.
export function apiAsset(path) {
  if (!path || !path.startsWith('/')) return path
  return (import.meta.env.VITE_API_BASE_URL || '') + path
}
