FROM node:22-slim

WORKDIR /app
COPY apps/tma/package*.json /app/apps/tma/
WORKDIR /app/apps/tma
RUN npm ci
COPY apps/tma /app/apps/tma
COPY packages/shared/typescript /app/packages/shared/typescript
CMD ["npm", "run", "dev"]

