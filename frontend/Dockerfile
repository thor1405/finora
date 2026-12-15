# FINORA web — multi-arch Next.js standalone build
FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:22-alpine AS build
WORKDIR /app
# The API origin is baked into rewrites at build time.
ARG FINORA_API_URL=http://api:8000
ENV FINORA_API_URL=$FINORA_API_URL NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:22-alpine AS runtime
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=5087 HOSTNAME=0.0.0.0
RUN addgroup -S finora && adduser -S finora -G finora
COPY --from=build --chown=finora:finora /app/.next/standalone ./
COPY --from=build --chown=finora:finora /app/.next/static ./.next/static
COPY --from=build --chown=finora:finora /app/public ./public
USER finora
EXPOSE 5087
CMD ["node", "server.js"]
