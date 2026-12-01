/** @type {import('next').NextConfig} */
const nextConfig = {
  // Standalone output copies only what the server needs into the Docker image.
  output: "standalone",
};

export default nextConfig;
