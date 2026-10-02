/** @type {import('next').NextConfig} */
const localExport = process.env.STATIC_EXPORT === '1'
const nextConfig = {
  output: localExport ? 'export' : 'standalone',
  ...(localExport ? { trailingSlash: true } : {
    async rewrites() {
      return [{ source: '/api/:path*', destination: `${process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'}/api/:path*` }]
    },
  }),
}
module.exports = nextConfig
