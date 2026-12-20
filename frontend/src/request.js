export async function request(path, signal) {
  const response = await fetch(path, { signal });
  if (!response.ok) throw new Error("Impossibile leggere i dati. Verifica che il server locale sia attivo.");
  return response.json();
}
