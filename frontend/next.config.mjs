const dev = process.env.NODE_ENV === 'development';
export default {
  ...(dev
    ? {
        async rewrites() {
          return [{ source: '/api/:path*', destination: 'http://127.0.0.1:9000/api/:path*' }];
        },
      }
    : { output: 'export' }),
  devIndicators: false,
  images: { unoptimized: true },
  poweredByHeader: false,
};
