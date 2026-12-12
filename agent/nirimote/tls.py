"""Self-signed TLS certificate for the agent.

The phone app does not trust certificate authorities for the agent. Instead it pins
the SHA-256 fingerprint of this certificate the first time you pair, after you
compare the short fingerprint on both screens (like SSH host keys).
"""

from __future__ import annotations

import datetime
import hashlib
import ipaddress
import os
import socket
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from .config import config_dir

VALID_DAYS = 3650


def cert_paths() -> tuple[Path, Path]:
    base = config_dir()
    return base / "agent-cert.pem", base / "agent-key.pem"


def _generate(cert_path: Path, key_path: Path, ips: list[str]) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    host = socket.gethostname() or "nirimote"
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"NiriMote agent ({host})")])
    alt: list[x509.GeneralName] = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    for ip in ips:
        try:
            alt.append(x509.IPAddress(ipaddress.ip_address(ip)))
        except ValueError:
            continue
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=VALID_DAYS))
        .add_extension(x509.SubjectAlternativeName(alt), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    cert_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def ensure_certificate(ips: list[str]) -> tuple[Path, Path]:
    """Return (cert, key) paths, creating a new certificate on first use."""
    cert_path, key_path = cert_paths()
    if not (cert_path.exists() and key_path.exists()):
        _generate(cert_path, key_path, ips)
    return cert_path, key_path


def fingerprint(cert_path: Path) -> str:
    """Full SHA-256 fingerprint of the certificate as 64 hex characters."""
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    return hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()


def short_fingerprint(full_hex: str) -> str:
    """First 8 bytes in four groups, e.g. ``A1B2 C3D4 E5F6 0718``. Shown on both screens."""
    head = full_hex[:16].upper()
    return " ".join(head[i : i + 4] for i in range(0, 16, 4))
