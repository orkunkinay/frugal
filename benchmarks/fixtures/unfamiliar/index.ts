export function readFresh() {
  return fetch('https://example.invalid', { cache: 'no-store' });
}
export function regular() {
  return fetch('https://example.invalid');
}
