"""Short-lived loopback viewer. A ticket cannot list runs, read the lead record or approve work."""

from __future__ import annotations

import json
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import cross
import vault
from rules import encode, need

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Countersign · Private assignment</title>
<style>body{margin:6vh auto;padding:0 6vw;max-width:56rem;font:16px/1.55 system-ui;
color:#122d33;background:#f6f6f0}h1{font:normal 2rem Georgia}pre,textarea{display:block;
box-sizing:border-box;width:100%;padding:1rem;background:white;border:1px solid #c7cccb;
white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.55 monospace;color:inherit}
button{background:#144d50;color:white;border:0;padding:.65rem 1.25rem;font:inherit}
label{display:block;margin-block:1.5rem .5rem}button:disabled{opacity:.5}</style>
<p>COUNTERSIGN &nbsp; / &nbsp; LOCAL</p><h1>Private assignment</h1><pre id="view">Loading…</pre>
<form hidden><label for="reply">One JSON reply</label><textarea id="reply" rows="8"
spellcheck="false" autocomplete="off" required></textarea><button>Return for review</button></form>
<p id="status" role="status"></p><script nonce="NONCE">
const headers={'Authorization':'Bearer '+location.hash.slice(1),'Content-Type':'application/json'};
history.replaceState(null,'','/');
const el=id=>document.getElementById(id),form=document.querySelector('form');
async function send(body) {
 const r=await fetch('/view',{method:body?'POST':'GET',headers,body,cache:'no-store',credentials:'omit'});
 if(!r.ok)throw Error('Invalid, expired or rejected. Check the ticket and reply format.');
 return await r.json();
}
const error=e=>el('status').textContent=e.message;
send().then(a=>{el('view').textContent=JSON.stringify(a.view,null,2);form.hidden=!a.writable}).catch(error);
form.onsubmit=async e=>{e.preventDefault();const btn=form.querySelector('button');btn.disabled=true;
try{await send(el('reply').value);form.reset();form.hidden=true;el('view').textContent='Returned. The lead will check the result.';el('status').textContent=''}
catch(e){error(e);btn.disabled=false}};
</script></html>"""


def scope(a):
    if a.supervise:
        with vault.transaction(a.run, False) as (_, s):
            need(
                2 <= len(set(a.supervise)) == len(a.supervise)
                and set(a.supervise) <= s["lanes"].keys(),
                "Supervise at least two distinct assigned writers",
            )
            return "status", {
                "writers": {
                    k: {"status": s["lanes"][k]["status"], "pending": len(s["lanes"][k]["todo"])}
                    for k in a.supervise
                }
            }
    if a.writer:
        with vault.transaction(a.run) as (_, s):
            return "writer", vault.issue(s, [a.writer], "window")[a.writer]
    from cs import load

    spec = load(a.reviewer)
    with vault.transaction(a.run) as (d, s):
        return "peer", cross.request(s, vault.current(d, s, a.at), spec)


def commit(a, mode, view, raw):
    with vault.transaction(a.run) as (d, s):
        from rules import decode

        reply = decode(raw)
        need(isinstance(reply, dict) and reply.get("ticket") == view["ticket"], "Wrong ticket")
        if mode == "writer":
            vault.receive(d, s, a.writer, raw)
        elif mode == "peer":
            vault.snapshot(d, s)
            cross.report(s, raw)
        else:
            raise ValueError("Read-only view")


def handler(a, key):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(3)

        def log_message(self, *args):
            pass

        def send_body(self, status, content=b"", media="application/json", nonce="none"):
            self.send_response(status)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; connect-src 'self'; "
                "base-uri 'none'; frame-ancestors 'none'; form-action 'none'; "
                "style-src 'unsafe-inline'; script-src 'nonce-" + nonce + "'",
            )
            self.send_header("Content-Type", media + "; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def allowed(self):
            target = "127.0.0.1:" + str(self.server.server_port)
            return (
                self.headers.get_all("Host") == [target]
                and self.headers.get_all("Origin", ["http://" + target]) == ["http://" + target]
                and not self.server.used
                and time.monotonic() < self.server.expiry
            )

        def authorized(self):
            return (
                self.allowed()
                and self.path == "/view"
                and secrets.compare_digest(
                    self.headers.get("Authorization", "").encode(), b"Bearer " + key.encode()
                )
            )

        def do_GET(self):
            if self.path == "/" and self.allowed():
                nonce = secrets.token_hex(18)
                return self.send_body(
                    200, PAGE.replace("NONCE", nonce).encode(), "text/html", nonce
                )
            if not self.authorized():
                return self.send_body(403)
            view = self.server.view
            try:
                with vault.transaction(a.run, False) as (_, s):
                    if self.server.mode == "writer":
                        need(
                            s["lanes"].get(a.writer, {}).get("ticket") == view["ticket"], "Expired"
                        )
                    elif self.server.mode == "peer":
                        need(
                            any(
                                v.get("ticket") == view["ticket"] and v["status"] == "out"
                                for v in s["reviews"].values()
                            ),
                            "Expired",
                        )
                    else:
                        need(set(a.supervise) <= s["lanes"].keys(), "Expired")
            except (ValueError, OSError):
                return self.send_body(403)
            self.send_body(200, encode({"view": view, "writable": self.server.mode != "status"}))

        def do_POST(self):
            if not self.authorized() or self.server.mode == "status":
                return self.send_body(403)
            try:
                lengths = self.headers.get_all("Content-Length", [])
                need(
                    len(lengths) == 1
                    and not self.headers.get_all("Transfer-Encoding")
                    and self.headers.get_content_type() == "application/json",
                    "Invalid envelope",
                )
                size = int(lengths[0])
                need(1 <= size <= 180000, "Invalid body length")
                raw = self.rfile.read(size)
                need(len(raw) == size and self.authorized(), "Expired or incomplete")
                commit(a, self.server.mode, self.server.view, raw.decode("utf8"))
            except (ValueError, OSError, KeyError, TypeError, RecursionError):
                return self.send_body(400)
            self.server.used = True
            self.send_body(200, b'{"received":true}')

    return Handler


def close_scope(a, server):
    if server.mode == "status" or server.used:
        return
    ticket = server.view["ticket"]
    with vault.transaction(a.run) as (_, s):
        if server.mode == "writer" and s["lanes"].get(a.writer, {}).get("ticket") == ticket:
            vault.expire(s, a.writer)
        if server.mode == "peer":
            for row in s["reviews"].values():
                if row.get("ticket") == ticket and row["status"] == "out":
                    row["status"] = "due"
                    s["metrics"][row["index"]]["status"] = "expired"


def serve(a):
    need(5 <= a.ttl <= 900, "Use a lifetime of 5–900 seconds")
    key = secrets.token_urlsafe(32)
    with HTTPServer(("127.0.0.1", 0), handler(a, key)) as server:
        server.mode, server.view = scope(a)
        if server.view.get("reused"):
            return server.view
        server.timeout = 0.25
        server.expiry = time.monotonic() + a.ttl
        server.used = False
        try:
            print(
                json.dumps(
                    {
                        "local": f"http://127.0.0.1:{server.server_port}/#{key}",
                        "seconds": a.ttl,
                        "role": server.mode,
                    }
                ),
                flush=True,
            )
            while not server.used and time.monotonic() < server.expiry:
                server.handle_request()
        finally:
            close_scope(a, server)
        return {"received": server.used, "role": server.mode}
