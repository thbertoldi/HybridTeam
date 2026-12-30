"""Seal the trusted Python worker independently of task data and operator credentials."""

import base64
import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import agent_protocol as protocol
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = Path(__file__).resolve().parents[2]
_MODULES = ("agent_protocol", "codex_exec", "codex_delivery", "codex_check", "codex_work")
_BOOT = """
import hashlib, json, os, sys, tempfile, zipfile
from pathlib import Path
try:
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'agent.zip'
        with path.open('xb') as out:
            for n in range(int(sys.argv[1])):
                out.write((Path('/input') / ('part-%06d' % n)).read_bytes())
        with path.open('rb') as src:
            if hashlib.file_digest(src, 'sha256').hexdigest() != sys.argv[2]:
                raise ValueError
        sys.path.insert(0, str(path))
        from agent_protocol import serve
        serve(json.loads(Path('/input/identity').read_bytes()), int(sys.argv[3]))
except Exception:
    raise SystemExit(1) from None
"""
COMMAND = ["/usr/bin/python", "-I", "-B", "-S", "-c", _BOOT]


def bundle():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path in [*(ROOT / "tools" / f"{name}.py" for name in _MODULES),
                     ROOT / "workspace/lab/pilot_documents.py"]:
            archive.writestr(zipfile.ZipInfo(path.name), path.read_bytes())
    return buffer.getvalue()


def checksum():
    return hashlib.sha256(bundle()).hexdigest()


def _name(common):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common)])


def identities(deadline):
    """One short-lived trust root per Job. Never include the client or issuer key in the workload."""
    now = datetime.now(UTC)
    issuer = _name("Delivery channel")
    root = ec.generate_private_key(ec.SECP256R1())

    def certificate(subject, key, *, authority=False, server=False):
        builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer)
                   .public_key(key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - timedelta(minutes=1))
                   .not_valid_after(now + timedelta(seconds=deadline + 60))
                   .add_extension(x509.BasicConstraints(ca=authority, path_length=0 if authority else None), True)
                   .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
                   .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(root.public_key()), False)
                   .add_extension(x509.KeyUsage(not authority, False, False, False, False,
                                                authority, authority, None, None), True))
        if not authority:
            eku = ExtendedKeyUsageOID.SERVER_AUTH if server else ExtendedKeyUsageOID.CLIENT_AUTH
            builder = builder.add_extension(x509.ExtendedKeyUsage([eku]), False)
        if server:
            builder = builder.add_extension(x509.SubjectAlternativeName([x509.DNSName(protocol.HOST)]), False)
        return builder.sign(root, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode("ascii")

    trust = certificate(issuer, root, authority=True)

    def peer(server):
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
        name = protocol.HOST if server else "Studio"
        return {"key": pem.decode("ascii"), "certificate": certificate(_name(name), key, server=server), "ca": trust}

    return peer(False), peer(True)


def prepare(deadline, expected):
    code = bundle()
    if hashlib.sha256(code).hexdigest() != expected:
        raise ValueError("Agent changed after planning")
    client, server = identities(deadline)
    size = 768 * 1024
    parts = {f"part-{i:06d}": base64.b64encode(code[start:start + size]).decode("ascii")
             for i, start in enumerate(range(0, len(code), size))}
    command = [*COMMAND, str(len(parts)), expected, str(deadline)]
    parts["identity"] = base64.b64encode(json.dumps(server).encode()).decode("ascii")
    return client, parts, command
