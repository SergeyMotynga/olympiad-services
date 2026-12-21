FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY index.html vite.config.js ./
COPY src/ ./src/
RUN npm run build

FROM node:24-alpine AS materials
WORKDIR /app
COPY tasks-print/package*.json ./
RUN npm ci --no-audit --no-fund
COPY tasks-print/index.html tasks-print/vite.config.js ./
COPY tasks-print/src/ ./src/
RUN npm run build

FROM nginx:stable-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY cabinet-routes.conf /etc/nginx/cabinet-routes.conf
COPY material-page.conf /etc/nginx/material-page.conf
COPY login-limit.conf /etc/nginx/login-limit.conf
COPY --from=build /app/dist/ /usr/share/nginx/html/
COPY --from=materials /app/dist/ /usr/share/nginx/html/tasks-print/
COPY 404.html /usr/share/nginx/html/404.html
