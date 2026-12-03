export function shortcut(action, respond) {
  return action === "independent" ? respond() : null;
}
