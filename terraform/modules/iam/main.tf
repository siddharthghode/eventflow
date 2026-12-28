# Least-privilege IRSA roles for EventFlow workloads and cluster add-ons.
# Zero long-lived IAM access keys are created anywhere in this module.

data "aws_caller_identity" "current" {}

locals {
  irsa_subjects = {
    backend             = "system:serviceaccount:${var.app_namespace}:eventflow-backend"
    notification_worker = "system:serviceaccount:${var.app_namespace}:eventflow-notification-worker"
    outbox_relay        = "system:serviceaccount:${var.app_namespace}:eventflow-outbox-relay"
    alb_controller      = "system:serviceaccount:kube-system:aws-load-balancer-controller"
    ebs_csi             = "system:serviceaccount:kube-system:ebs-csi-controller-sa"
    external_secrets    = "system:serviceaccount:external-secrets:external-secrets"
  }
}

data "aws_iam_policy_document" "irsa_trust" {
  for_each = local.irsa_subjects

  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [var.oidc_provider_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${var.oidc_issuer_url}:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "${var.oidc_issuer_url}:sub"
      values   = [each.value]
    }
  }
}

# 1. EventFlow Backend (NO SES send permission)
resource "aws_iam_role" "backend" {
  name               = "${var.name_prefix}-backend-irsa"
  assume_role_policy = data.aws_iam_policy_document.irsa_trust["backend"].json
  tags               = var.tags
}

