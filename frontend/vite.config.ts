import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// O front fala com a API sempre por /api/*. Em dev o Vite repassa para o FastAPI
// (removendo o prefixo); no Docker quem faz isso é o nginx (ver nginx.conf).
const API_URL = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      "/api": {
        target: API_URL,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
