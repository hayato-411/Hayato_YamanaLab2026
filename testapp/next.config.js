/** Keep browser requests on the same origin; the Python server stays local. */
module.exports = {
  // Avoid buffering the live eye-tracker event stream in gzip compression.
  compress: false,
  async rewrites() {
    return [{ source: '/backend/:path*', destination: 'http://127.0.0.1:8000/:path*' }]
  },
}
