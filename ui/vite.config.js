import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const LAUNCHER = process.env.LAUNCHER_URL || "http://127.0.0.1:8765";
const TRUEFORGE = process.env.TRUEFORGE_URL || "http://localhost:8790";

// The browser only ever talks to this origin: /api goes to the launcher, /tf to TrueForge (prefix removed).
const proxy = {
  "/api": { target: LAUNCHER, changeOrigin: false },
  "/tf": { target: TRUEFORGE, changeOrigin: true, rewrite: (p) => p.replace(/^\/tf/, "") },
};

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true, proxy },
  build: { chunkSizeWarningLimit: 900 },
  preview: { port: 4173, strictPort: true, proxy },
  test: { environment: "node", include: ["src/**/*.test.{js,jsx}"] },
});
