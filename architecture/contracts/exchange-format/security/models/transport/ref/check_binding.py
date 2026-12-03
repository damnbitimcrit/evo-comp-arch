#!/usr/bin/env python3
"""Reference check for the Profile T channel binding (BIND.cb).

    python3 -I check_binding.py [--openssl PATH] [--workdir DIR]

The script does three things:
 1. It implements HKDF (RFC 5869 section 2) with the 'cryptography' package and checks it
    against RFC 5869 Appendix A.1.
 2. It implements HKDF-Expand-Label, Derive-Secret (RFC 9846 section 7.1) and
    TLS-Exporter (RFC 9846 section 7.5), and from them the Profile T binding
        cb = TLS-Exporter(LABEL, "", 32)
    with LABEL = "EXPERIMENTAL eca.xf T1 binding". RFC 5705 section 4 lets a label that
    begins with "EXPERIMENTAL" be used without registration. The label to register on
    adoption is "EXPORTER-eca.xf-T1-binding".
 3. It runs real TLS 1.3 connections with mutual certificate authentication between
    'openssl s_server' and 'openssl s_client' on 127.0.0.1, and checks:
      (a) both endpoints export the same cb, i.e. the eca.xf peers on one connection agree;
      (b) cb recomputed by (2) from the EXPORTER_SECRET in the key log equals what OpenSSL
          exports, for SHA-256 and SHA-384 suites, i.e. the reference computation is right;
      (c) a second connection between the same two certificates gives a different cb.
          This is what makes the binding fail across a terminating front end, whose two
          connections are two connections;
      (d) a server that requires a client certificate refuses a client without one, so
          Profile T never runs over a server-only-authenticated connection (AP-4);
      (e) on the same connection, the label of another Profile T version
          ("EXPERIMENTAL eca.xf T2 binding") gives a different value, so two ends that
          disagree on the profile version fail the cb check (rule T-7a; added in the fix
          round of 2026-12-02). Computed with (2) from the key log's EXPORTER_SECRET.
Exit status 0 iff every check passes. The output is plain text, one line per check.
"""
import argparse
import hashlib
import hmac
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF, HKDFExpand
from cryptography.x509.oid import NameOID
import datetime

LABEL = b"EXPERIMENTAL eca.xf T1 binding"
LABEL_T2 = b"EXPERIMENTAL eca.xf T2 binding"   # a later profile version's label, for check (e)
CB_LEN = 32
HASHES = {"sha256": (hashes.SHA256, hashlib.sha256), "sha384": (hashes.SHA384, hashlib.sha384)}

FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + detail) if detail else ''}")
    if not ok:
        FAILS.append(name)


# ---------------------------------------------------------------- (1) HKDF ----
def hkdf_extract_expand(salt, ikm, info, length, h="sha256"):
    return HKDF(algorithm=HASHES[h][0](), length=length, salt=salt, info=info).derive(ikm)


def hkdf_expand(prk, info, length, h):
    return HKDFExpand(algorithm=HASHES[h][0](), length=length, info=info).derive(prk)


def rfc5869_a1():
    ikm = bytes.fromhex("0b" * 22)
    salt = bytes.fromhex("000102030405060708090a0b0c")
    info = bytes.fromhex("f0f1f2f3f4f5f6f7f8f9")
    okm = hkdf_extract_expand(salt, ikm, info, 42)
    want = bytes.fromhex("3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865")
    check("HKDF matches RFC 5869 App. A.1 OKM", okm == want)
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    check("HKDF-Extract matches RFC 5869 App. A.1 PRK",
          prk == bytes.fromhex("077709362c2e32df0ddc3f0dc47bba6390b6c73bb50f9c3122ec844ad7c2b3e5"))


# ------------------------------------------------- (2) TLS 1.3 key schedule ---
def hkdf_expand_label(secret, label, context, length, h):
    full = b"tls13 " + label
    info = length.to_bytes(2, "big") + bytes([len(full)]) + full + bytes([len(context)]) + context
    return hkdf_expand(secret, info, length, h)


def derive_secret(secret, label, transcript_hash, h):
    return hkdf_expand_label(secret, label, transcript_hash, HASHES[h][1]().digest_size, h)


def tls_exporter(exporter_secret, label, context, length, h):
    """RFC 9846 section 7.5:
    HKDF-Expand-Label(Derive-Secret(Secret, label, ""), "exporter", Hash(context_value), key_length)
    Derive-Secret(Secret, label, "") hashes the empty message string."""
    empty_hash = HASHES[h][1](b"").digest()
    inner = derive_secret(exporter_secret, label, empty_hash, h)
    return hkdf_expand_label(inner, b"exporter", HASHES[h][1](context).digest(), length, h)


def profile_t_cb(exporter_secret, h):
    return tls_exporter(exporter_secret, LABEL, b"", CB_LEN, h)


