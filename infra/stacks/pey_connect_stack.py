from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import jsii
from aws_cdk import (
    BundlingOptions,
    CfnOutput,
    Duration,
    ILocalBundling,
    RemovalPolicy,
    Stack,
    aws_apigatewayv2 as apigwv2,
    aws_apigatewayv2_integrations as integrations,
    aws_cloudfront as cloudfront,
    aws_cloudfront_origins as origins,
    aws_cloudwatch as cloudwatch,
    aws_dynamodb as dynamodb,
    aws_events as events,
    aws_events_targets as targets,
    aws_lambda as _lambda,
    aws_lambda_event_sources as lambda_sources,
    aws_logs as logs,
    aws_s3 as s3,
    aws_s3_deployment as s3deploy,
    aws_secretsmanager as secretsmanager,
    aws_sqs as sqs,
)
from constructs import Construct


@jsii.implements(ILocalBundling)
class PythonLayerLocalBundling:
    """Build Linux Python 3.12 Lambda layer directly from requirements-lambda.txt without Docker."""

    def __init__(self, requirements_file: Path) -> None:
        self.requirements_file = requirements_file

    def try_bundle(self, output_dir: str, options: Any = None) -> bool:
        target_dir = Path(output_dir) / "python"
        target_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--quiet",
            "--target",
            str(target_dir),
            "--platform",
            "manylinux2014_x86_64",
            "--implementation",
            "cp",
            "--python-version",
            "3.12",
            "--only-binary=:all:",
            "-r",
            str(self.requirements_file),
        ]
        res = subprocess.run(cmd, check=False)
        return res.returncode == 0


@jsii.implements(ILocalBundling)
class FrontendLocalBundling:
    """Build React/TypeScript SPA locally during CDK synth/deploy without Docker."""

    def __init__(self, frontend_path: Path) -> None:
        self.frontend_path = frontend_path

    def try_bundle(self, output_dir: str, options: Any = None) -> bool:
        node_modules = self.frontend_path / "node_modules"
        if not node_modules.exists():
            install_res = subprocess.run("npm ci --no-audit --no-fund", cwd=self.frontend_path, shell=True, check=False)
            if install_res.returncode != 0:
                return False
        build_res = subprocess.run("npm run build", cwd=self.frontend_path, shell=True, check=False)
        if build_res.returncode != 0:
            return False
        dist_dir = self.frontend_path / "dist"
        if not dist_dir.exists():
            return False
        shutil.copytree(dist_dir, output_dir, dirs_exist_ok=True)
        return True


