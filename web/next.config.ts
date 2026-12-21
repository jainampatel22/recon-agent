import type { NextConfig } from "next";

// The browser always calls /api/* on this origin. Next forwards it to the FastAPI service,
// so there is no CORS and the API URL is never baked into client code.
// RECON_API_URL wins; on Vercel the default is the recon-agent-api project.
const API_URL = (
  process.env.RECON_API_URL ||
  (process.env.VERCEL ? "https://recon-agent-api.vercel.app" : `http://127.0.0.1:${process.env.API_PORT || "8201"}`)
).replace(/\/$/, "");

const config: NextConfig = {
  // The Docker image uses the standalone server; local `next start` and Vercel do not.
  ...(process.env.NEXT_STANDALONE === "1" ? { output: "standalone" as const } : {}),
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
};

export default config;
