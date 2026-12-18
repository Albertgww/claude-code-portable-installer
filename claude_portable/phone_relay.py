"""Tiny Wi-Fi relay so the sign-in code can be pasted on the phone, not typed on the PC.

The QR code opens a page served by this app on the local network. That page
links to Anthropic's official sign-in. After signing in, the user copies the
code Anthropic shows, pastes it into the page and taps Send; the code goes to
this PC, which hands it to Claude Code's own login prompt.

Safety:
  * Listens only on this PC's LAN address, on a random port, while sign-in runs.
  * Every URL carries a random token; requests without it get 404.
  * The code alone is useless to anyone sniffing: Claude Code's login uses
    PKCE, so only the waiting `claude auth login` process can redeem it.
"""

from __future__ import annotations

import html
import json
import logging
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Optional
from urllib.parse import parse_qs

log = logging.getLogger(__name__)

PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sign in</title>
<style>
body{{margin:0;font-family:-apple-system,Segoe UI,Roboto,sans-serif;background:#16171d;color:#e8e8ee;
display:flex;min-height:100vh;align-items:center;justify-content:center}}
main{{width:88%;max-width:420px}}
a.btn,button{{display:block;width:100%;box-sizing:border-box;padding:16px;border:0;border-radius:12px;
font-size:18px;font-weight:600;text-align:center;text-decoration:none;margin:12px 0}}
a.btn{{background:#d97757;color:#fff}}
button{{background:#e8e8ee;color:#16171d}}
textarea{{width:100%;box-sizing:border-box;height:96px;padding:12px;border-radius:12px;border:1px solid #2c2f3a;
background:#101116;color:#e8e8ee;font:15px monospace}}
#s{{min-height:1.4em;text-align:center;color:#9a9caa}}
.ok{{color:#5fbf7f!important}}.err{{color:#e06c6c!important}}
ol{{color:#9a9caa;padding-left:20px;line-height:1.5}}
</style></head><body><main>
<ol><li>Tap <b>Sign in</b> and sign in with your Claude account.</li>
<li>Copy the code shown and come back here. Paste it: it is sent to the PC at once.</li></ol>
<a class="btn" id="a" href="{auth_url}" target="_blank" rel="noopener">Sign in</a>
<textarea id="c" placeholder="Paste code here" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false"></textarea>
<button id="b">Send to PC</button>
<div id="s"></div>
</main><script>
const b=document.getElementById('b'),c=document.getElementById('c'),s=document.getElementById('s');
let busy=false,last='';
// A full code is long and contains '#' (code#state); send as soon as one is pasted.
const looksComplete=v=>v.length>=20&&v.includes('#');
async function send(){{const v=c.value.trim();if(!v){{s.textContent='Paste the code first.';return}}
if(busy||v===last)return;busy=true;last=v;b.disabled=true;s.className='';s.textContent='Sending...';
try{{const r=await fetch('{token}/code',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{code:v}})}});
const j=await r.json();s.className=j.ok?'ok':'err';s.textContent=j.message;if(!j.ok){{last='';c.select();}}}}
catch(e){{s.className='err';s.textContent='Could not reach the PC.';last='';}}
busy=false;b.disabled=false;}}
b.onclick=send;
c.addEventListener('paste',()=>setTimeout(send,30));
c.addEventListener('input',()=>{{if(looksComplete(c.value.trim()))send();}});
// Coming back from the sign-in tab: put the cursor in the box, ready for a long-press Paste.
const ready=()=>{{if(!document.hidden&&!busy){{c.focus();s.className='';if(!s.textContent)s.textContent='Long-press the box and tap Paste.';}}}};
document.addEventListener('visibilitychange',ready);window.addEventListener('focus',ready);
document.getElementById('a').addEventListener('click',()=>{{s.textContent='';}});
</script></body></html>"""


def lan_ip() -> Optional[str]:
    """This PC's address on the local network (no packets are sent)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 9))  # TEST-NET address; connect() on UDP sends nothing.
        ip = sock.getsockname()[0]
    except OSError:
        return None
    finally:
        sock.close()
    return None if ip.startswith("127.") else ip


class PhoneRelay:
    """Serves the phone page and forwards a pasted code to `on_code`.

    `on_code(code)` must return (ok, message); it may block while the code is
    checked. It runs on a server thread.
    """

    def __init__(self, auth_url: str, on_code: Callable[[str], tuple[bool, str]], host: Optional[str] = None):
        self.auth_url = auth_url
        self.on_code = on_code
        self.token = secrets.token_urlsafe(12)
        self.host = host or lan_ip()
        self.server: Optional[ThreadingHTTPServer] = None

    @property
    def url(self) -> Optional[str]:
        if not self.server:
            return None
        return f"http://{self.host}:{self.server.server_address[1]}/{self.token}"

    def start(self) -> bool:
        if not self.host:
            return False
        relay = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args) -> None:  # keep tokens/codes out of logs
                log.debug("relay %s", self.command)

            def _send(self, status: int, body: bytes, ctype: str) -> None:
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                if self.path.rstrip("/") != f"/{relay.token}":
                    self._send(404, b"Not found", "text/plain")
                    return
                page = PAGE.format(auth_url=html.escape(relay.auth_url, quote=True),
                                   token=f"/{relay.token}")
                self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")

            def do_POST(self) -> None:
                if self.path != f"/{relay.token}/code":
                    self._send(404, b"Not found", "text/plain")
                    return
                length = min(int(self.headers.get("Content-Length") or 0), 4096)
                raw = self.rfile.read(length).decode("utf-8", errors="replace")
                try:
                    code = str(json.loads(raw).get("code", ""))
                except (ValueError, AttributeError):
                    code = (parse_qs(raw).get("code") or [""])[0]
                code = code.strip()
                if not code or len(code) > 1024:
                    ok, message = False, "Paste the code first."
                else:
                    ok, message = relay.on_code(code)
                body = json.dumps({"ok": ok, "message": message}).encode("utf-8")
                self._send(200, body, "application/json")

        try:
            self.server = ThreadingHTTPServer((self.host, 0), Handler)
        except OSError as exc:
            log.warning("Phone relay unavailable: %s", exc)
            return False
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, name="phone-relay", daemon=True).start()
        log.info("Phone relay listening on %s:%s", self.host, self.server.server_address[1])
        return True

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
