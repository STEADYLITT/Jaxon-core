# The cheap model lane (optional): Ollama / Hermes for bulk work

Claude stays Jackson's brain: CEO decisions, plans, and anything a customer will read. The cheap lane runs **low-stakes bulk work** on an open-source model through an OpenAI-compatible endpoint:
- sorting and tagging;
- routing your commands to the right agent;
- summaries;
- first drafts that a Claude step or a person checks.

If the endpoint isn't set, or can't be reached, **Jackson uses Claude automatically** and logs it as a fallback in Finance. Nothing breaks when your PC is off.

## Variables (Railway)
| Name | What |
|---|---|
| `LOCAL_MODEL_BASE_URL` | the endpoint's OpenAI-compatible base, ending in `/v1` (e.g. `https://ollama.yourdomain.com/v1`) |
| `LOCAL_MODEL_NAME` | the model as the endpoint lists it (e.g. `hermes3` or `llama3.1:8b`) |
| `LOCAL_MODEL_API_KEY` | optional: the key your proxy checks (secret, seal it) |

Use the **Test** button on Connections ("Cheap model lane"). It checks that the endpoint answers, that the model is listed, and that it gives one tiny reply, and shows the reply time. It never prints the key.

## Your Ollama runs on your PC, so expose it safely
Ollama listens on `http://localhost:11434` with **no password**. Never open that port to the internet directly. Put a key in front of it and reach it through a tunnel instead:

1. **Install Ollama and pull the model.** Run `ollama pull hermes3`. The OpenAI-compatible API is `http://localhost:11434/v1`.
2. **Put a key in front of it.** Run a tiny reverse proxy on the PC that rejects any request without your key. For example, Caddy with this `Caddyfile`:
   ```
   :8080 {
     @nokey not header Authorization "Bearer {env.LOCAL_MODEL_API_KEY}"
     respond @nokey 401
     reverse_proxy localhost:11434
   }
   ```
   Start it with `LOCAL_MODEL_API_KEY=<a long random string> caddy run`.
3. **Tunnel it.** Use a Cloudflare Tunnel (`cloudflared tunnel --url http://localhost:8080`, or a named tunnel on your domain), or ngrok, so Railway can reach `https://<your-tunnel-host>`.
4. **Set the variables in Railway.** `LOCAL_MODEL_BASE_URL=https://<your-tunnel-host>/v1`, `LOCAL_MODEL_NAME=hermes3`, and the same `LOCAL_MODEL_API_KEY`. Press **Test**.

While the PC is asleep or off, calls fall back to Claude. Finance shows each fallback.

## Later: a small GPU host
To make the lane always-on, run the same Ollama + proxy on a small GPU server (any provider with a single consumer GPU is enough for an 8B model). Then point `LOCAL_MODEL_BASE_URL` at it. Nothing else changes.

## What Finance shows
Under **Model lanes (this month)**:
- calls, tokens and cost per provider/model/profile;
- for each recent call, which model ran it;
- how many calls fell back to Claude;
- the **estimated** saving: the same tokens at Claude's list price. It is labelled as an estimate, because a different model may use a different number of tokens.
