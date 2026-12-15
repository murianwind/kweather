"""TLS 시나리오용 시험 인증 체계와 메모리 핸드셰이크.

실제 OpenSSL 검증을 네트워크 없이 돌리려고 MemoryBIO로 서버와 클라이언트를 잇는다.
"""
from __future__ import annotations

from dataclasses import dataclass
import datetime
import ssl
import tempfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import AuthorityInformationAccessOID, NameOID

HOST = "weather.kweather.co.kr"
AIA_URL = "http://ca.example.test/intermediate.cer"
ATTACKER_AIA_URL = "http://attacker.example.test/root.cer"


def _name(common_name: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def _key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def _certificate(
    subject: str,
    key: ec.EllipticCurvePrivateKey,
    issuer: str,
    issuer_key: ec.EllipticCurvePrivateKey,
    *,
    ca: bool,
    aia_url: str | None = None,
    dns_name: str | None = None,
) -> x509.Certificate:
    now = datetime.datetime.now(datetime.UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(_name(subject))
        .issuer_name(_name(issuer))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=ca,
                crl_sign=ca,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()),
            critical=False,
        )
    )
    if aia_url:
        builder = builder.add_extension(
            x509.AuthorityInformationAccess(
                [
                    x509.AccessDescription(
                        AuthorityInformationAccessOID.CA_ISSUERS,
                        x509.UniformResourceIdentifier(aia_url),
                    )
                ]
            ),
            critical=False,
        )
    if dns_name:
        builder = builder.add_extension(
            x509.SubjectAlternativeName([x509.DNSName(dns_name)]), critical=False
        ).add_extension(
            x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]),
            critical=False,
        )
    return builder.sign(issuer_key, hashes.SHA256())


def pem(cert: x509.Certificate) -> str:
    return cert.public_bytes(serialization.Encoding.PEM).decode()


def der(cert: x509.Certificate) -> bytes:
    return cert.public_bytes(serialization.Encoding.DER)


@dataclass
class Pki:
    """신뢰하는 최상위 → 중간 → 서버 인증서 한 벌과 공격자용 인증서."""

    root: x509.Certificate
    intermediate: x509.Certificate
    leaf: x509.Certificate
    leaf_key: ec.EllipticCurvePrivateKey
    fake_intermediate: x509.Certificate
    attacker_root: x509.Certificate
    attacker_leaf: x509.Certificate
    attacker_leaf_key: ec.EllipticCurvePrivateKey

    @classmethod
    def create(cls) -> Pki:
        root_key, inter_key, leaf_key = _key(), _key(), _key()
        root = _certificate("Test Root", root_key, "Test Root", root_key, ca=True)
        intermediate = _certificate(
            "Test Intermediate", inter_key, "Test Root", root_key, ca=True
        )
        leaf = _certificate(
            HOST, leaf_key, "Test Intermediate", inter_key,
            ca=False, aia_url=AIA_URL, dns_name=HOST,
        )
        # 공격자는 진짜와 같은 이름의 중간 인증서를 자기 최상위 키로 서명한다.
        attacker_root_key, attacker_leaf_key = _key(), _key()
        fake_intermediate = _certificate(
            "Test Intermediate", inter_key, "Attacker Root", attacker_root_key, ca=True
        )
        attacker_root = _certificate(
            "Attacker Root", attacker_root_key, "Attacker Root", attacker_root_key, ca=True
        )
        attacker_leaf = _certificate(
            HOST, attacker_leaf_key, "Attacker Root", attacker_root_key,
            ca=False, aia_url=ATTACKER_AIA_URL, dns_name=HOST,
        )
        return cls(
            root, intermediate, leaf, leaf_key,
            fake_intermediate, attacker_root, attacker_leaf, attacker_leaf_key,
        )

    def trust_root_file(self) -> str:
        """신뢰 목록으로 쓸 최상위 인증서 파일 경로."""
        handle = tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False)
        with handle:
            handle.write(pem(self.root))
        return handle.name


def server_context(cert: x509.Certificate, key: ec.EllipticCurvePrivateKey) -> ssl.SSLContext:
    """중간 인증서 없이 서버 인증서 하나만 보내는 서버."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as handle:
        handle.write(pem(cert))
        handle.write(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ).decode()
        )
    context.load_cert_chain(handle.name)
    return context


def handshake(client: ssl.SSLContext, server: ssl.SSLContext, hostname: str = HOST) -> None:
    """메모리에서 TLS 핸드셰이크를 끝까지 한다. 검증에 실패하면 SSLError를 낸다."""
    c_in, c_out, s_in, s_out = (ssl.MemoryBIO() for _ in range(4))
    client_obj = client.wrap_bio(c_in, c_out, server_hostname=hostname)
    server_obj = server.wrap_bio(s_in, s_out, server_side=True)
    client_done = server_done = False
    for _ in range(20):
        if not client_done:
            try:
                client_obj.do_handshake()
                client_done = True
            except ssl.SSLWantReadError:
                pass
        s_in.write(c_out.read())
        if not server_done:
            try:
                server_obj.do_handshake()
                server_done = True
            except ssl.SSLWantReadError:
                pass
            except ssl.SSLError:
                # 클라이언트가 검증에 실패해 끊으면 서버 쪽도 오류가 난다.
                pass
        c_in.write(s_out.read())
        if client_done and server_done:
            return
    raise AssertionError("핸드셰이크가 끝나지 않았다")
