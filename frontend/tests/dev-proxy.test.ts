// @vitest-environment node
import { type Server, createServer, request } from "node:http";
import type { AddressInfo } from "node:net";
import { type ViteDevServer, createServer as createVite } from "vite";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { backendProxy, ownOrigin } from "../dev-proxy.ts";

const FOREIGN = "http://evil.example";

describe("proxy de desarrollo", () => {
  let backend: Server;
  let vite: ViteDevServer;
  let target = "";
  let dev = "";
  const seen: { origin: string | undefined; host: string | undefined }[] = [];

  beforeAll(async () => {
    backend = createServer((incoming, response) => {
      seen.push({ origin: incoming.headers.origin, host: incoming.headers.host });
      response.end("{}");
    });
    backend.on("upgrade", (incoming, socket) => {
      seen.push({ origin: incoming.headers.origin, host: incoming.headers.host });
      socket.end("HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n");
    });
    target = await listen(backend);
    const free = createServer();
    dev = await listen(free);
    await new Promise((done) => free.close(done));
    vite = await createVite({
      configFile: false,
      logLevel: "silent",
      server: { host: "127.0.0.1", port: Number(new URL(dev).port), strictPort: true, proxy: backendProxy(target, dev) },
    });
    await vite.listen();
  });
  afterAll(async () => {
    await vite.close();
    backend.close();
  });

  it.each([
    ["GET", {}],
    ["POST", {}],
    ["GET", { Connection: "Upgrade", Upgrade: "websocket", "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "eA==" }],
  ])("%s %j: cambia el origen propio y deja pasar tal cual el ajeno", async (method, headers) => {
    const path = "Upgrade" in headers ? "/ws" : "/api/lot";
    await send(dev + path, method, { ...headers, Origin: dev });
    await send(dev + path, method, { ...headers, Origin: FOREIGN });
    expect(seen.splice(0)).toEqual([
      { origin: target, host: new URL(target).host },
      { origin: FOREIGN, host: new URL(target).host },
    ]);
  });

  it("no da por propio nada que se le parezca", () => {
    const own = "http://127.0.0.1:5173";
    for (const origin of ["http://localhost:5173", "http://127.0.0.1:51730", "https://127.0.0.1:5173", "null", undefined]) {
      expect(ownOrigin(origin, own, target)).toBe(origin);
    }
  });
});

const listen = (server: Server) =>
  new Promise<string>((done) => {
    server.listen(0, "127.0.0.1", () => done(`http://127.0.0.1:${(server.address() as AddressInfo).port}`));
  });

const send = (url: string, method: string, headers: Record<string, string>) =>
  new Promise<void>((done, fail) => {
    const outgoing = request(url, { method, headers }, (response) => {
      response.resume();
      response.on("end", done);
    });
    outgoing.on("error", fail);
    outgoing.end();
  });
