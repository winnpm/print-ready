import type { NextConfig } from "next";

// The browser calls /api on the same address as the page; Next forwards it to the backend. One origin means
// no CORS set-up and one public URL when hosted.
const backend = (process.env.BACKEND_INTERNAL_URL ?? "http://localhost:8000").replace(/\/$/, "");

const config: NextConfig = {
  reactStrictMode: true,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
};

export default config;
