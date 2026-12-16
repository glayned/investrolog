/**
 * Cloudflare Worker on mcp.investrolog.pro: a second address of the MCP server
 * (`mcp_function.py`). Some networks of data centres cannot connect to
 * functions.yandexcloud.net; they reach Cloudflare, and the worker repeats a
 * request that did not get through.
 *
 * The agent's program is given https://mcp.investrolog.pro/?key=<key>, or the
 * address without the key and the key as `Authorization: Bearer`: the cloud
 * refuses that header on the function's own address, so it is passed as `key`.
 * Nothing but the MCP action of the function is reachable through here.
 *
 * It lives in the account that owns the investrolog.pro zone, as a custom
 * domain of the worker `mcp-relay`. No secrets.
 */
const FUNCTION = "https://functions.yandexcloud.net/d4e10a35209hoff21u3p";
const PASSED = ["content-type", "accept", "mcp-protocol-version"];
// Answers of Cloudflare itself when the function was not reached.
const NOT_REACHED = [521, 522, 523];

// A JSON-RPC message of an agent is far below this; the body is kept whole for the repeat.
const BODY_LIMIT = 256 * 1024;

/** The body of the request, or null when it is over BODY_LIMIT: read no further than that. */
async function read(request) {
  if (Number(request.headers.get("content-length")) > BODY_LIMIT) return null;
  if (!request.body) return new Uint8Array(0);
  const reader = request.body.getReader();
  const parts = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > BODY_LIMIT) {
      await reader.cancel();
      return null;
    }
    parts.push(value);
  }
  const whole = new Uint8Array(size);
  let at = 0;
  for (const part of parts) {
    whole.set(part, at);
    at += part.byteLength;
  }
  return whole;
}

export default {
  async fetch(request) {
    const url = new URL(request.url);
    if (url.pathname !== "/" && url.pathname !== "/mcp") {
      return new Response("not found", { status: 404 });
    }
    const held = request.headers.get("authorization") || "";
    const key = /^bearer /i.test(held) ? held.slice(7).trim() : url.searchParams.get("key") || "";
    const target = FUNCTION + "?action=mcp&key=" + encodeURIComponent(key);
    const headers = new Headers();
    for (const name of PASSED) {
      const value = request.headers.get(name);
      if (value) headers.set(name, value);
    }
    const body = request.method === "GET" || request.method === "HEAD"
      ? undefined
      : await read(request);
    if (body === null) {
      return new Response("too large", { status: 413 });
    }
    const send = (timeoutMs) => fetch(target, {
      method: request.method,
      headers,
      body,
      signal: AbortSignal.timeout(timeoutMs),
    });
    let response;
    try {
      response = await send(10000);
    } catch {
      return send(15000);
    }
    return NOT_REACHED.includes(response.status) ? send(15000) : response;
  },
};
