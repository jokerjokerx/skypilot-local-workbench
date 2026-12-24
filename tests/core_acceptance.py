#!/usr/bin/env python3
"""Linux multimodal consent-boundary API acceptance, against a built executable only.

All media are generated synthetic fixtures; no remote request with a configured model
is made. The disabled-audio case deliberately uses an unroutable named provider and
no audio configuration. This suite tests validation and mock transport, not recognition.
"""
import argparse
import base64
import binascii
from collections import Counter
import io
from http.client import HTTPConnection
import json
import struct
import wave
import zlib
from ai_acceptance import KEY, running

VISION = "/api/ai/vision"
VOICE = "/api/ai/transcribe"
STATUS = "/api/ai/status"
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAsICAoIBwsKCQoNDAsNERwSEQ8PESIZGhQcKSQrKigkJyctMkA3LTA9MCcnOEw5"
    "PUNFSElIKzZPVU5GVEBHSEX/2wBDAQwNDREPESESEiFFLicuRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVFRUVF"
    "RUVFRUVFRUVFRUVFRUX/wAARCAADAAIDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAb/xAAUEAEAAAAAAAAAAAAAAAAAAAAA"
    "/8QAFQEBAQAAAAAAAAAAAAAAAAAABQb/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIRAxEAPwCdAUYF/9k=")
COUNT = Counter()


def check(group, label, condition):
    if not condition:
        raise AssertionError(f"{group}: {label}")
    COUNT[group] += 1


def b64(data):
    return base64.b64encode(data).decode("ascii")


def png(w=7, h=5, rgb=(37, 91, 153)):
    """Small RGB checker fixture without metadata, using standard library only."""
    def chunk(key, data):
        return struct.pack(">I", len(data)) + key + data + struct.pack(">I", binascii.crc32(key + data) & 0xffffffff)
    zero = b"\x00"
    scanline = zero + bytes(rgb) * w
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(scanline * h)) + chunk(b"IEND", b""))


