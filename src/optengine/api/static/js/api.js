// The only place that talks to the server.

export class ApiError extends Error {
  constructor(message, { code = "network", field = null } = {}) {
    super(message);
    this.code = code;
    this.field = field;
  }
}

async function call(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new ApiError("The calculation server is not reachable. Check that optengine serve is running.");
  }
  let body = null;
  try {
    body = await response.json();
  } catch {
    throw new ApiError(`The server sent an unreadable response (status ${response.status}).`);
  }
  if (!response.ok) throw new ApiError(body.error?.message ?? "The request failed.", body.error);
  return body;
}

export const get = (path) => call(path);
export const post = (path, data) =>
  call(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
