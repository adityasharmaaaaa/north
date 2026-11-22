import type { NextConfig } from "next";

// The browser talks only to Next.js; /api/* is proxied to FastAPI so the session cookie
// is first-party and no CORS is needed. API_INTERNAL_URL is server-side only.
const api = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
  poweredByHeader: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
  },
};

export default config;
