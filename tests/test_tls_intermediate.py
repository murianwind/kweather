"""Feature: 서버가 빠뜨린 중간 인증서를 받아 와 TLS 검증을 완성한다

  케이웨더 서버는 중간 인증서를 보내지 않아 기본 검증이 실패한다.
  서버 인증서에 적힌 발급자 주소(CA Issuers)에서 중간 인증서를 받아 검증에 더한다.
  받아 온 인증서는 믿지 않는다. 신뢰하는 최상위 인증서까지 이어질 때만 통과한다.
"""
import asyncio
import ssl

import aiohttp
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.hazmat.primitives import serialization
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.kweather import tls

from .tls_helpers import (
    AIA_URL,
    ATTACKER_AIA_URL,
    DOWN_AIA_URL,
    Pki,
    der,
    handshake,
    pem,
    server_context,
)

pytestmark = pytest.mark.usefixtures("resolver")


def _verifies(context: ssl.SSLContext, server: ssl.SSLContext) -> bool:
    try:
        handshake(context, server)
    except ssl.SSLError:
        return False
    return True


async def test_default_verification_fails_without_intermediate(
    hass: HomeAssistant, pki: Pki
) -> None:
    """Scenario: 중간 인증서 없이는 서버 인증서를 검증하지 못한다."""
    server = server_context(pki.leaf, pki.leaf_key)

    context = await hass.async_add_executor_job(tls.build_ssl_context, [])

    assert not _verifies(context, server)


async def test_fetched_intermediate_completes_verification(
    hass: HomeAssistant, pki: Pki, aioclient_mock
) -> None:
    """Scenario: 발급자 주소에서 받은 중간 인증서로 검증이 통과한다."""
    # Given 발급자 주소가 중간 인증서(DER)를 준다
    aioclient_mock.get(AIA_URL, content=der(pki.intermediate))
    server = server_context(pki.leaf, pki.leaf_key)

    # When 서버 인증서를 보고 검증 설정을 만든다
    context = await tls.async_build_completing_context(
        hass, async_get_clientsession(hass), pki.leaf
    )

    # Then 그 설정으로 검증이 통과한다
    assert context is not None
    assert _verifies(context, server)


@pytest.mark.parametrize("encoding", ["pem", "pkcs7"])
async def test_intermediate_in_other_formats_is_read(
    hass: HomeAssistant, pki: Pki, aioclient_mock, encoding: str
) -> None:
    """Scenario: 발급자 주소가 PEM이나 PKCS#7로 줘도 중간 인증서를 읽는다."""
    if encoding == "pem":
        body = pem(pki.intermediate).encode()
    else:
        body = pkcs7.serialize_certificates(
            [pki.intermediate], serialization.Encoding.DER
        )
    aioclient_mock.get(AIA_URL, content=body)

    found = await tls.async_fetch_intermediates(async_get_clientsession(hass), pki.leaf)

    assert found == [pki.intermediate]


async def test_forged_intermediate_is_rejected(
    hass: HomeAssistant, pki: Pki, aioclient_mock
) -> None:
    """Scenario: 같은 이름과 키를 흉내 낸 가짜 중간 인증서로는 통과하지 못한다."""
    # Given 발급자 주소를 가로챈 공격자가 다른 최상위 키로 서명한 중간 인증서를 준다
    aioclient_mock.get(AIA_URL, content=der(pki.fake_intermediate))
    server = server_context(pki.leaf, pki.leaf_key)

    context = await tls.async_build_completing_context(
        hass, async_get_clientsession(hass), pki.leaf
    )

    # Then 신뢰하는 최상위 인증서까지 이어지지 않아 검증에 실패한다
    assert context is not None
    assert not _verifies(context, server)


