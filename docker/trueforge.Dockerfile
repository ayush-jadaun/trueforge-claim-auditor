FROM node:24-bookworm
WORKDIR /opt/runtime
RUN npm install --no-audit --no-fund --omit=dev @truefoundry/trueforge@0.188.0 && npm cache clean --force
COPY docker/trueforge.js ./start.cjs
ENV HOST=0.0.0.0 PORT=8790 XDG_DATA_HOME=/home/node/data
RUN mkdir -p /home/node/data && chown node:node /home/node/data
USER node
CMD ["node", "start.cjs"]
