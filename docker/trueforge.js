// Permit only the private Compose connector and the configured Azure resource.
const hosts = ["localhost", "127.0.0.1", "mcp"];
if (process.env.AZURE_FOUNDRY_ENDPOINT) {
  const { protocol, hostname } = new URL(process.env.AZURE_FOUNDRY_ENDPOINT);
  if (protocol === "https:" && /^[a-z0-9][a-z0-9-]*\.services\.ai\.azure\.com$/.test(hostname)) hosts.push(hostname);
}
process.env.OUTBOUND_URL_ALLOWED_HOSTS = JSON.stringify(hosts);
process.execve(process.execPath, [process.execPath, "node_modules/@truefoundry/trueforge/dist/cli.js"], process.env);
