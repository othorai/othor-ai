# SPDX-License-Identifier: Apache-2.0
from collections.abc import Iterator

import pytest

from tests.unit.ontology.conftest import sample, world  # noqa: F401  (the compiled sample)


@pytest.fixture
def core_detectors() -> Iterator[None]:
    """The open core's detectors only, whatever ran before in this process: a plug-in loaded by
    an earlier test (the External Signals one registers outside_moved and outside_link, and names
    their versions in `sweep._PLUGIN_VERSIONED`) stays registered for the session, so a test of
    the core Sweep's versions read them or not by test order (0.42 release check). Both
    registries are put back exactly as they were after the test."""
    from othor.engine import sweep
    from othor.engine.detectors.base import REGISTRY, core

    registry, versioned, own = dict(REGISTRY), list(sweep._PLUGIN_VERSIONED), core()
    REGISTRY.clear()
    REGISTRY.update(own)
    sweep._PLUGIN_VERSIONED.clear()
    try:
        yield
    finally:
        REGISTRY.clear()
        REGISTRY.update(registry)
        sweep._PLUGIN_VERSIONED[:] = versioned
