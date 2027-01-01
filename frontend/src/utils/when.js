// A moment from the API (ISO 8601, UTC) in the viewer's own time zone, e.g. "1 Jan, 18:40".
export function when(iso) {
  if (!iso) return '–'
  return new Date(iso).toLocaleString(undefined, {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit'
  })
}
