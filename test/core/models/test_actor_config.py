#!/usr/bin/env python

#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University

"""
Tests for ActorConfig neutral model and load_actor_config().

Spec coverage:
- CFG-07-001: ActorConfig MUST be defined outside the demo layer.
- CFG-07-002: ActorConfig MUST include a default_case_roles field
              (list[CVDRole], default empty list).
- CFG-07-005: load_actor_config() must exist in vultron/config/.
- CFG-07-007: LocalActorConfig must not extend ActorConfig.
"""

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from vultron.config.actor import ActorConfig
from vultron.config.app import load_actor_config, reload_config
from vultron.enums.roles import CVDRole


@pytest.fixture(autouse=True)
def _reset_config_cache() -> Iterator[None]:
    yield
    reload_config()


# ============================================================================
# Basic model tests (CFG-07-001, CFG-07-002)
# ============================================================================


def test_actor_config_default_roles_empty() -> None:
    """ActorConfig.default_case_roles defaults to an empty list (CFG-07-002)."""
    config = ActorConfig()
    assert config.default_case_roles == []


def test_actor_config_case_actor_service_url_defaults_none() -> None:
    """ActorConfig.case_actor_service_url defaults to None (CP-08-001)."""
    config = ActorConfig()
    assert config.case_actor_service_url is None


def test_actor_config_case_actor_service_url_accepts_http_url() -> None:
    """ActorConfig.case_actor_service_url accepts a valid URL string (CP-08-001)."""
    config = ActorConfig.model_validate(
        {"case_actor_service_url": "http://case-actor:7999/api/v2"}
    )
    assert config.case_actor_service_url is not None
    assert "case-actor" in str(config.case_actor_service_url)


def test_actor_config_construction_succeeds_without_case_actor_service_url() -> (
    None
):
    """ActorConfig construction succeeds when case_actor_service_url is absent (CP-08-001)."""
    config = ActorConfig(auto_create_case=True)
    assert config.case_actor_service_url is None


def test_actor_config_auto_create_case_defaults_true() -> None:
    """ActorConfig.auto_create_case defaults to True (CM-15-001, ADR-0015)."""
    config = ActorConfig()
    assert config.auto_create_case is True


def test_actor_config_auto_create_case_can_be_disabled() -> None:
    """ActorConfig.auto_create_case can be set to False (CM-15-001)."""
    config = ActorConfig(auto_create_case=False)
    assert config.auto_create_case is False


def test_actor_config_auto_create_case_roundtrip() -> None:
    """auto_create_case round-trips through model_dump / model_validate."""
    config = ActorConfig(auto_create_case=False)
    restored = ActorConfig.model_validate(config.model_dump())
    assert restored.auto_create_case is False


def test_actor_config_accepts_cvd_roles() -> None:
    """ActorConfig.default_case_roles accepts CVDRoles enum values."""
    config = ActorConfig(default_case_roles=[CVDRole.VENDOR])
    assert CVDRole.VENDOR in config.default_case_roles


def test_actor_config_accepts_multiple_roles() -> None:
    """ActorConfig.default_case_roles accepts multiple roles."""
    config = ActorConfig(
        default_case_roles=[CVDRole.COORDINATOR, CVDRole.VENDOR]
    )
    assert CVDRole.COORDINATOR in config.default_case_roles
    assert CVDRole.VENDOR in config.default_case_roles


def test_actor_config_accepts_role_names_as_strings() -> None:
    """ActorConfig.default_case_roles parses role names from strings (YAML compat)."""
    config = ActorConfig.model_validate(
        {"default_case_roles": ["VENDOR", "COORDINATOR"]}
    )
    assert CVDRole.VENDOR in config.default_case_roles
    assert CVDRole.COORDINATOR in config.default_case_roles


def test_actor_config_rejects_invalid_role_name() -> None:
    """ActorConfig raises ValueError for unknown role names."""
    with pytest.raises((ValueError, KeyError)):
        ActorConfig.model_validate({"default_case_roles": ["NOT_A_ROLE"]})


