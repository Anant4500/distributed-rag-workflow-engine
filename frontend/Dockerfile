# syntax=docker/dockerfile:1
# The website for docker-compose.production.yml: the finished pages, and Caddy, which shows them and gets the
# HTTPS certificate. For development, docker-compose.yml uses Vite instead.

# The result is the same for every processor, so it is built with the one of this computer.
FROM --platform=$BUILDPLATFORM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM caddy:2.11.9-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
