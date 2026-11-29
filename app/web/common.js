// What every page of the app shares: finding an element, building one, calling the API and saying how it went.
// Every text from a run or a request is inserted as text, never as HTML, because the week's files are untrusted data.
"use strict";

const $ = (id) => document.getElementById(id);

// Build an element; strings become text nodes, so nothing from the data is ever read as HTML. Children may be nested
// lists (for example a list of [label, text] pairs), so they are flattened to any depth.
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value === true) node.setAttribute(key, "");
    else if (value !== false && value !== null && value !== undefined) node.setAttribute(key, value);
  }
  for (const child of children.flat(Infinity)) {
    if (child !== null && child !== undefined && child !== false) node.append(child);
  }
  return node;
}

// Call the API. An answer that is not OK throws an error whose message is the server's plain words.
async function api(method, url, body) {
  const options = { method };
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) { options.body = JSON.stringify(body); options.headers = { "Content-Type": "application/json" }; }
  const response = await fetch(url, options);
  let data = {};
  try { data = await response.json(); } catch { data = {}; }
  if (!response.ok) {
    const message = data.message || (typeof data.detail === "string" ? data.detail : "The server could not do this. Try again.");
    throw Object.assign(new Error(message), { status: response.status, data });
  }
  return data;
}

function setStatus(id, text, isError = false) {
  $(id).textContent = text;
  $(id).classList.toggle("error", isError);
}
