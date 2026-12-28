import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    // Keep the browser's Host header: the API compares it with Origin to refuse other sites.
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: false } },
  },
  test: {
    environment: "jsdom",
    // Not UTC, so that a time shown in the wrong zone fails a test.
    env: { TZ: "Asia/Kolkata" },
    setupFiles: "./src/test-setup.ts",
    // Vitest blanks CSS by default; tokens.test.ts needs the real token values.
    css: { include: /tokens\.css/ },
  },
});
