# Stage 1: Build React SPA
FROM node:18-alpine AS builder

WORKDIR /app

# Copy package configurations and install
COPY package*.json ./
RUN npm install

# Copy source and build assets
COPY . .
ENV VITE_API_URL=/api
RUN npm run build

# Stage 2: Serve using Nginx
FROM nginx:alpine

# Copy built HTML/JS assets
COPY --from=builder /app/dist /usr/share/nginx/html

# Copy custom Nginx proxy configuration
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
