/** @type {import('next').NextConfig} */
const nextConfig = {
  // The API base URL differs between server (compose service name) and browser (localhost).
  // Server code reads API_BASE_URL; the browser never calls the backend directly.
  eslint: { ignoreDuringBuilds: true },
  typescript: { ignoreBuildErrors: false },
  serverExternalPackages: ["pg"],
};

export default nextConfig;
