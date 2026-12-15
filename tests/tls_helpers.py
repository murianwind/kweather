"""TLS 시나리오용 시험 인증 체계와 메모리 핸드셰이크.

실제 OpenSSL 검증을 네트워크 없이 돌리려고 MemoryBIO로 서버와 클라이언트를 잇는다.
"""
from __future__ import annotations

from dataclasses import dataclass
import datetime
from pathlib import Path
import ssl
import tempfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import AuthorityInformationAccessOID, NameOID

HOST = "weather.kweather.co.kr"
AIA_URL = "http://ca.example.test/intermediate.cer"
RENEWED_AIA_URL = "http://ca.example.test/intermediate-2.cer"
DOWN_AIA_URL = "http://ca-down.example.test/intermediate.cer"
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
    aia_urls: tuple[str, ...] = (),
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
    if aia_urls:
        builder = builder.add_extension(
            x509.AuthorityInformationAccess(
                [
                    x509.AccessDescription(
                        AuthorityInformationAccessOID.CA_ISSUERS,
                        x509.UniformResourceIdentifier(url),
                    )
                    for url in aia_urls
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
    intermediate_key: ec.EllipticCurvePrivateKey
    leaf: x509.Certificate
    leaf_key: ec.EllipticCurvePrivateKey
    fake_intermediate: x509.Certificate
    attacker_root: x509.Certificate
    attacker_leaf: x509.Certificate
    attacker_leaf_key: ec.EllipticCurvePrivateKey
    renewed_intermediate: x509.Certificate
    renewed_leaf: x509.Certificate
    renewed_leaf_key: ec.EllipticCurvePrivateKey

    def issue_leaf(self, aia_urls: tuple[str, ...]) -> x509.Certificate:
        """진짜 중간 인증서가 발급한, 발급자 주소가 aia_urls인 서버 인증서."""
        return _certificate(
            HOST, self.leaf_key, "Test Intermediate", self.intermediate_key,
            ca=False, aia_urls=aia_urls, dns_name=HOST,
        )

    @classmethod
    def create(cls) -> Pki:
        root_key, inter_key, leaf_key = _key(), _key(), _key()
        root = _certificate("Test Root", root_key, "Test Root", root_key, ca=True)
        intermediate = _certificate(
            "Test Intermediate", inter_key, "Test Root", root_key, ca=True
        )
        leaf = _certificate(
            HOST, leaf_key, "Test Intermediate", inter_key,
            ca=False, aia_urls=(AIA_URL,), dns_name=HOST,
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
            ca=False, aia_urls=(ATTACKER_AIA_URL,), dns_name=HOST,
        )
        # 서버가 인증서를 갱신하면서 같은 최상위 아래 새 중간 인증서로 바뀐다.
        renewed_inter_key, renewed_leaf_key = _key(), _key()
        renewed_intermediate = _certificate(
            "Test Intermediate 2", renewed_inter_key, "Test Root", root_key, ca=True
        )
        renewed_leaf = _certificate(
            HOST, renewed_leaf_key, "Test Intermediate 2", renewed_inter_key,
            ca=False, aia_urls=(RENEWED_AIA_URL,), dns_name=HOST,
        )
        return cls(
            root, intermediate, inter_key, leaf, leaf_key,
            fake_intermediate, attacker_root, attacker_leaf, attacker_leaf_key,
            renewed_intermediate, renewed_leaf, renewed_leaf_key,
        )

    def trust_root_file(self, directory: Path) -> str:
        """신뢰 목록으로 쓸 최상위 인증서 파일을 directory에 만들고 경로를 돌려준다."""
        path = directory / "trusted-root.pem"
        path.write_text(pem(self.root))
        return str(path)


def server_context(cert: x509.Certificate, key: ec.EllipticCurvePrivateKey) -> ssl.SSLContext:
    """중간 인증서 없이 서버 인증서 하나만 보내는 서버."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    # load_cert_chain은 파일만 받으므로 잠깐 쓰고 바로 지운다.
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "server.pem"
        path.write_text(pem(cert) + key_pem)
        context.load_cert_chain(path)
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