class PeyConnectStack(Stack):
    """Mandatory AWS CDK stack for Pey Connect (Hackatón México 2026 Shopify Bounty)."""

    def __init__(self, scope: Construct, construct_id: str, *, stage: str = "dev", **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        is_prod = stage == "prod"
        removal_policy = RemovalPolicy.RETAIN if is_prod else RemovalPolicy.DESTROY
        backend_path = str((Path(__file__).resolve().parents[2] / "backend").resolve())

        # 1. DynamoDB single-table (on-demand, TTL, PITR in prod)
        table = dynamodb.Table(
            self,
            "PeyConnectTable",
            table_name=f"pey-connect-{stage}",
            partition_key=dynamodb.Attribute(name="PK", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="SK", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="ttl",
            point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
                point_in_time_recovery_enabled=is_prod
            ),
            removal_policy=removal_policy,
        )

        # GSI1: Query intents / outbox / exceptions by status without table scans
        table.add_global_secondary_index(
            index_name="GSI1",
            partition_key=dynamodb.Attribute(name="GSI1PK", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="GSI1SK", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # 2. Secrets Manager references (populated out-of-band; never hardcoded)
        shopify_secret = secretsmanager.Secret(
            self,
            "ShopifyCredentialsSecret",
            secret_name=f"pey-connect/{stage}/shopify",
            description="Shopify App client credentials & webhook secret for Pey Connect",
            removal_policy=removal_policy,
        )
        pey_secret = secretsmanager.Secret(
            self,
            "PeyCredentialsSecret",
            secret_name=f"pey-connect/{stage}/pey",
            description="Pey CoDi API key & Standard Webhooks secret for Pey Connect",
            removal_policy=removal_policy,
        )

        # 3. SQS + DLQ for reliable async reconciliation
        reconciliation_dlq = sqs.Queue(
            self,
            "ReconciliationDLQ",
            queue_name=f"pey-connect-reconciliation-dlq-{stage}",
            retention_period=Duration.days(14),
            encryption=sqs.QueueEncryption.SQS_MANAGED,
        )
        reconciliation_queue = sqs.Queue(
            self,
            "ReconciliationQueue",
            queue_name=f"pey-connect-reconciliation-{stage}",
            visibility_timeout=Duration.seconds(90),
            retention_period=Duration.days(4),
            encryption=sqs.QueueEncryption.SQS_MANAGED,
            dead_letter_queue=sqs.DeadLetterQueue(
                max_receive_count=5,
                queue=reconciliation_dlq,
            ),
        )

        # 4. Shared Lambda environment
        common_env = {
            "STAGE": stage,
            "TABLE_NAME": table.table_name,
            "RECONCILIATION_QUEUE_URL": reconciliation_queue.queue_url,
            "SHOPIFY_SECRET_ARN": shopify_secret.secret_arn,
            "PEY_SECRET_ARN": pey_secret.secret_arn,
            "SHOPIFY_API_VERSION": "2026-10",
            "PEY_API_BASE_URL": "https://api.pey.mx",
            "PUBLIC_PAY_ENABLED": "true",
            "DEMO_MODE": "false" if is_prod else "true",
            "POWERTOOLS_SERVICE_NAME": "pey-connect",
        }

        lambda_code = _lambda.Code.from_asset(
            backend_path,
            exclude=["tests", "tests/**", ".pytest_cache", "**/__pycache__", "*.pyc", ".venv"],
        )

        deps_layer = _lambda.LayerVersion(
            self,
            "BackendDepsLayer",
            code=_lambda.Code.from_asset(
                backend_path,
                exclude=["**", "!requirements-lambda.txt"],
                bundling=BundlingOptions(
                    image=_lambda.Runtime.PYTHON_3_12.bundling_image,
                    command=[
                        "bash",
                        "-c",
                        "pip install --no-cache-dir -r requirements-lambda.txt -t /asset-output/python",
                    ],
                    local=PythonLayerLocalBundling(Path(backend_path) / "requirements-lambda.txt"),
                ),
            ),
            compatible_runtimes=[_lambda.Runtime.PYTHON_3_12],
            description="httpx, PyJWT, standardwebhooks for Pey Connect",
        )

        # 5. API Lambda (Admin + Public Pay + Health)
        api_fn = _lambda.Function(
            self,
            "ApiHandler",
            function_name=f"pey-connect-api-{stage}",
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler="handlers.api.handler",
            code=lambda_code,
            layers=[deps_layer],
            timeout=Duration.seconds(25),
            memory_size=512,
            environment=common_env,
            log_retention=logs.RetentionDays.TWO_WEEKS,
        )

        # 6. Webhook Lambda (Pey Standard Webhooks + Shopify HMAC Webhooks)
        webhook_fn = _lambda.Function(
            self,
            "WebhookHandler",
            function_name=f"pey-connect-webhook-{stage}",
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler="handlers.webhook.handler",
            code=lambda_code,
            layers=[deps_layer],
            timeout=Duration.seconds(15),
            memory_size=512,
            environment=common_env,
            log_retention=logs.RetentionDays.TWO_WEEKS,
        )

        # 7. Reconciliation Worker Lambda (SQS consumer)
        worker_fn = _lambda.Function(
            self,
            "ReconciliationWorker",
            function_name=f"pey-connect-worker-{stage}",
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler="handlers.worker.handler",
            code=lambda_code,
            layers=[deps_layer],
            timeout=Duration.seconds(60),
            memory_size=512,
            environment=common_env,
            log_retention=logs.RetentionDays.TWO_WEEKS,
        )
        worker_fn.add_event_source(
            lambda_sources.SqsEventSource(
                reconciliation_queue,
                batch_size=5,
                report_batch_item_failures=True,
            )
        )

        # 8. Outbox Dispatcher Lambda (EventBridge every 1 min for crash recovery)
        outbox_fn = _lambda.Function(
            self,
            "OutboxDispatcher",
            function_name=f"pey-connect-outbox-{stage}",
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler="handlers.outbox.handler",
            code=lambda_code,
            layers=[deps_layer],
            timeout=Duration.seconds(30),
            memory_size=256,
            environment=common_env,
            log_retention=logs.RetentionDays.ONE_WEEK,
        )
        events.Rule(
            self,
            "OutboxScheduleRule",
            rule_name=f"pey-connect-outbox-schedule-{stage}",
            schedule=events.Schedule.rate(Duration.minutes(1)),
            targets=[targets.LambdaFunction(outbox_fn)],
        )

        # Least-privilege IAM grants
        for fn in (api_fn, webhook_fn, worker_fn, outbox_fn):
            table.grant_read_write_data(fn)

        for fn in (api_fn, webhook_fn, worker_fn):
            shopify_secret.grant_read(fn)
            pey_secret.grant_read(fn)

        reconciliation_queue.grant_send_messages(webhook_fn)
        reconciliation_queue.grant_send_messages(outbox_fn)
        reconciliation_queue.grant_send_messages(api_fn)

        # 9. API Gateway HTTP API (HTTPS only)
        http_api = apigwv2.HttpApi(
            self,
            "PeyConnectHttpApi",
            api_name=f"pey-connect-api-{stage}",
            cors_preflight=apigwv2.CorsPreflightOptions(
                allow_headers=[
                    "Authorization",
                    "Content-Type",
                    "Idempotency-Key",
                    "X-Shopify-Shop-Domain",
                ],
                allow_methods=[
                    apigwv2.CorsHttpMethod.GET,
                    apigwv2.CorsHttpMethod.POST,
                    apigwv2.CorsHttpMethod.OPTIONS,
                ],
                allow_origins=["*"],
                max_age=Duration.hours(1),
            ),
        )

        api_integration = integrations.HttpLambdaIntegration("ApiIntegration", api_fn)
        webhook_integration = integrations.HttpLambdaIntegration("WebhookIntegration", webhook_fn)

        # Explicit routes (per spec section 7)
        api_routes = [
            ("/health", [apigwv2.HttpMethod.GET]),
            ("/api/config", [apigwv2.HttpMethod.GET]),
            ("/api/orders", [apigwv2.HttpMethod.GET]),
            ("/api/orders/{id}/intents", [apigwv2.HttpMethod.POST]),
            ("/api/intents/{id}", [apigwv2.HttpMethod.GET]),
            ("/api/intents/{id}/share", [apigwv2.HttpMethod.POST]),
            ("/api/exceptions", [apigwv2.HttpMethod.GET]),
            ("/api/metrics", [apigwv2.HttpMethod.GET]),
            ("/api/public/pay/{token}", [apigwv2.HttpMethod.GET]),
            ("/api/public/pay/{token}/push", [apigwv2.HttpMethod.POST]),
            ("/api/demo/simulate-payment", [apigwv2.HttpMethod.POST]),
        ]
        for path, methods in api_routes:
            http_api.add_routes(path=path, methods=methods, integration=api_integration)

        http_api.add_routes(
            path="/webhooks/pey",
            methods=[apigwv2.HttpMethod.POST],
            integration=webhook_integration,
        )
        http_api.add_routes(
            path="/webhooks/shopify",
            methods=[apigwv2.HttpMethod.POST],
            integration=webhook_integration,
        )

        # 10. Private S3 Bucket + CloudFront OAC for Frontend SPA
        frontend_bucket = s3.Bucket(
            self,
            "FrontendBucket",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            removal_policy=removal_policy,
            auto_delete_objects=not is_prod,
        )

        distribution = cloudfront.Distribution(
            self,
            "FrontendDistribution",
            default_root_object="index.html",
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(frontend_bucket),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                cache_policy=cloudfront.CachePolicy.CACHING_OPTIMIZED,
            ),
            error_responses=[
                cloudfront.ErrorResponse(
                    http_status=403,
                    response_http_status=200,
                    response_page_path="/index.html",
                    ttl=Duration.seconds(0),
                ),
                cloudfront.ErrorResponse(
                    http_status=404,
                    response_http_status=200,
                    response_page_path="/index.html",
                    ttl=Duration.seconds(0),
                ),
            ],
        )

        # 10b. Deploy Frontend SPA + runtime config.json 100% via CDK
        frontend_path = (Path(__file__).resolve().parents[2] / "frontend").resolve()
        s3deploy.BucketDeployment(
            self,
            "FrontendDeployment",
            sources=[
                s3deploy.Source.asset(
                    str(frontend_path),
                    exclude=["node_modules", "node_modules/**", "dist", "dist/**", ".vite"],
                    bundling=BundlingOptions(
                        image=_lambda.Runtime.NODEJS_20_X.bundling_image,
                        command=[
                            "bash",
                            "-c",
                            "npm ci && npm run build && cp -r dist/* /asset-output/",
                        ],
                        local=FrontendLocalBundling(frontend_path),
                    ),
                ),
                s3deploy.Source.json_data("config.json", {"apiBaseUrl": http_api.api_endpoint}),
            ],
            destination_bucket=frontend_bucket,
            distribution=distribution,
            distribution_paths=["/*"],
            exclude=["demo-media/*"],
        )

        # 11. CloudWatch Alarms (DLQ depth + Lambda errors)
        cloudwatch.Alarm(
            self,
            "ReconciliationDLQAlarm",
            alarm_name=f"pey-connect-dlq-messages-{stage}",
            metric=reconciliation_dlq.metric_approximate_number_of_messages_visible(),
            threshold=1,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        )
        cloudwatch.Alarm(
            self,
            "WebhookErrorAlarm",
            alarm_name=f"pey-connect-webhook-errors-{stage}",
            metric=webhook_fn.metric_errors(),
            threshold=1,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        )

        # Stack outputs (sanitized — no secrets)
        CfnOutput(self, "HttpApiUrl", value=http_api.api_endpoint)
        CfnOutput(self, "FrontendUrl", value=f"https://{distribution.distribution_domain_name}")
        CfnOutput(self, "FrontendBucketName", value=frontend_bucket.bucket_name)
        CfnOutput(self, "FrontendDistributionId", value=distribution.distribution_id)
        CfnOutput(self, "TableName", value=table.table_name)
        CfnOutput(self, "ReconciliationQueueUrl", value=reconciliation_queue.queue_url)
        CfnOutput(self, "ReconciliationDLQName", value=reconciliation_dlq.queue_name)
        CfnOutput(self, "ShopifySecretArn", value=shopify_secret.secret_arn)
        CfnOutput(self, "PeySecretArn", value=pey_secret.secret_arn)
