"""Feature: 서버가 빠뜨린 중간 인증서를 받아 와 TLS 검증을 완성한다

  케이웨더 서버는 중간 인증서를 보내지 않아 기본 검증이 실패한다.
  서버 인증서에 적힌 발급자 주소(CA Issuers)에서 중간 인증서를 받아 검증에 더한다.
  받아 온 인증서는 믿지 않는다. 신뢰하는 최상위 인증서까지 이어질 때만 통과한다.
"""
import ssl

from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.hazmat.primitives import serialization
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.kweather import tls

from .tls_helpers import (
    AIA_URL,
    ATTACKER_AIA_URL,
    Pki,
    der,
    handshake,
    pem,
    server_context,
)


@pytest.fixture
def pki(monkeypatch: pytest.MonkeyPatch) -> Pki:
    """Given 시험용 최상위 인증서만 신뢰한다."""
    pki = Pki.create()
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", pki.trust_root_file())
    return pki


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
    leaf = pki.leaf
    urls = tls.ca_issuer_urls(leaf)
    assert urls == [AIA_URL]
    assert tls.is_fetchable_url("ldap://ca.example.test/cn=ca") is False
    assert tls.is_fetchable_url("file:///etc/passwd") is False
    assert tls.is_fetchable_url(AIA_URL) is True
