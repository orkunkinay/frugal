export async function retry() {
  while (true) {
    await fetch('/upstream');
  }
}
export async function request(client) {
  return client.responses.create({ input: 'fixture' });
}