def test_actor_config_rejects_scalar_default_case_roles() -> None:
    """ActorConfig raises ValueError when default_case_roles is a scalar string."""
    with pytest.raises((ValueError, KeyError)):
        ActorConfig.model_validate({"default_case_roles": "coordinator"})


def test_actor_config_serializes_roles_as_names() -> None:
    """ActorConfig serializes default_case_roles as role value strings."""
    config = ActorConfig(default_case_roles=[CVDRole.VENDOR])
    data = config.model_dump()
    assert data["default_case_roles"] == ["vendor"]


def test_actor_config_roundtrip() -> None:
    """ActorConfig round-trips through model_dump / model_validate."""
    config = ActorConfig(
        default_case_roles=[CVDRole.COORDINATOR, CVDRole.VENDOR]
    )
    data = config.model_dump()
    restored = ActorConfig.model_validate(data)
    assert restored.default_case_roles == config.default_case_roles


def test_actor_config_does_not_mutate_between_uses() -> None:
    """Shared ActorConfig instances do not leak mutations between uses."""
    config = ActorConfig(default_case_roles=[CVDRole.VENDOR])
    roles_before = list(config.default_case_roles)
    # Simulate a second use: build effective roles list
    _ = list(dict.fromkeys([*config.default_case_roles, CVDRole.CASE_OWNER]))
    assert config.default_case_roles == roles_before


# ============================================================================
# LocalActorConfig decoupling from ActorConfig (CFG-07-007)
# ============================================================================


def test_local_actor_config_is_plain_base_model() -> None:
    """LocalActorConfig MUST be a plain BaseModel, not a subclass of ActorConfig
    (CFG-07-007).
    """
    from pydantic import BaseModel

    from vultron.demo.seed_config import LocalActorConfig

    assert issubclass(LocalActorConfig, BaseModel)
    assert not issubclass(LocalActorConfig, ActorConfig)


def test_local_actor_config_has_no_policy_fields() -> None:
    """LocalActorConfig must NOT have auto_create_case or default_case_roles
    (CFG-07-007).
    """
    from vultron.demo.seed_config import LocalActorConfig

    cfg = LocalActorConfig(name="Test Actor")
    assert not hasattr(cfg, "auto_create_case")
    assert not hasattr(cfg, "default_case_roles")


def test_local_actor_config_identity_fields_only() -> None:
    """LocalActorConfig carries only name, actor_type, and id_ (CFG-07-007)."""
    from vultron.demo.seed_config import LocalActorConfig

    cfg = LocalActorConfig(
        name="Coordinator",
        actor_type="Service",
        id="http://coordinator:7999/api/v2/actors/coordinator",
    )
    assert cfg.name == "Coordinator"
    assert cfg.actor_type == "Service"
    assert cfg.id_ == "http://coordinator:7999/api/v2/actors/coordinator"


# ============================================================================
# protocol_default_embargo_duration (EP-04-005, ADR-0096)
# ============================================================================


@pytest.mark.spec("EP-04-005")
def test_protocol_default_embargo_duration_defaults_to_72_hours() -> None:
    assert ActorConfig().protocol_default_embargo_duration == timedelta(
        hours=72
    )


@pytest.mark.spec("EP-04-005")
@pytest.mark.spec("EP-04-015")
@pytest.mark.parametrize(
    "value", [timedelta(hours=72), timedelta(days=4), timedelta(days=5)]
)
@pytest.mark.spec("EP-04-018")
def test_protocol_default_embargo_duration_accepts_range(
    value: timedelta,
) -> None:
    cfg = ActorConfig(protocol_default_embargo_duration=value)
    assert cfg.protocol_default_embargo_duration == value


@pytest.mark.spec("EP-04-005")
@pytest.mark.spec("EP-04-015")
@pytest.mark.parametrize(
    "value",
    [
        timedelta(hours=71, minutes=59),
        timedelta(days=5, seconds=1),
        timedelta(days=90),
        timedelta(0),
    ],
)
@pytest.mark.spec("EP-04-018")
@pytest.mark.spec("EP-04-032")
def test_protocol_default_embargo_duration_refuses_out_of_range(
    value: timedelta,
) -> None:
    with pytest.raises(ValidationError, match="EP-04-018"):
        ActorConfig(protocol_default_embargo_duration=value)


