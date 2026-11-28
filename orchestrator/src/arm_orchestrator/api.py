"""HTTP interface for the orchestrator: a chat endpoint plus a minimal page to try it from a browser."""

import threading
from typing import Annotated, Callable

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, StringConstraints

from .flow import Orchestrator

PAGE = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ARM</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 40rem; margin: 2rem auto; padding: 0 1rem; }
  #log { border: 1px solid #ccc; border-radius: 8px; padding: .75rem; min-height: 12rem; }
  .you { color: #045; margin: .5rem 0; }
  .arm { margin: .5rem 0 1rem; white-space: pre-wrap; }
  .meta { color: #666; font-size: .8rem; }
  form { display: flex; gap: .5rem; margin-top: 1rem; }
  input { flex: 1; padding: .5rem; }
</style>
</head>
<body>
<h1>ARM</h1>
<p>Pregunta qué hacer con un artículo del inventario.</p>
<div id="log" aria-live="polite"></div>
<form id="form">
  <input id="message" maxlength="1000" autocomplete="off" placeholder="¿Qué hago con el polietileno PE-200?" required>
  <button type="submit">Enviar</button>
</form>
<script>
const log = document.getElementById("log");
function add(cls, text, meta) {
  const row = document.createElement("div");
  row.className = cls;
  row.textContent = text;
  if (meta) { const m = document.createElement("div"); m.className = "meta"; m.textContent = meta; row.appendChild(m); }
  log.appendChild(row);
}
document.getElementById("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = document.getElementById("message");
  const message = input.value.trim();
  if (!message) return;
  add("you", message);
  input.value = "";
  try {
    const response = await fetch("/v1/chat", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({message}),
    });
    const body = await response.json();
    if (!response.ok) { add("arm", "No pude procesar el mensaje."); return; }
    const meta = [body.kind, body.used_fallback ? "respuesta de plantilla" : null].filter(Boolean).join(" · ");
    add("arm", body.text, meta);
  } catch (error) {
    add("arm", "No pude conectar con el servicio.");
  }
});
</script>
</body>
</html>
"""


class ChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


def create_app(get_orchestrator: Callable[[], Orchestrator]) -> FastAPI:
    """`get_orchestrator` is called on the first chat request, so importing or health-checking the
    service never needs the LLM or the engine to be reachable."""
    app = FastAPI(title="ARM Orchestrator")
    lock = threading.Lock()
    cache: dict[str, Orchestrator] = {}

    def orchestrator() -> Orchestrator:
        with lock:
            if "value" not in cache:
                cache["value"] = get_orchestrator()
            return cache["value"]

    @app.get("/v1/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/v1/chat")
    def chat(body: ChatRequest) -> dict:
        reply = orchestrator().handle(body.message)
        item = reply.detail.get("item") if reply.detail else None
        return {"kind": reply.kind, "text": reply.text, "used_fallback": reply.used_fallback, "item": item}

    @app.get("/", response_class=HTMLResponse)
    def page() -> str:
        return PAGE

    return app
