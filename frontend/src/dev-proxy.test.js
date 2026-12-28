// @vitest-environment node
// FR-19, NFR-02: signing in through the development server. The API refuses a request whose Origin
// differs from its Host, so the proxy must pass on the Host that the browser sent.
import { createServer as createHttpServer, request } from "node:http";
import { afterEach, expect, it } from "vitest";
import { createServer as createViteServer } from "vite";
import config from "../vite.config";

const closing = [];
afterEach(async () => {
  for (const close of closing.splice(0).reverse()) await close();
});

async function developmentServer(proxyChanges = {}) {
  const seen = [];
  const api = createHttpServer((message, response) => {
    seen.push(message.headers);
    response.end("{}");
  });
  await new Promise((ready) => api.listen(0, "127.0.0.1", ready));
  closing.push(() => new Promise((done) => api.close(done)));

  const target = `http://127.0.0.1:${api.address().port}`;
  const proxy = { "/api": { ...config.server.proxy["/api"], target, ...proxyChanges } };
  const vite = await createViteServer({
    configFile: false,
    logLevel: "silent",
    optimizeDeps: { noDiscovery: true },
    server: { ...config.server, proxy, host: "127.0.0.1", port: 0, hmr: false, watch: null },
  });
  await vite.listen();
  closing.push(() => vite.close());
  return { port: vite.httpServer.address().port, seen };
}

function signIn(port, host) {
  return new Promise((resolve, reject) => {
    const headers = { Host: host, Origin: `http://${host}`, Connection: "close" };
    const options = { host: "127.0.0.1", port, method: "POST", path: "/api/session", headers };
    request(options, (response) => response.resume().on("end", () => resolve(response.statusCode)))
      .on("error", reject)
      .end("{}");
  });
}

it("passes on the host and origin that the browser sent", async () => {
  const { port, seen } = await developmentServer();
  expect(await signIn(port, "localhost:5173")).toBe(200);
  expect(seen).toHaveLength(1);
  expect(seen[0].host).toBe("localhost:5173");
  expect(seen[0].origin).toBe("http://localhost:5173");
});

it("would notice if the proxy replaced the host again", async () => {
  const { port, seen } = await developmentServer({ changeOrigin: true });
  await signIn(port, "localhost:5173");
  expect(seen[0].host).not.toBe("localhost:5173");
});