@pytest.mark.spec("EP-04-015")
def test_load_actor_config_reads_protocol_default_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "VULTRON_ACTOR__PROTOCOL_DEFAULT_EMBARGO_DURATION", "P4D"
    )
    reload_config()
    cfg = load_actor_config()
    assert cfg.protocol_default_embargo_duration == timedelta(days=4)


# ============================================================================
# load_actor_config() (CFG-07-005)
# ============================================================================


def test_load_actor_config_returns_actor_config() -> None:
    """load_actor_config() MUST return an ActorConfig instance (CFG-07-005)."""
    cfg = load_actor_config()
    assert isinstance(cfg, ActorConfig)


def test_load_actor_config_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """load_actor_config() returns defaults when no env vars or file set."""
    monkeypatch.delenv("VULTRON_CONFIG", raising=False)
    monkeypatch.delenv("VULTRON_ACTOR__AUTO_CREATE_CASE", raising=False)
    monkeypatch.delenv("VULTRON_ACTOR__DEFAULT_CASE_ROLES", raising=False)
    monkeypatch.delenv("VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL", raising=False)
    reload_config()
    cfg = load_actor_config()
    assert cfg.auto_create_case is True
    assert cfg.default_case_roles == []
    assert cfg.case_actor_service_url is None


def test_load_actor_config_reads_case_actor_service_url_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """load_actor_config() reads VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL env var (CP-08-001)."""
    monkeypatch.delenv("VULTRON_CONFIG", raising=False)
    monkeypatch.setenv(
        "VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL",
        "http://case-actor:7999/api/v2",
    )
    reload_config()
    cfg = load_actor_config()
    assert cfg.case_actor_service_url is not None
    assert "case-actor" in str(cfg.case_actor_service_url)


def test_load_actor_config_reads_auto_create_case_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """load_actor_config() reads VULTRON_ACTOR__AUTO_CREATE_CASE env var."""
    monkeypatch.delenv("VULTRON_CONFIG", raising=False)
    monkeypatch.setenv("VULTRON_ACTOR__AUTO_CREATE_CASE", "false")
    monkeypatch.delenv("VULTRON_ACTOR__DEFAULT_CASE_ROLES", raising=False)
    reload_config()
    cfg = load_actor_config()
    assert cfg.auto_create_case is False


def test_load_actor_config_reads_default_case_roles_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """load_actor_config() reads VULTRON_ACTOR__DEFAULT_CASE_ROLES env var."""
    monkeypatch.delenv("VULTRON_CONFIG", raising=False)
    monkeypatch.delenv("VULTRON_ACTOR__AUTO_CREATE_CASE", raising=False)
    monkeypatch.setenv("VULTRON_ACTOR__DEFAULT_CASE_ROLES", '["coordinator"]')
    reload_config()
    cfg = load_actor_config()
    assert CVDRole.COORDINATOR in cfg.default_case_roles


def test_load_actor_config_reads_policy_from_vultron_config_yaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """load_actor_config() reads actor policy from the VULTRON_CONFIG YAML."""
    config_file = tmp_path / "config.yaml"
    data = {
        "actor": {
            "auto_create_case": False,
            "default_case_roles": ["coordinator"],
        }
    }
    config_file.write_text(yaml.dump(data))
    monkeypatch.setenv("VULTRON_CONFIG", str(config_file))
    monkeypatch.delenv("VULTRON_ACTOR__AUTO_CREATE_CASE", raising=False)
    monkeypatch.delenv("VULTRON_ACTOR__DEFAULT_CASE_ROLES", raising=False)
    reload_config()
    cfg = load_actor_config()
    assert cfg.auto_create_case is False
    assert CVDRole.COORDINATOR in cfg.default_case_roles


def test_load_actor_config_exported_from_config_package() -> None:
    """load_actor_config MUST be importable from vultron.config (CFG-07-005)."""
    from vultron.config import load_actor_config as lac

    assert callable(lac)
