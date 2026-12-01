import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  experimental: {
    // Keep a visited page in the browser's in-memory router cache for 30 seconds, so going back
    // and forth between menu items is instant. The cache lives in the user's own tab only; it is
    // never shared between users. Server actions that change data call revalidatePath(), which
    // clears it.
    staleTimes: { dynamic: 30 },
  },
};

export default nextConfig;
