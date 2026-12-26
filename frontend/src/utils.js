export function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "—";
  return `${date.toISOString().replace("T", " ").slice(0, 16)} UTC`;
}

export function shortId(value, size = 10) {
  return value ? value.slice(0, size) : "—";
}

export function createIdempotencyKey() {
  if (globalThis.crypto?.randomUUID) return `evt_${globalThis.crypto.randomUUID()}`;
  return `evt_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 12)}`;
}
