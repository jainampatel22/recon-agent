import type { NextConfig } from "next";

// The Docker image uses the standalone server; local `next start` does not.
const config: NextConfig = process.env.NEXT_STANDALONE === "1" ? { output: "standalone" } : {};

export default config;
