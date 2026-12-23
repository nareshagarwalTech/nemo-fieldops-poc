/** Browser side of tracing: a W3C traceparent on every API call, so the request span has a browser parent ID
 * and the trace ID is known before the response. Cut-first item 2 replaces this with the OTel web SDK. */
function hex(bytes: number): string {
  const a = new Uint8Array(bytes);
  crypto.getRandomValues(a);
  return Array.from(a, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function newTraceparent(): string {
  return `00-${hex(16)}-${hex(8)}-01`;
}
