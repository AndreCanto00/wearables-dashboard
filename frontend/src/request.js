export async function request(path, signal) {
  const response = await fetch(path, { signal });
  if (!response.ok) throw new Error("Unable to load data. Check that the local server is running.");
  return response.json();
}
