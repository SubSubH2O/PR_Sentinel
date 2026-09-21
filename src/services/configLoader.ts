export function parseAppConfig(rawJson: string) {
  // Intentional test flaw: missing try/catch
  return JSON.parse(rawJson);
}