async def test_self_signed_certificate_is_never_trusted(
    hass: HomeAssistant, pki: Pki, aioclient_mock
) -> None:
    """Scenario: 공격자 서버가 자기 최상위 인증서를 발급자 주소로 줘도 믿지 않는다."""
    # Given 공격자 서버 인증서의 발급자 주소가 공격자의 자체 서명 인증서를 준다
    aioclient_mock.get(ATTACKER_AIA_URL, content=der(pki.attacker_root))
    attacker = server_context(pki.attacker_leaf, pki.attacker_leaf_key)

    found = await tls.async_fetch_intermediates(
        async_get_clientsession(hass), pki.attacker_leaf
    )
    context = await tls.async_build_completing_context(
        hass, async_get_clientsession(hass), pki.attacker_leaf
    )

    # Then 자체 서명 인증서는 버려지고 검증 설정을 만들지 않는다
    assert found == []
    assert context is None
    # And 기본 검증으로도 공격자 서버는 통과하지 못한다
    default = await hass.async_add_executor_job(tls.build_ssl_context, [])
    assert not _verifies(default, attacker)


async def test_issuer_chain_is_followed_up_to_limit(
    hass: HomeAssistant, pki: Pki, aioclient_mock
) -> None:
    """Scenario: 발급자 주소가 꼬리를 물어도 정해진 단계까지만 따라간다."""
    # Given 서버 인증서의 발급자 주소가 다시 자기 자신(같은 주소)을 가리키는 인증서를 준다
    aioclient_mock.get(AIA_URL, content=der(pki.leaf))

    found = await tls.async_fetch_intermediates(async_get_clientsession(hass), pki.leaf)

    # Then 정해진 단계 수만큼만 요청하고 멈춘다
    assert aioclient_mock.call_count == tls.MAX_DEPTH
    assert len(found) <= tls.MAX_DEPTH


async def test_oversized_or_broken_response_is_ignored(
    hass: HomeAssistant, pki: Pki, aioclient_mock
) -> None:
    """Scenario: 너무 크거나 인증서가 아닌 응답은 무시한다."""
    aioclient_mock.get(AIA_URL, content=b"x" * (tls.MAX_CERT_BYTES + 1))

    found = await tls.async_fetch_intermediates(async_get_clientsession(hass), pki.leaf)

    assert found == []


async def test_non_http_issuer_url_is_not_fetched(
    hass: HomeAssistant, pki: Pki, aioclient_mock
) -> None:
    """Scenario: http(s)가 아닌 발급자 주소(ldap 등)는 요청하지 않는다."""
    # Given 서버 인증서의 발급자 주소에 ldap, file, http 주소가 차례로 적혀 있다
    other_urls = ("ldap://ca.example.test/cn=ca", "file:///etc/passwd")
    leaf = pki.issue_leaf((*other_urls, AIA_URL))
    for url in other_urls:
        aioclient_mock.get(url, status=404)
    aioclient_mock.get(AIA_URL, content=der(pki.intermediate))

    # When 중간 인증서를 받는다
    found = await tls.async_fetch_intermediates(async_get_clientsession(hass), leaf)

    # Then http 주소만 요청해 중간 인증서를 받는다
    assert [str(call[1]) for call in aioclient_mock.mock_calls] == [AIA_URL]
    assert found == [pki.intermediate]


async def test_declared_oversized_response_is_not_read(
    hass: HomeAssistant, pki: Pki, aioclient_mock
) -> None:
    """Scenario: 응답이 상한보다 크다고 알리면 본문을 읽지 않는다."""
    # Given 발급자 주소가 진짜 중간 인증서를 주지만 크기를 아주 크게 알린다
    aioclient_mock.get(
        AIA_URL,
        content=der(pki.intermediate),
        headers={"Content-Length": str(500 * 1024 * 1024)},
    )

    found = await tls.async_fetch_intermediates(async_get_clientsession(hass), pki.leaf)

    assert found == []


