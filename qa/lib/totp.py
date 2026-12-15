"""RFC 6238 TOTP (SHA1, 6 digits, 30s), stdlib only."""
import base64, hashlib, hmac, struct, time


def totp(secret: str, at: float | None = None, step: int = 30, digits: int = 6) -> str:
    key = base64.b32decode(secret.upper() + '=' * (-len(secret) % 8))
    counter = int((at or time.time()) // step)
    h = hmac.new(key, struct.pack('>Q', counter), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    code = (struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)
