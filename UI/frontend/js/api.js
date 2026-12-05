// Talks to the Python backend (UI/backend/app.py).

// Same origin when the backend serves the page. Set to "http://127.0.0.1:8000"
// if the frontend is ever served from somewhere else.
export const API = "";

async function parse(res) {
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}

export async function getJSON(path) {
  return parse(await fetch(API + path));
}

export async function postJSON(path, body = {}) {
  return parse(await fetch(API + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }));
}
