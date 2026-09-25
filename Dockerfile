FROM node:20-alpine

# Install git and gitleaks binary
RUN apk add --no-cache git gitleaks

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
