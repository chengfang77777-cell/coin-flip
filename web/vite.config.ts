import { defineConfig } from "vite";

export default defineConfig({
  base: "./",
  worker: { format: "es" },
  build: {
    target: "chrome100",
    assetsInlineLimit: 0,
    chunkSizeWarningLimit: 4000,
  },
});
