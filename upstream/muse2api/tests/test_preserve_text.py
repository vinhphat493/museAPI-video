"""Run: python tests/test_preserve_text.py; uses no live account."""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile

APP_PATH = Path(__file__).resolve().parent.parent / "app.py"
ROOT = APP_PATH.parent
SAMPLE_IMG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="


class Response:
    def __init__(self, status, body):
        self.status_code, self.body = status, body

    def json(self):
        return json.loads(self.body)


class Client:
    def __init__(self, app, headers):
        self.app, self.headers = app, headers

    async def request(self, method, path, json_data=None, data=None, files=None):
        hdr = dict(self.headers)
        body = b""
        if files or data:
            boundary = "muse-preserve-test"
            chunks = []
            for key, value in (data or {}).items():
                chunks.append(
                    f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
                )
            for key, (filename, payload, mime) in (files or {}).items():
                chunks.append(
                    f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"; filename="{filename}"\r\nContent-Type: {mime}\r\n\r\n'.encode()
                    + payload
                    + b"\r\n"
                )
            body = b"".join(chunks) + f"--{boundary}--\r\n".encode()
            hdr["content-type"] = "multipart/form-data; boundary=" + boundary
        elif json_data is not None:
            body = json.dumps(json_data).encode()
            hdr["content-type"] = "application/json"
        hdr["content-length"] = str(len(body))
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [(k.lower().encode(), v.encode()) for k, v in hdr.items()],
            "server": ("test", 80),
            "client": ("test", 1),
        }
        messages = []
        sent = False

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            await asyncio.Event().wait()

        async def send(message):
            messages.append(message)

        await self.app(scope, receive, send)
        status = next(m["status"] for m in messages if m["type"] == "http.response.start")
        return Response(status, b"".join(m.get("body", b"") for m in messages))


def load_module(home):
    os.environ.update(
        MUSE2API_HOME=home,
        MUSE2API_PROFILE_ROOT=home,
        MUSE2API_KEY="test-key",
    )
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    spec = importlib.util.spec_from_file_location("muse2api_preserve_test", APP_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


async def main():
    with tempfile.TemporaryDirectory() as home:
        mod = load_module(home)

        # 1. Default preserve_text=False keeps original cleanup instruction
        req_default = mod.ImageRequest(prompt="coffee box", image=SAMPLE_IMG)
        assert req_default.preserve_text is False
        p_default = mod.build_image_prompt(req_default, ["image"])
        assert "纯净画面要求" in p_default
        assert "保留产品包装与文字要求" not in p_default

        # 2. preserve_text=True switches to packaging/logo preservation instruction
        req_keep = mod.ImageRequest(prompt="coffee box", image=SAMPLE_IMG, preserve_text=True)
        assert req_keep.preserve_text is True
        p_keep = mod.build_image_prompt(req_keep, ["image"])
        assert "保留产品包装与文字要求" in p_keep
        assert "纯净画面要求" not in p_keep
        assert "without any watermark, text, or logo" not in p_keep

        # 3. Verify /v1/images/tasks and /v1/images/edits (JSON + multipart) forward preserve_text
        captured = []

        def fake_queue(req, prompt, refs, idempotency_key=None):
            captured.append((req.preserve_text, prompt))
            return {"task_id": "fake", "status": "queued"}

        mod._queue_image = fake_queue
        mod._prepare_reference_images = lambda refs: refs
        client = Client(mod.app, {"Authorization": "Bearer test-key"})

        r1 = await client.request(
            "POST", "/v1/images/tasks",
            json_data={"prompt": "coffee box", "image": SAMPLE_IMG, "preserve_text": True},
        )
        assert r1.status_code == 200, r1.body
        r2 = await client.request(
            "POST", "/v1/images/edits",
            json_data={"prompt": "coffee box", "image": SAMPLE_IMG, "preserve_text": True, "async": True},
        )
        assert r2.status_code == 200, r2.body
        r3 = await client.request(
            "POST", "/v1/images/edits",
            data={"prompt": "coffee box", "preserve_text": "true", "async": "true"},
            files={"image": ("a.png", b"\x89PNG\r\n\x1a\n" + b"0" * 16, "image/png")},
        )
        assert r3.status_code == 200, r3.body
        r4 = await client.request(
            "POST", "/v1/images/edits",
            json_data={"prompt": "coffee box", "image": SAMPLE_IMG, "async": True},
        )
        assert r4.status_code == 200, r4.body

        assert len(captured) == 4
        for idx in (0, 1, 2):
            assert captured[idx][0] is True, f"case {idx} preserve_text expected True"
            assert "保留产品包装与文字要求" in captured[idx][1]
            assert "纯净画面要求" not in captured[idx][1]
        assert captured[3][0] is False
        assert "纯净画面要求" in captured[3][1]

    print("OK: test_preserve_text passed all assertions")


if __name__ == "__main__":
    asyncio.run(main())
