import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  base: "/command-center/",
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": { target: process.env.RESCUEIQ_API_ORIGIN || "http://127.0.0.1:5000", changeOrigin: true },
      "/login": { target: process.env.RESCUEIQ_API_ORIGIN || "http://127.0.0.1:5000", changeOrigin: true },
      "/logout": { target: process.env.RESCUEIQ_API_ORIGIN || "http://127.0.0.1:5000", changeOrigin: true },
      "/report": { target: process.env.RESCUEIQ_API_ORIGIN || "http://127.0.0.1:5000", changeOrigin: true },
      "/dashboard": { target: process.env.RESCUEIQ_API_ORIGIN || "http://127.0.0.1:5000", changeOrigin: true }
    }
  }
});