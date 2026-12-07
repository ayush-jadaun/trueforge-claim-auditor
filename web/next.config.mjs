/** The page talks only to the local launcher API (claimaudit/launcher.py), which starts TrueForge sessions. */
const LAUNCHER = process.env.LAUNCHER_URL || "http://127.0.0.1:8765";

export default {
  reactStrictMode: true,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${LAUNCHER}/api/:path*` }];
  },
};
