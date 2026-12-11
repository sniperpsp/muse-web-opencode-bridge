FROM node:20-alpine
WORKDIR /app
COPY package.json ./
COPY src ./src
COPY public ./public
ENV HOST=0.0.0.0 PORT=4380 POOL_DATA=/data
USER node
EXPOSE 4380
CMD ["node", "src/server.js"]
