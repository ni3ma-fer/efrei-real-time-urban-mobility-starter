"""Connexion Cassandra paresseuse de l'API : reprise après panne, sans bloquer chaque requête."""
from mobility.api.dependencies import CassandraProvider


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_disabled_provider():
    provider = CassandraProvider(None)
    assert provider.enabled is False
    assert provider.get() is None
    provider.close()


def test_retries_only_after_delay_then_caches_session():
    clock, attempts = Clock(), []
    store = type("Store", (), {"closed": False, "close": lambda self: setattr(self, "closed", True)})()

    def connect():
        attempts.append(clock.now)
        if len(attempts) == 1:
            raise ConnectionError("cluster down")
        return store

    provider = CassandraProvider(connect, retry_seconds=30, clock=clock)
    assert provider.get() is None  # 1re tentative : échec
    clock.now = 10
    assert provider.get() is None  # trop tôt : pas de nouvelle tentative
    clock.now = 31
    assert provider.get() is store  # nouvelle tentative réussie
    clock.now = 100
    assert provider.get() is store  # session réutilisée
    assert attempts == [0, 31]
    provider.close()
    assert store.closed is True
