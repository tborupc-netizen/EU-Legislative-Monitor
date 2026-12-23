import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Inlined at build time: separates the shared cache of collected data per build (lib/corpus.ts).
  env: { CORPUS_BUILD: process.env.VERCEL_DEPLOYMENT_ID || String(Date.now()) },
  experimental: {
    // Keep a visited page in the browser's in-memory router cache for five minutes, so going back
    // and forth between menu items is instant. New data is collected a few times a day. The cache
    // lives in the user's own tab only; it is never shared between users. Server actions that change
    // data call revalidatePath(), which clears it.
    staleTimes: { dynamic: 300 },
  },
};

export default nextConfig;
