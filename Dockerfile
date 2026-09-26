FROM node:20-alpine

# Install git
RUN apk add --no-cache git

# Copy official static Gitleaks binary from official image
COPY --from=zricethezav/gitleaks:latest /usr/bin/gitleaks /usr/local/bin/gitleaks

WORKDIR /app

# Copy dependency manifests
COPY package*.json tsconfig.json ./

# Install dependencies
RUN npm ci

# Copy application source
COPY src ./src

EXPOSE 3000

ENV PORT=3000
ENV NODE_ENV=production

CMD ["npx", "tsx", "src/server/index.ts"]
