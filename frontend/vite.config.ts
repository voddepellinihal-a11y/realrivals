import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const apiPrefixes = [
  "/auth", "/user", "/challenges", "/routines", "/submissions",
  "/groups", "/game", "/health", "/docs", "/openapi.json", "/redoc",
];

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: Object.fromEntries(
      apiPrefixes.map((prefix) => [prefix, "http://127.0.0.1:8000"]),
    ),
  },
});
