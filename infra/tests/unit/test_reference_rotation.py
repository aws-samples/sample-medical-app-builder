"""The function behind the reference stack's rotation rule: a changed master password restarts HAPI, and nothing else does."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import boto3
import pytest
from botocore.stub import Stubber

ROOT = Path(__file__).resolve().parents[2]
SECRET = "arn:aws:secretsmanager:eu-central-1:111111111111:secret:rds!db-0f1e2d3c-abc123"


@pytest.fixture
def handler(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-central-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "x")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "y")
    monkeypatch.setenv("CLUSTER", "medapp-hsp-test-reference")
    monkeypatch.setenv("SERVICE", "medapp-hsp-test-hapi")
    monkeypatch.setenv("SECRET_ARN", SECRET)
    spec = importlib.util.spec_from_file_location("reference_rotation_handler", ROOT / "lambdas" / "reference_rotation" / "handler.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.ecs = boto3.client("ecs", region_name="eu-central-1")
    return module


def label_event(secret_arn: str, label: str = "AWSCURRENT") -> dict:
    return {"source": "aws.secretsmanager", "detail-type": "Secret Label Updated", "resources": [secret_arn], "detail": {"name": "rds!db-0f1e2d3c", "labelUpdated": label, "versionId": "v2"}}


def test_a_new_active_password_forces_a_new_deployment_of_the_hapi_service(handler):
    with Stubber(handler.ecs) as stub:
        stub.add_response(
            "update_service",
            {"service": {"serviceName": "medapp-hsp-test-hapi", "deployments": [{"id": "ecs-svc/1", "status": "PRIMARY"}, {"id": "ecs-svc/0", "status": "ACTIVE"}]}},
            {"cluster": "medapp-hsp-test-reference", "service": "medapp-hsp-test-hapi", "forceNewDeployment": True},
        )
        assert handler.lambda_handler(label_event(SECRET), None) == {"restarted": True, "deployment": "ecs-svc/1"}
        stub.assert_no_pending_responses()


def test_another_secret_s_event_restarts_nothing(handler):
    with Stubber(handler.ecs):  # no response registered: a call would fail the test
        assert handler.lambda_handler(label_event("arn:aws:secretsmanager:eu-central-1:111111111111:secret:other-xyz"), None) == {"restarted": False}
