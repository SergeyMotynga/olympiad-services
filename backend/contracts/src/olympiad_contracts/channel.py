"""Подключение сервисов к Access в локальном и сетевом режиме."""

from os import getenv
from pathlib import Path

import grpc


def access_channel(target: str) -> grpc.aio.Channel:
    ca = getenv("ACCESS_GRPC_CA")
    cert = getenv("ACCESS_GRPC_CLIENT_CERT")
    key = getenv("ACCESS_GRPC_CLIENT_KEY")
    if ca is None and cert is None and key is None:
        return grpc.aio.insecure_channel(target)
    if not ca or not cert or not key:
        raise ValueError("Для mTLS укажите CA сервера, сертификат и ключ клиента Access.")
    credentials = grpc.ssl_channel_credentials(
        root_certificates=Path(ca).read_bytes(),
        private_key=Path(key).read_bytes(),
        certificate_chain=Path(cert).read_bytes(),
    )
    return grpc.aio.secure_channel(target, credentials)
