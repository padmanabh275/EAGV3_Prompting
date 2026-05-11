import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const askPort = process.env.ASK_API_PORT || "8765";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: `http://127.0.0.1:${askPort}`,
        changeOrigin: true,
      },
    },
  },
});