data "aws_iam_policy_document" "backend_s3" {
  count = var.app_s3_bucket_arn != "" ? 1 : 0

  statement {
    sid       = "ListAppBucket"
    effect    = "Allow"
    actions   = ["s3:ListBucket"]
    resources = [var.app_s3_bucket_arn]
  }

  statement {
    sid       = "AppBucketObjects"
    effect    = "Allow"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${var.app_s3_bucket_arn}/*"]
  }
}

resource "aws_iam_role_policy" "backend_s3" {
  count = var.app_s3_bucket_arn != "" ? 1 : 0

  name   = "${var.name_prefix}-backend-s3"
  role   = aws_iam_role.backend.id
  policy = data.aws_iam_policy_document.backend_s3[0].json
}

# 2. Notification Worker (ONLY workload allowed to send email via Amazon SES)
resource "aws_iam_role" "notification_worker" {
  name               = "${var.name_prefix}-notification-worker-irsa"
  assume_role_policy = data.aws_iam_policy_document.irsa_trust["notification_worker"].json
  tags               = var.tags
}

data "aws_iam_policy_document" "worker_ses" {
  statement {
    sid     = "AllowSesSendOnly"
    effect  = "Allow"
    actions = ["ses:SendEmail", "ses:SendRawEmail"]
    resources = [
      var.ses_from_identity_arn != "" ? var.ses_from_identity_arn : "arn:aws:ses:${var.aws_region}:${data.aws_caller_identity.current.account_id}:identity/*"
    ]
  }
}

resource "aws_iam_role_policy" "worker_ses" {
  name   = "${var.name_prefix}-worker-ses"
  role   = aws_iam_role.notification_worker.id
  policy = data.aws_iam_policy_document.worker_ses.json
}

data "aws_iam_policy_document" "worker_msk" {
  count = var.msk_cluster_arn != "" ? 1 : 0

  statement {
    sid    = "MskConsume"
    effect = "Allow"
    actions = [
      "kafka-cluster:Connect",
      "kafka-cluster:DescribeCluster",
      "kafka-cluster:DescribeTopic",
      "kafka-cluster:ReadData",
      "kafka-cluster:DescribeGroup",
      "kafka-cluster:AlterGroup",
    ]
    resources = [var.msk_cluster_arn]
  }
}

resource "aws_iam_role_policy" "worker_msk" {
  count = var.msk_cluster_arn != "" ? 1 : 0

  name   = "${var.name_prefix}-worker-msk"
  role   = aws_iam_role.notification_worker.id
  policy = data.aws_iam_policy_document.worker_msk[0].json
}

# 3. Outbox Relay (optional MSK IAM produce permissions when MSK is enabled)
resource "aws_iam_role" "outbox_relay" {
  name               = "${var.name_prefix}-outbox-relay-irsa"
  assume_role_policy = data.aws_iam_policy_document.irsa_trust["outbox_relay"].json
  tags               = var.tags
}

data "aws_iam_policy_document" "relay_msk" {
  count = var.msk_cluster_arn != "" ? 1 : 0

  statement {
    sid    = "MskProduce"
    effect = "Allow"
    actions = [
      "kafka-cluster:Connect",
      "kafka-cluster:DescribeCluster",
      "kafka-cluster:DescribeTopic",
      "kafka-cluster:WriteData",
    ]
    resources = [var.msk_cluster_arn]
  }
}

resource "aws_iam_role_policy" "relay_msk" {
  count = var.msk_cluster_arn != "" ? 1 : 0

  name   = "${var.name_prefix}-relay-msk"
  role   = aws_iam_role.outbox_relay.id
  policy = data.aws_iam_policy_document.relay_msk[0].json
}

# 4. AWS Load Balancer Controller (minimal core permissions; replace with official versioned policy in Phase 14)
resource "aws_iam_role" "alb_controller" {
  name               = "${var.name_prefix}-alb-controller-irsa"
  assume_role_policy = data.aws_iam_policy_document.irsa_trust["alb_controller"].json
  tags               = var.tags
}

data "aws_iam_policy_document" "alb_controller" {
  statement {
    sid    = "AlbReadDescribe"
    effect = "Allow"
    actions = [
      "ec2:DescribeAccountAttributes",
      "ec2:DescribeAddresses",
      "ec2:DescribeAvailabilityZones",
      "ec2:DescribeInternetGateways",
      "ec2:DescribeSecurityGroups",
      "ec2:DescribeSubnets",
      "ec2:DescribeVpcs",
      "elasticloadbalancing:DescribeLoadBalancers",
      "elasticloadbalancing:DescribeListeners",
      "elasticloadbalancing:DescribeTargetGroups",
      "elasticloadbalancing:DescribeTargetHealth",
    ]
    resources = ["*"]
  }

  statement {
    sid    = "AlbManageResources"
    effect = "Allow"
    actions = [
      "elasticloadbalancing:CreateLoadBalancer",
      "elasticloadbalancing:CreateListener",
      "elasticloadbalancing:CreateTargetGroup",
      "elasticloadbalancing:ModifyLoadBalancerAttributes",
      "elasticloadbalancing:ModifyTargetGroupAttributes",
      "elasticloadbalancing:RegisterTargets",
      "elasticloadbalancing:DeregisterTargets",
      "elasticloadbalancing:DeleteLoadBalancer",
      "elasticloadbalancing:DeleteListener",
      "elasticloadbalancing:DeleteTargetGroup",
    ]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:RequestedRegion"
      values   = [var.aws_region]
    }
  }
}

resource "aws_iam_role_policy" "alb_controller" {
  name   = "${var.name_prefix}-alb-controller"
  role   = aws_iam_role.alb_controller.id
  policy = data.aws_iam_policy_document.alb_controller.json
}

# 5. EBS CSI Driver
resource "aws_iam_role" "ebs_csi" {
  name               = "${var.name_prefix}-ebs-csi-irsa"
  assume_role_policy = data.aws_iam_policy_document.irsa_trust["ebs_csi"].json
  tags               = var.tags
}

resource "aws_iam_role_policy_attachment" "ebs_csi" {
  role       = aws_iam_role.ebs_csi.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonEBSCSIDriverPolicy"
}

# 6. External Secrets Operator (read-only scoped to EventFlow secrets for Phase 14)
resource "aws_iam_role" "external_secrets" {
  name               = "${var.name_prefix}-external-secrets-irsa"
  assume_role_policy = data.aws_iam_policy_document.irsa_trust["external_secrets"].json
  tags               = var.tags
}

data "aws_iam_policy_document" "external_secrets" {
  count = length(var.secret_arns) > 0 ? 1 : 0

  statement {
    sid    = "ReadEventFlowSecrets"
    effect = "Allow"
    actions = [
      "secretsmanager:GetSecretValue",
      "secretsmanager:DescribeSecret",
    ]
    resources = var.secret_arns
  }
}

resource "aws_iam_role_policy" "external_secrets" {
  count = length(var.secret_arns) > 0 ? 1 : 0

  name   = "${var.name_prefix}-external-secrets"
  role   = aws_iam_role.external_secrets.id
  policy = data.aws_iam_policy_document.external_secrets[0].json
}
