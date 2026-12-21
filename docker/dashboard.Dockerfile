FROM node:24-bookworm-slim AS build
WORKDIR /dashboard
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY dashboard/index.html dashboard/tsconfig.json dashboard/vite.config.ts dashboard/playwright.config.ts ./
COPY dashboard/src ./src
COPY dashboard/tests ./tests
RUN npm run build

# This distribution is configured to run as a non-root nginx user on port 8080.
FROM nginxinc/nginx-unprivileged:stable-alpine
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /dashboard/dist /usr/share/nginx/html
EXPOSE 8080