# ----------------------------------------------------------- (3) live TLS ----
def make_pki(d):
    def key():
        return ec.generate_private_key(ec.SECP256R1())

    now = datetime.datetime.now(datetime.timezone.utc)
    ca_key = key()
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "eca test owner trust root")])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
          .not_valid_after(now + datetime.timedelta(days=1))
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .sign(ca_key, hashes.SHA256()))
    out = {"ca": os.path.join(d, "ca.pem")}
    with open(out["ca"], "wb") as fh:
        fh.write(ca.public_bytes(serialization.Encoding.PEM))
    for who, eid in (("A", "0a" * 16), ("B", "0b" * 16)):
        k = key()
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"engine {who}")])
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(ca_name).public_key(k.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
                .not_valid_after(now + datetime.timedelta(days=1))
                # the engine id (eca.engine descriptor id) bound by the trust root (AP-4)
                .add_extension(x509.SubjectAlternativeName([x509.UniformResourceIdentifier(f"urn:eca:engine:{eid}")]),
                               critical=False)
                .sign(ca_key, hashes.SHA256()))
        out[who] = (os.path.join(d, f"{who}.pem"), os.path.join(d, f"{who}.key"))
        with open(out[who][0], "wb") as fh:
            fh.write(cert.public_bytes(serialization.Encoding.PEM))
        with open(out[who][1], "wb") as fh:
            fh.write(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()))
    return out


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


KM_RE = re.compile(r"Keying material:\s*([0-9A-Fa-f]+)")


def one_connection(ossl, pki, d, tag, suite, client_cert=True):
    port = free_port()
    skl, ckl = os.path.join(d, f"srv-{tag}.keylog"), os.path.join(d, f"cli-{tag}.keylog")
    label = LABEL.decode()
    srv = subprocess.Popen(
        [ossl, "s_server", "-accept", f"127.0.0.1:{port}", "-tls1_3", "-ciphersuites", suite,
         "-cert", pki["B"][0], "-key", pki["B"][1], "-CAfile", pki["ca"], "-Verify", "1", "-verify_return_error",
         "-keymatexport", label, "-keymatexportlen", str(CB_LEN), "-keylogfile", skl, "-naccept", "1"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    time.sleep(0.6)  # let s_server bind the port
    cargs = [ossl, "s_client", "-connect", f"127.0.0.1:{port}", "-tls1_3", "-ciphersuites", suite,
             "-CAfile", pki["ca"], "-verify_return_error", "-keymatexport", label,
             "-keymatexportlen", str(CB_LEN), "-keylogfile", ckl]
    if client_cert:
        cargs += ["-cert", pki["A"][0], "-key", pki["A"][1]]
    try:
        cli = subprocess.run(cargs, input="", capture_output=True, text=True, timeout=20)
        cout = cli.stdout + cli.stderr
    except subprocess.TimeoutExpired as e:
        cout = (e.stdout or "") + (e.stderr or "")
    time.sleep(0.3)
    srv.kill()
    sout = srv.communicate()[0]
    ckm = KM_RE.findall(cout)
    skm = KM_RE.findall(sout)
    secret = None
    if os.path.exists(ckl):
        for line in open(ckl):
            if line.startswith("EXPORTER_SECRET "):
                secret = bytes.fromhex(line.split()[2])
    return {"client_km": ckm[-1].lower() if ckm else None, "server_km": skm[-1].lower() if skm else None,
            "exporter_secret": secret, "client_out": cout, "server_out": sout}


def live(ossl, d):
    pki = make_pki(d)
    for suite, h in (("TLS_AES_128_GCM_SHA256", "sha256"), ("TLS_AES_256_GCM_SHA384", "sha384")):
        r1 = one_connection(ossl, pki, d, f"{h}-1", suite)
        r2 = one_connection(ossl, pki, d, f"{h}-2", suite)
        ok_both = r1["client_km"] is not None and r1["client_km"] == r1["server_km"]
        check(f"[{suite}] (a) both endpoints export the same cb", ok_both,
              f"cb={r1['client_km']}" if ok_both else f"client={r1['client_km']} server={r1['server_km']}")
        if r1["exporter_secret"] is not None and r1["client_km"]:
            mine = profile_t_cb(r1["exporter_secret"], h).hex()
            check(f"[{suite}] (b) reference TLS-Exporter from EXPORTER_SECRET equals OpenSSL's export",
                  mine == r1["client_km"])
        else:
            check(f"[{suite}] (b) reference TLS-Exporter from EXPORTER_SECRET equals OpenSSL's export", False,
                  "no EXPORTER_SECRET in key log or no export")
        check(f"[{suite}] (c) a second connection between the same certificates gives a different cb",
              r2["client_km"] is not None and r2["client_km"] != r1["client_km"])
        if r1["exporter_secret"] is not None and r1["client_km"]:
            other = tls_exporter(r1["exporter_secret"], LABEL_T2, b"", CB_LEN, h).hex()
            check(f"[{suite}] (e) the T2 label on the same connection gives a different value",
                  other != r1["client_km"])
    r3 = one_connection(ossl, pki, d, "nocert", "TLS_AES_128_GCM_SHA256", client_cert=False)
    check("(d) a server requiring a client certificate refuses a client without one, and exports nothing",
          r3["server_km"] is None and "peer did not return a certificate" in r3["server_out"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--openssl", default=shutil.which("openssl"))
    ap.add_argument("--workdir")
    a = ap.parse_args()
    rfc5869_a1()
    # a self-consistency vector for the binding computation, for implementers
    vec = profile_t_cb(bytes(32), "sha256").hex()
    print(f"INFO  cb for exporter_secret = 32 zero bytes, SHA-256, label '{LABEL.decode()}': {vec}")
    if not a.openssl:
        check("openssl available for the live checks", False)
    else:
        ver = subprocess.run([a.openssl, "version"], capture_output=True, text=True).stdout.strip()
        print(f"INFO  {ver}")
        d = a.workdir or tempfile.mkdtemp(prefix="auth-transport-cb-")
        os.makedirs(d, exist_ok=True)
        live(a.openssl, d)
    print(f"{'ALL PASS' if not FAILS else 'FAILED: ' + ', '.join(FAILS)}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
