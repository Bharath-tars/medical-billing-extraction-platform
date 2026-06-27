# syntax=docker/dockerfile:1

# --- Base image with pnpm enabled -------------------------------------------
FROM node:22-alpine AS base
ENV PNPM_HOME="/pnpm" \
    PATH="/pnpm:$PATH"
RUN corepack enable
WORKDIR /app

# --- Install dependencies (cached on lockfile) ------------------------------
FROM base AS deps
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

# --- Build the Next.js app --------------------------------------------------
FROM base AS build
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN pnpm build

# --- Runtime ----------------------------------------------------------------
# Full node_modules are kept so the Better Auth CLI can run the auth-table
# migration at container start, before Next boots.
FROM base AS runner
ENV NODE_ENV=production
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/.next ./.next
COPY --from=build /app/package.json ./package.json
COPY --from=build /app/next.config.mjs ./next.config.mjs
COPY --from=build /app/lib ./lib
COPY --from=build /app/tsconfig.json ./tsconfig.json

EXPOSE 3000

# Apply Better Auth schema (user/session/account/verification), then serve.
CMD ["sh", "-c", "pnpm exec @better-auth/cli migrate -y --config lib/auth.ts && pnpm start"]
