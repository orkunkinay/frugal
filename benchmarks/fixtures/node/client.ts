export function start() {
  setInterval(() => fetch('/api/items'), 1000);
}
export function bounded() {
  setInterval(() => Date.now(), 1000);
}
// setInterval(() => fetch('/comment-only'), 1000)
