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
import contextlib
import ipaddress
import logging
import socket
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
# 단계마다 시도할 발급자 주소 수. 보통 하나, 많아야 둘이다.
MAX_ISSUER_URLS = 3
# 인증서 파일 하나의 최대 크기. 보통 수 KB다. 이보다 크면 더 읽지 않는다.
MAX_CERT_BYTES = 64 * 1024
_READ_CHUNK = 8 * 1024
# 발급자 주소 요청과 서버 인증서 읽기의 제한 시간(초).
FETCH_TIMEOUT = 10

_FETCHABLE_SCHEMES = ("http", "https")


def is_fetchable_url(url: str) -> bool:
    """요청해도 되는 발급자 주소 형식인지 확인한다 (http, https만)."""
    parsed = URL(url)
    return parsed.scheme in _FETCHABLE_SCHEMES and bool(parsed.host)


def is_public_address(address: str) -> bool:
    """인터넷 주소인지 확인한다. 사설·루프백·링크 로컬 주소는 아니다."""
    try:
        return ipaddress.ip_address(address).is_global
    except ValueError:
        return False


async def async_resolve_addresses(host: str) -> list[str]:
    """호스트 이름을 IP 주소 목록으로 바꾼다. 찾지 못하면 빈 목록."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            host, None, type=socket.SOCK_STREAM
        )
    except OSError:
        return []
    return [info[4][0] for info in infos]


async def async_is_public_host(host: str) -> bool:
    """호스트가 인터넷 주소로만 이어지는지 확인한다.

    발급자 주소는 아직 검증하지 않은 인증서에서 나오므로, 이 주소로 Home
    Assistant가 내부망 기기에 요청하지 않게 막는다.

    한계: 실제 요청할 때 호스트 이름을 다시 찾으므로, 그 사이에 DNS 응답을
    바꾸는 공격(DNS 재바인딩)까지는 막지 못한다. 그래도 응답을 쓰지 않는 GET
    한 번에 그치고, 받은 내용은 신뢰 목록으로 검증할 때만 쓰인다.
    """
    addresses = await async_resolve_addresses(host)
    return bool(addresses) and all(is_public_address(addr) for addr in addresses)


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
    주고받지 않으므로 검증하지 않는 설정을 쓴다. 인증서를 얻지 못하면 ValueError.
    """
    async with asyncio.timeout(FETCH_TIMEOUT):
        _, writer = await asyncio.open_connection(
            host,
            port,
            ssl=ssl_util.client_context_no_verify(),
            server_hostname=host,
        )
    try:
        ssl_object = writer.get_extra_info("ssl_object")
        der = ssl_object.getpeercert(binary_form=True) if ssl_object else None
    finally:
        writer.close()
        with contextlib.suppress(OSError, TimeoutError):
            async with asyncio.timeout(FETCH_TIMEOUT):
                await writer.wait_closed()
    if not der:
        raise ValueError(f"{host} 서버 인증서를 읽지 못함")
    return x509.load_der_x509_certificate(der)


async def _async_download(session: aiohttp.ClientSession, url: str) -> bytes | None:
    """발급자 주소에서 인증서 파일을 받는다. 실패하거나 너무 크면 None."""
    if not await async_is_public_host(URL(url).host):
        _LOGGER.debug("발급자 주소 %s 는 인터넷 주소가 아니라 요청하지 않음", url)
        return None
    try:
        async with (
            asyncio.timeout(FETCH_TIMEOUT),
            session.get(url, allow_redirects=False) as response,
        ):
            if response.status != 200:
                _LOGGER.debug("발급자 주소 %s 응답 상태 %s", url, response.status)
                return None
            return await _async_read_limited(response)
    except (aiohttp.ClientError, TimeoutError) as err:
        _LOGGER.debug("발급자 주소 %s 요청 실패: %s", url, err)
        return None


async def _async_read_limited(response: aiohttp.ClientResponse) -> bytes | None:
    """본문을 MAX_CERT_BYTES까지만 읽는다. 넘으면 읽기를 멈추고 None."""
    declared = response.headers.get(aiohttp.hdrs.CONTENT_LENGTH)
    if declared is not None and declared.isdigit() and int(declared) > MAX_CERT_BYTES:
        _LOGGER.debug("발급자 주소 응답이 너무 큼: %s 바이트", declared)
        return None
    body = bytearray()
    async for chunk in response.content.iter_chunked(_READ_CHUNK):
        body += chunk
        if len(body) > MAX_CERT_BYTES:
            _LOGGER.debug("발급자 주소 응답이 %d 바이트를 넘어 읽기를 멈춤", MAX_CERT_BYTES)
            return None
    return bytes(body)


async def async_fetch_intermediates(
    session: aiohttp.ClientSession, leaf: x509.Certificate
) -> list[x509.Certificate]:
    """서버 인증서의 발급자 주소를 따라가며 중간 인증서를 모은다.

    자체 서명 인증서는 버리고, 최대 MAX_DEPTH 단계까지만 따라간다.
    """
    found: list[x509.Certificate] = []
    current = leaf
    for _ in range(MAX_DEPTH):
        certs = await _async_fetch_issuer(session, current)
        if not certs:
            break
        found.extend(certs)
        current = certs[0]
    return found


async def _async_fetch_issuer(
    session: aiohttp.ClientSession, cert: x509.Certificate
) -> list[x509.Certificate]:
    """cert의 발급자 주소를 앞에서부터 MAX_ISSUER_URLS개까지 시도해
    처음 받은 중간 인증서들을 돌려준다."""
    urls = [url for url in ca_issuer_urls(cert) if is_fetchable_url(url)]
    for url in urls[:MAX_ISSUER_URLS]:
        body = await _async_download(session, url)
        if body is None:
            continue
        certs = [c for c in parse_certificates(body) if not is_self_signed(c)]
        if certs:
            return certs
    return []


async def async_build_completing_context(
    hass: HomeAssistant, session: aiohttp.ClientSession, leaf: x509.Certificate
) -> ssl.SSLContext | None:
    """빠진 중간 인증서를 받아 검증용 설정을 만든다. 받은 것이 없으면 None."""
    intermediates = await async_fetch_intermediates(session, leaf)
    if not intermediates:
        return None
    return await hass.async_add_executor_job(build_ssl_context, intermediates)
