"""케이웨더 서버가 빠뜨린 중간 인증서를 받아 와 TLS 검증을 완성한다.

케이웨더 서버는 서버 인증서만 보내고 중간 인증서를 보내지 않는다. 브라우저와
Windows는 서버 인증서에 적힌 발급자 주소(CA Issuers)에서 중간 인증서를 받아
검증을 마치지만 Home Assistant(OpenSSL)는 그렇게 하지 않아 검증에 실패한다.
이 모듈이 그 과정을 대신한다.

받아 온 인증서는 믿지 않는다. 자체 서명 인증서는 버리고, 나머지는 신뢰 목록의
최상위 인증서까지 서명이 이어질 때만 검증에 쓰인다. 이를 위해 파이썬 3.13부터
기본으로 켜지는 VERIFY_X509_PARTIAL_CHAIN을 끈다. 이 플래그가 켜져 있으면 신뢰
목록에 넣은 중간 인증서가 그 자체로 신뢰 기준이 되어 가짜 중간 인증서도 통과한다.
"""
from __future__ import annotations

import asyncio
import logging
import ssl

import aiohttp
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import AuthorityInformationAccessOID
from homeassistant.core import HomeAssistant
from homeassistant.util import ssl as ssl_util
from yarl import URL

_LOGGER = logging.getLogger(__name__)

# 발급자 주소를 따라가는 최대 단계 수. 보통 중간 인증서는 1~2단계다.
MAX_DEPTH = 3
# 인증서 파일 하나의 최대 크기. 보통 수 KB다.
MAX_CERT_BYTES = 64 * 1024
# 발급자 주소 요청과 서버 인증서 읽기의 제한 시간(초).
FETCH_TIMEOUT = 10

_FETCHABLE_SCHEMES = ("http", "https")


def is_fetchable_url(url: str) -> bool:
    """요청해도 되는 발급자 주소인지 확인한다 (http, https만)."""
    return URL(url).scheme in _FETCHABLE_SCHEMES


def ca_issuer_urls(cert: x509.Certificate) -> list[str]:
    """인증서에 적힌 발급자 주소(CA Issuers) 목록."""
    try:
        aia = cert.extensions.get_extension_for_class(x509.AuthorityInformationAccess)
    except x509.ExtensionNotFound:
        return []
    return [
        description.access_location.value
        for description in aia.value
        if description.access_method == AuthorityInformationAccessOID.CA_ISSUERS
        and isinstance(description.access_location, x509.UniformResourceIdentifier)
    ]


def parse_certificates(body: bytes) -> list[x509.Certificate]:
    """발급자 주소의 응답을 인증서로 읽는다 (DER, PEM, PKCS#7)."""
    loaders = (
        lambda data: [x509.load_der_x509_certificate(data)],
        x509.load_pem_x509_certificates,
        pkcs7.load_der_pkcs7_certificates,
        pkcs7.load_pem_pkcs7_certificates,
    )
    for loader in loaders:
        try:
            return loader(body)
        except ValueError:
            continue
    return []


def is_self_signed(cert: x509.Certificate) -> bool:
    """자체 서명(최상위) 인증서인지 확인한다. 받아 온 것 중 이런 인증서는 믿지 않는다."""
    return cert.subject == cert.issuer


def build_ssl_context(intermediates: list[x509.Certificate]) -> ssl.SSLContext:
    """신뢰 목록에 중간 인증서를 더한 검증용 설정을 만든다.

    인증서 파일을 읽으므로 이벤트 루프 밖(executor)에서 부른다.
    """
    context = ssl_util.create_client_context(alpn_protocols=ssl_util.SSL_ALPN_HTTP11)
    context.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    for cert in intermediates:
        context.load_verify_locations(
            cadata=cert.public_bytes(serialization.Encoding.PEM).decode()
        )
    return context


async def async_fetch_peer_certificate(host: str, port: int = 443) -> x509.Certificate:
    """서버에 붙어 서버 인증서를 읽는다.

    발급자 주소를 알아내려고 인증서만 읽고 바로 끊는다. 이 연결로는 데이터를
    주고받지 않으므로 검증하지 않는 설정을 쓴다.
    """
    async with asyncio.timeout(FETCH_TIMEOUT):
        _, writer = await asyncio.open_connection(
            host,
            port,
            ssl=ssl_util.client_context_no_verify(),
            server_hostname=host,
        )
    try:
        der = writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
    finally:
        writer.close()
    return x509.load_der_x509_certificate(der)


async def _async_download(session: aiohttp.ClientSession, url: str) -> bytes | None:
    try:
        async with asyncio.timeout(FETCH_TIMEOUT), session.get(url) as response:
            response.raise_for_status()
            body = await response.read()
    except (aiohttp.ClientError, TimeoutError) as err:
        _LOGGER.debug("발급자 주소 %s 요청 실패: %s", url, err)
        return None
    if len(body) > MAX_CERT_BYTES:
        _LOGGER.debug("발급자 주소 %s 응답이 너무 큼: %d 바이트", url, len(body))
        return None
    return body


async def async_fetch_intermediates(
    session: aiohttp.ClientSession, leaf: x509.Certificate
) -> list[x509.Certificate]:
    """서버 인증서의 발급자 주소를 따라가며 중간 인증서를 모은다.

    자체 서명 인증서는 버리고, 최대 MAX_DEPTH번만 요청한다.
    """
    found: list[x509.Certificate] = []
    current = leaf
    for _ in range(MAX_DEPTH):
        urls = [url for url in ca_issuer_urls(current) if is_fetchable_url(url)]
        if not urls:
            break
        body = await _async_download(session, urls[0])
        if body is None:
            break
        certs = [cert for cert in parse_certificates(body) if not is_self_signed(cert)]
        if not certs:
            break
        found.extend(certs)
        current = certs[0]
    return found


async def async_build_completing_context(
    hass: HomeAssistant, session: aiohttp.ClientSession, leaf: x509.Certificate
) -> ssl.SSLContext | None:
    """빠진 중간 인증서를 받아 검증용 설정을 만든다. 받은 것이 없으면 None."""
    intermediates = await async_fetch_intermediates(session, leaf)
    if not intermediates:
        return None
    return await hass.async_add_executor_job(build_ssl_context, intermediates)