async def test_streamed_oversized_response_stops_at_limit(
    hass: HomeAssistant, pki: Pki, aioclient_mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: 크기를 알리지 않고 큰 본문을 보내면 상한을 넘는 순간 읽기를 멈춘다."""
    # Given 발급자 주소가 상한의 열 배인 본문을 크기 정보 없이 보낸다
    aioclient_mock.get(AIA_URL, content=b"x" * (tls.MAX_CERT_BYTES * 10))
    bytes_read = 0
    original_read = aiohttp.StreamReader.read

    async def counting_read(self, n=-1):
        nonlocal bytes_read
        data = await original_read(self, n)
        bytes_read += len(data)
        return data

    monkeypatch.setattr(aiohttp.StreamReader, "read", counting_read)

    # When 중간 인증서를 받는다
    found = await tls.async_fetch_intermediates(async_get_clientsession(hass), pki.leaf)

    # Then 아무것도 받지 않고, 상한을 넘긴 첫 조각에서 읽기를 멈춘다
    assert found == []
    assert tls.MAX_CERT_BYTES < bytes_read <= tls.MAX_CERT_BYTES + tls._READ_CHUNK


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "192.168.0.10", "10.0.0.5", "169.254.1.1", "::1"]
)
async def test_issuer_url_on_internal_network_is_not_requested(
    hass: HomeAssistant, pki: Pki, aioclient_mock, resolver, address: str
) -> None:
    """Scenario: 발급자 주소가 내부망 주소로 이어지면 요청하지 않는다."""
    # Given 발급자 주소의 호스트가 내부망 주소로 찾아진다
    resolver.return_value = [address]
    aioclient_mock.get(AIA_URL, content=der(pki.intermediate))

    found = await tls.async_fetch_intermediates(async_get_clientsession(hass), pki.leaf)

    # Then 요청을 보내지 않는다
    assert found == []
    assert aioclient_mock.call_count == 0


async def test_unresolvable_issuer_host_is_not_requested(
    hass: HomeAssistant, pki: Pki, aioclient_mock, resolver
) -> None:
    """Scenario: 발급자 주소의 호스트를 찾지 못하면 요청하지 않는다."""
    resolver.return_value = []
    aioclient_mock.get(AIA_URL, content=der(pki.intermediate))

    found = await tls.async_fetch_intermediates(async_get_clientsession(hass), pki.leaf)

    assert found == []
    assert aioclient_mock.call_count == 0


async def test_redirect_from_issuer_url_is_not_followed(
    hass: HomeAssistant, pki: Pki, aioclient_mock
) -> None:
    """Scenario: 발급자 주소가 다른 곳으로 보내면 따라가지 않는다."""
    # Given 발급자 주소가 내부망 주소로 리다이렉트한다
    internal = "http://127.0.0.1:8123/intermediate.cer"
    aioclient_mock.get(AIA_URL, status=302, headers={"Location": internal})
    aioclient_mock.get(internal, content=der(pki.intermediate))

    found = await tls.async_fetch_intermediates(async_get_clientsession(hass), pki.leaf)

    # Then 리다이렉트 대상은 요청하지 않는다
    assert found == []
    assert [str(call[1]) for call in aioclient_mock.mock_calls] == [AIA_URL]


def test_public_address_check() -> None:
    """Scenario: 인터넷 주소만 공개 주소로 본다."""
    assert tls.is_public_address("1.1.1.1") is True
    assert tls.is_public_address("172.16.0.1") is False
    assert tls.is_public_address("fe80::1") is False
    assert tls.is_public_address("not-an-ip") is False


async def test_next_issuer_url_is_tried_when_first_fails(
    hass: HomeAssistant, pki: Pki, aioclient_mock
) -> None:
    """Scenario: 발급자 주소가 여럿이면 첫 주소가 실패해도 다음 주소에서 받는다."""
    # Given 서버 인증서에 발급자 주소가 둘 있고, 첫 주소는 서버 오류를 낸다
    aioclient_mock.get(DOWN_AIA_URL, status=500)
    aioclient_mock.get(AIA_URL, content=der(pki.intermediate))

    leaf = pki.issue_leaf((DOWN_AIA_URL, AIA_URL))

    found = await tls.async_fetch_intermediates(async_get_clientsession(hass), leaf)

    # Then 두 번째 주소에서 받은 중간 인증서를 쓴다
    assert found == [pki.intermediate]


async def test_peer_certificate_is_read_from_server(pki: Pki, socket_enabled) -> None:
    """Scenario: 서버에 붙어 검증 없이 서버 인증서만 읽고 연결을 닫는다."""
    # Given 중간 인증서 없이 서버 인증서만 보내는 TLS 서버가 있다
    closed = asyncio.Event()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read()  # 클라이언트가 끊을 때까지 기다린다
        writer.close()
        closed.set()

    server = await asyncio.start_server(
        handle, "127.0.0.1", 0, ssl=server_context(pki.leaf, pki.leaf_key)
    )
    port = server.sockets[0].getsockname()[1]
    try:
        # When 서버 인증서를 읽는다
        cert = await tls.async_fetch_peer_certificate("127.0.0.1", port)

        # Then 서버 인증서를 돌려주고 연결은 닫혀 있다
        assert cert == pki.leaf
        async with asyncio.timeout(5):
            await closed.wait()
    finally:
        server.close()
        await server.wait_closed()


class _FakeWriter:
    """서버 인증서를 내주지 못하는 연결."""

    def __init__(self, ssl_object) -> None:
        self._ssl_object = ssl_object
        self.closed = False

    def get_extra_info(self, name: str):
        assert name == "ssl_object"
        return self._ssl_object

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        return None


class _PeerCertificateSslObject:
    """getpeercert가 정해 둔 값을 돌려주는 TLS 세션."""

    def __init__(self, der: bytes | None) -> None:
        self._der = der

    def getpeercert(self, binary_form: bool = False) -> bytes | None:
        return self._der


@pytest.mark.parametrize(
    "ssl_object",
    [None, _PeerCertificateSslObject(None), _PeerCertificateSslObject(b"")],
    ids=["no_tls_session", "no_peer_certificate", "empty_peer_certificate"],
)
async def test_missing_peer_certificate_raises_value_error(
    monkeypatch: pytest.MonkeyPatch, ssl_object
) -> None:
    """Scenario: 서버 인증서를 읽지 못하면 ValueError를 내고 연결은 닫는다."""
    # Given 연결은 됐지만 서버 인증서를 얻을 수 없다
    writer = _FakeWriter(ssl_object)

    async def fake_open_connection(*args, **kwargs):
        return None, writer

    monkeypatch.setattr(asyncio, "open_connection", fake_open_connection)

    # When 서버 인증서를 읽는다
    # Then 호출하는 쪽이 처리하는 ValueError가 난다
    with pytest.raises(ValueError):
        await tls.async_fetch_peer_certificate("127.0.0.1", 443)
    # And 연결은 닫혀 있다
    assert writer.closed


async def test_issuer_urls_per_step_are_capped(
    hass: HomeAssistant, pki: Pki, aioclient_mock
) -> None:
    """Scenario: 발급자 주소가 상한보다 많으면 상한까지만 요청한다."""
    # Given 서버 인증서에 장애 중인 발급자 주소가 상한보다 둘 많다
    urls = tuple(
        f"http://ca-{index}.example.test/intermediate.cer"
        for index in range(tls.MAX_ISSUER_URLS + 2)
    )
    for url in urls:
        aioclient_mock.get(url, status=500)

    found = await tls.async_fetch_intermediates(
        async_get_clientsession(hass), pki.issue_leaf(urls)
    )

    # Then 아무것도 받지 않고, 앞의 상한 개수만 요청한다
    assert found == []
    assert [str(call[1]) for call in aioclient_mock.mock_calls] == list(
        urls[: tls.MAX_ISSUER_URLS]
    )
