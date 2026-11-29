"""AES-128 encrypted storage for historical video source files."""
import os
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

MAGIC = b"SDRVID1"

def _key_path():
    base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Sudarshana"
    base.mkdir(parents=True, exist_ok=True)
    path = base / "video-vault.key"
    if not path.exists():
        path.write_bytes(os.urandom(16))
    return path

def encrypt_video(source, key=None, output_path=None):
    """Encrypt file with AES-128-CBC + PKCS7 padding; return vault path."""
    from cryptography.hazmat.primitives.padding import PKCS7
    src = Path(source)
    dest = Path(output_path) if output_path else src.with_suffix(src.suffix + ".sdrenc")
    iv = os.urandom(16)
    pad = PKCS7(128).padder()
    enc = Cipher(algorithms.AES(key or _key_path().read_bytes()), modes.CBC(iv)).encryptor()
    with src.open('rb') as inp, dest.open('wb') as out:
        out.write(MAGIC + iv)
        while chunk := inp.read(1024 * 1024):
            padded = pad.update(chunk)
            if padded: out.write(enc.update(padded))
        out.write(enc.update(pad.finalize()) + enc.finalize())
    return str(dest)

def decrypt_temp(source):
    """Decrypt encrypted vault file into a temporary file for OpenCV."""
    from cryptography.hazmat.primitives.padding import PKCS7
    src = Path(source)
    with src.open('rb') as f:
        header = f.read(len(MAGIC) + 16)
        if not header.startswith(MAGIC): raise ValueError("Not a Sudarshana encrypted video")
        iv = header[len(MAGIC):]
        dec = Cipher(algorithms.AES(_key_path().read_bytes()), modes.CBC(iv)).decryptor()
        unpad = PKCS7(128).unpadder()
        fd, temp_path = tempfile.mkstemp(suffix=src.name.replace('.sdrenc',''))
        try:
            with os.fdopen(fd, 'wb') as out:
                while chunk := f.read(1024 * 1024):
                    plain = unpad.update(dec.update(chunk))
                    if plain: out.write(plain)
                tail = unpad.update(dec.finalize()) + unpad.finalize()
                if tail: out.write(tail)
            return temp_path
        except Exception:
            os.unlink(temp_path)
            raise
