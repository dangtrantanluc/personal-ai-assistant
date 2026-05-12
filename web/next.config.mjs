/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
  // FastAPI backend chỉ accessible qua docker network, không expose vào browser
  // → Next.js proxy bằng API routes (xem src/app/api/chat/route.ts)
};

export default nextConfig;
