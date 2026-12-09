import type { NextConfig } from "next";

// Static export: the factory's Python app serves these files on 127.0.0.1 (see README).
const nextConfig: NextConfig = {
  output: "export",
  images: { unoptimized: true },
  poweredByHeader: false,
};

export default nextConfig;
