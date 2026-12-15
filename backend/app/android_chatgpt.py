"""Short-lived loopback callback for experimental Android ChatGPT linking."""
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import secrets
import select
import threading
import time
from urllib.parse import parse_qs, urlsplit

from app.ai_connections import AIConnectionError


class AndroidChatGPTLogin:
    """Keep OAuth state and the browser callback out of the WebView and logs."""

    def __init__(self, service, *, lifetime=600):
        self.service = service
        self.lifetime = lifetime
        self.lock = threading.RLock()
        self.stop_event = None
        self.thread = None

    def close(self):
        with self.lock:
            event, thread = self.stop_event, self.thread
            self.stop_event = self.thread = None
        if event:
            event.set()
        if thread and thread is not threading.current_thread():
            thread.join(timeout=3)

    def start(self, account):
        self.close()
        binding = secrets.token_urlsafe(32)
        owner = 'android-workspace'
        stopped = threading.Event()
        login = self

        class Callback(BaseHTTPRequestHandler):
            def setup(self):
                super().setup()
                self.connection.settimeout(2)

            def log_message(self, *_args):
                pass  # The request URL contains an authorization code.

            def do_GET(self):
                url = urlsplit(self.path)
                try:
                    values = parse_qs(url.query, keep_blank_values=True, max_num_fields=16)
                except ValueError:
                    self.respond(400, 'This sign-in response could not be verified. Return to the app and try again.')
                    return
                valid = (len(self.path) <= 8192 and url.path == '/api/connections/ai/chatgpt/callback'
                         and self.headers.get('Host') == f'127.0.0.1:{server.server_port}'
                         and all(len(values.get(key, [])) <= 1 for key in ('state', 'code', 'client_id', 'error'))
                         and hmac.compare_digest(values.get('state', [''])[0].encode(), expected_state.encode()))
                if not valid:
                    self.respond(400, 'This sign-in response could not be verified. Return to the app and try again.')
                    return
                try:
                    login.service.finish(expected_state, values.get('code', [''])[0], values.get('client_id', [''])[0],
                                         binding, owner, denied=bool(values.get('error', [''])[0]))
                    message = 'ChatGPT connected. Return to Application Tracker.'
                except AIConnectionError:
                    message = 'ChatGPT sign-in did not complete. Return to Application Tracker and try again.'
                stopped.set()
                self.respond(200, message)

            def respond(self, status, message):
                data = ('<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">'
                        '<title>Application Tracker</title><p>' + message + '</p>').encode()
                self.send_response(status)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Referrer-Policy', 'no-referrer')
                self.send_header('Content-Security-Policy', "default-src 'none'; base-uri 'none'")
                self.end_headers()
                self.wfile.write(data)

        server = HTTPServer(('127.0.0.1', 0), Callback)
        callback = f'http://127.0.0.1:{server.server_port}/api/connections/ai/chatgpt/callback'
        try:
            url = self.service.start(account, binding, owner, redirect_uri=callback)
            expected_state = parse_qs(urlsplit(url).query)['state'][0]
        except Exception:
            server.server_close()
            raise

        def listen():
            deadline = time.monotonic() + self.lifetime
            try:
                while not stopped.is_set() and time.monotonic() < deadline:
                    if select.select([server], [], [], 0.25)[0]:
                        server.handle_request()
            finally:
                server.server_close()

        thread = threading.Thread(target=listen, name='android-chatgpt-callback', daemon=True)
        with self.lock:
            self.stop_event, self.thread = stopped, thread
            thread.start()
        return {'authorization_url': url}
