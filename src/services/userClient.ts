export async function fetchUserProfile(userId: string) {
  // Intentional test flaw: missing try/catch around network I/O
  const res = await fetch("https://api.github.com/users/" + userId);
  return await res.json();
}
