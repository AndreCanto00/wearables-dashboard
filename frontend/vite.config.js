import { defineConfig } from "vite";

export default defineConfig({
  test: { environment: "jsdom", include: ["tests/**/*.test.jsx"] },
  server: {
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
