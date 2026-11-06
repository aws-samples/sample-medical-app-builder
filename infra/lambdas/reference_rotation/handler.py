"""
After RDS rotates the reference database's master password, start a fresh deployment of the HAPI service.

RDS manages the master user password of the reference database (ManageMasterUserPassword): it generates it, keeps it in
Secrets Manager and rotates it on its own schedule, so no long-lived database password exists anywhere. The HAPI task
reads the secret once, when ECS starts it, and keeps a connection pool; after a rotation its pooled connections keep
working but a new one would fail with the old password. Secrets Manager publishes a `Secret Label Updated` event on the
default bus when the AWSCURRENT label moves to the new version — the active password changed; the stack's rule matches
it for this secret alone, and this function answers by forcing a new deployment of the service, so the next task starts
with the new password. One task at a time, so the reference server is briefly unavailable — it holds the synthetic
record only.
"""

from __future__ import annotations

import json
import os

import boto3

ecs = boto3.client("ecs")
CLUSTER = os.environ["CLUSTER"]
SERVICE = os.environ["SERVICE"]
SECRET_ARN = os.environ["SECRET_ARN"]


def lambda_handler(event: dict, context: object) -> dict:
    resources = [str(r) for r in (event.get("resources") or [])]
    if resources and SECRET_ARN not in resources:  # the rule already filters on the ARN; this is the belt to its braces
        print(json.dumps({"restarted": False, "reason": "another secret", "resources": resources}))
        return {"restarted": False}
    response = ecs.update_service(cluster=CLUSTER, service=SERVICE, forceNewDeployment=True)
    deployment = next((d["id"] for d in response["service"].get("deployments", []) if d.get("status") == "PRIMARY"), None)
    print(json.dumps({"restarted": True, "service": SERVICE, "deployment": deployment, "version": (event.get("detail") or {}).get("versionId")}))
    return {"restarted": True, "deployment": deployment}
