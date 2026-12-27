FROM node:20-alpine AS build

WORKDIR /src

COPY package*.json ./
RUN npm ci

COPY . .

# Opcional. Vacío = el panel llama a la API en el mismo dominio (/api/...),
# que es como funciona detrás de Caddy. No hace falta cambiarlo.
ARG VITE_API_URL=
ENV VITE_API_URL=$VITE_API_URL

RUN npm run build

FROM nginx:alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/dist /usr/share/nginx/html

EXPOSE 80
