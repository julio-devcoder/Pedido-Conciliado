#!/usr/bin/env python3
import os
import aws_cdk as cdk
from stacks.pey_connect_stack import PeyConnectStack

app = cdk.App()

stage = app.node.try_get_context("stage") or os.environ.get("STAGE", "dev")
account = os.environ.get("CDK_DEFAULT_ACCOUNT")
region = os.environ.get("CDK_DEFAULT_REGION", "us-east-2")

stack = PeyConnectStack(
    app,
    f"PeyConnect-{stage}",
    stage=stage,
    env=cdk.Environment(account=account, region=region) if account else None,
)

cdk.Tags.of(stack).add("Project", "pey-connect")
cdk.Tags.of(stack).add("Environment", stage)
cdk.Tags.of(stack).add("ManagedBy", "aws-cdk")

app.synth()