def wav(rate=16000, frames=2000, channels=1, sample_width=2):
    dest = io.BytesIO()
    with wave.open(dest, "wb") as audio:
        audio.setnchannels(channels)
        audio.setsampwidth(sample_width)
        audio.setframerate(rate)
        # Quiet repeating alternating signal; never uses any microphone.
        audio.writeframes((b"\x08" * sample_width + b"\x00" * sample_width) *
                          ((frames * channels + 1) // 2))
    return dest.getvalue()


def img(data=None, mime="image/png", task="列出合成图片里的文字"):
    return {"task": task, "mime": mime, "base64": b64(png() if data is None else data)}


def clip(data=None, mime="audio/wav"):
    return {"mime": mime, "base64": b64(wav() if data is None else data)}


def expect_status(s, provider, vision, audio, model):
    obj = s.api(STATUS, {})
    check("status", "provider identity", obj["provider"] == provider)
    check("status", "vision readiness", obj.get("visionSupported") is vision)
    check("status", "audio readiness (not inherited from chat model)", obj.get("audioSupported") is audio)
    check("status", "audio model label", obj.get("audioModel") == model)
    check("status", "no key/URL path in destination", isinstance(obj.get("destination"), str) and "/" not in obj["destination"])
    return obj


def reject(s, route, payload, statuses, **kwargs):
    obj = s.api(route, payload, expected=statuses, **kwargs)
    check("rejections", "no draft/transcript present on rejection", not {"text", "suggestion", "base64"}.intersection(obj))


def run(cmd):
    COUNT.clear()
    with running(cmd, {}) as s:
        for route in ("/","/guide"):
            conn=HTTPConnection("127.0.0.1",s.port,timeout=3)
            try:
                conn.request("GET",route);res=conn.getresponse();res.read()
                check("policy", "checked existing document", res.status == 200)
                policy=res.getheader("Permissions-Policy","")
                for cap in ("microphone","display-capture"):
                    check("policy", cap+" scoped to the main workbench only",cap+("=(self)" if route=="/" else "=()") in policy)
                check("policy", "camera always disabled", "camera=()" in policy)
                rules={p.split()[0]:p.split()[1:] for p in res.getheader("Content-Security-Policy","").split(";") if p.strip()}
                for k in ("script-src","connect-src","worker-src"):
                    check("policy", k+" has only same-origin sources", rules.get(k)==["'self'"])
                for k in ("frame-ancestors","object-src","form-action"):
                    check("policy", k+" denied",rules.get(k)==["'none'"])
                check("policy", "session not cached", "no-store" in res.getheader("Cache-Control",""))
            finally: conn.close()
        expect_status(s, "none", False, False, "")
        reject(s, VISION, img(), 503)
        reject(s, VOICE, clip(), 503)

    with running(cmd, {"SKYPILOT_AI_MODE": "mock"}) as s:
        expect_status(s, "mock", True, True, "local-mock-audio")
        for path, good in [(VISION, img()), (VOICE, clip())]:
            for key in ("Origin", "X-SkyPilot-Session"):
                reject(s, path, good, 403, omit=(key,))
            for h in ({"Origin": "https://example.invalid"}, {"X-SkyPilot-Session": "synthetic-other"},
                      {"Sec-Fetch-Site": "cross-site"}, {"Host": "example.invalid"}):
                reject(s, path, good, 403, headers=h)
            reject(s, path + "?unused=1", good, 403)
            reject(s, path, None, 403, method="GET")
            reject(s, path, b'{}', 400, headers={"Content-Type": "text/plain"})
            for p in ({}, {**good, "unselected": "DO-NOT-FORWARD"}, {**good, "mime": 42},
                      {**good, "base64": None}, {**good, "base64": "not base64!"},
                      {**good, "base64": ""}, {**good, "base64": [good["base64"]]},
                      b"null", b'{"mime":"audio/wav","mime":"second","base64":"QQ=="}'):
                reject(s, path, p, 400)
            reject(s, path, {**good, "base64": b64(b"\0" * (1024 * 1024 + 1))}, (400, 413))
            reject(s, path, {**good, "base64": "A" * (2 * 1024 * 1024)}, (400, 413))
        # Non-image data, mismatched MIME and unsupported local preview image formats.
        for trial in (img(b"only-text"), img(JPEG, mime="image/png"), img(png(), mime="image/jpeg"),
                      img(mime="image/svg+xml"), img(mime="application/octet-stream"),
                      img(png(4097, 1)), img(png(1, 4097)), img(task=" "), img(task="x"*241),
                      img(png()[:16]), img(JPEG[:4], mime="image/jpeg")):
            reject(s, VISION, trial, (400, 413))
        for trial in (clip(b"plain text"), clip(b"\x1a\x45\xdf\xa3", mime="audio/webm"),
                      clip(mime="audio/mp4"), clip(wav(rate=4000)), clip(wav(rate=64000)),
                      clip(wav(channels=3)), clip(wav(sample_width=1)), clip(wav(frames=0)),
                      clip(wav(frames=16000 * 20 + 2)), clip(wav()[:20])):
            reject(s, VOICE, trial, (400, 413))

        for p in (img(), img(JPEG, mime="image/jpeg")):
            obj = s.api(VISION, p)
            check("vision", "explicit mock provenance", obj["provider"] == "mock")
            check("vision", "read-only text draft", set(obj["suggestion"]) == {"kind", "text"} and bool(obj["suggestion"]["text"].strip()))
            check("vision", "mock visibly distinguished", "模拟" in obj["suggestion"]["text"] or "mock" in obj["suggestion"]["text"].lower())
            check("vision", "no uploaded blob echoed", p["base64"] not in json.dumps(obj))
        for p in (clip(), clip(wav(rate=8000, channels=2)), clip(wav(rate=48000)), clip(wav(rate=8000, frames=8000*20))):
            obj = s.api(VOICE, p)
            check("voice", "explicit mock provenance", obj.get("provider") == "mock")
            check("voice", "transcript not executable", isinstance(obj.get("text"), str) and bool(obj["text"].strip()) and not {"command", "actions"}.intersection(obj))
            check("voice", "mock visibly distinguished", "模拟" in obj["text"] or "mock" in obj["text"].lower())
        for path in ("/api/ai/execute", "/api/ai/run", "/api/ai/record", "/api/ai/capture"):
            check("local-boundary", "no automatic capture/execute endpoint", s.request(path, {})[0] in (404, 405))

    remote = {"SKYPILOT_AI_MODE": "remote", "SKYPILOT_AI_BASE_URL": "https://example.invalid:444/v1",
              "SKYPILOT_AI_MODEL": "synthetic-text", "SKYPILOT_AI_API_KEY": KEY}
    # Configuration inspection only: do not test live provider compatibility against a real service.
    for extra, expected_audio in (({}, ""), ({"SKYPILOT_AI_AUDIO_MODEL": "custom/test-audio"}, "custom/test-audio"),
                                  ({"SKYPILOT_AI_AUDIO_MODEL": "bad model"}, "")):
        with running(cmd, {**remote, **extra}) as s:
            info = expect_status(s, "remote", True, bool(expected_audio), expected_audio)
            check("status", "disclosed host and port; no path", info["destination"] == "example.invalid:444")
    print("PASS core API:", dict(COUNT), f"({sum(COUNT.values())} application-level checks); "
          "all synthetic, zero live provider calls; recognition accuracy untested.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="+")
    run(parser.parse_args().command)
