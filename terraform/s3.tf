# S3 bucket for storing extracted data
resource "aws_s3_bucket" "data_bucket" {
  bucket = local.data_bucket_name
  force_destroy = true  # OK for dev environment; be cautious in production
  tags   = local.common_tags
}

resource "aws_s3_bucket_versioning" "data_bucket_versioning" {
  bucket = aws_s3_bucket.data_bucket.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "data_bucket_encryption" {
  bucket = aws_s3_bucket.data_bucket.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "data_bucket_lifecycle" {
  bucket = aws_s3_bucket.data_bucket.id

  rule {
    id     = "delete_old_versions"
    status = "Enabled"

    filter {
      prefix = ""
    }

    noncurrent_version_expiration {
      noncurrent_days = 30
    }
  }

  rule {
    id     = "transition_to_ia"
    status = "Enabled"

    filter {
      prefix = ""
    }

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }

    transition {
      days          = 90
      storage_class = "GLACIER"
    }
  }

  rule {
    id     = "archive_old_data"
    status = "Enabled"

    filter {
      prefix = ""
    }

    transition {
      days          = 365
      storage_class = "DEEP_ARCHIVE"
    }
  }

  # Also, remove (or comment) whis line on production environment
#   rule {
#     id = "delete_everything_on_destroy"
#     status = "Enabled"

#     filter {
#       prefix = ""
#     }

#     expiration {
#       days = 1
#     }

#     noncurrent_version_expiration {
#       noncurrent_days = 1
#     }

#     abort_incomplete_multipart_upload {
#       days_after_initiation = 1
#     }
#   }
}

# S3 bucket policy for Lambda and Glue access
resource "aws_s3_bucket_policy" "data_bucket_policy" {
  bucket = aws_s3_bucket.data_bucket.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "AllowLambdaAccess"
        Effect = "Allow"
        Principal = {
          AWS = [
            aws_iam_role.lambda_config_loader_role.arn,
            aws_iam_role.lambda_jira_extractor_role.arn,
            aws_iam_role.lambda_data_processor_role.arn
          ]
        }
        Action = [
          "s3:GetObject",
          "s3:PutObject",
          "s3:DeleteObject",
          "s3:ListBucket"
        ]
        Resource = [
          aws_s3_bucket.data_bucket.arn,
          "${aws_s3_bucket.data_bucket.arn}/*"
        ]
      },
      {
        Sid    = "AllowGlueAccess"
        Effect = "Allow"
        Principal = {
          Service = "glue.amazonaws.com"
        }
        Action = [
          "s3:GetObject",
          "s3:ListBucket"
        ]
        Resource = [
          aws_s3_bucket.data_bucket.arn,
          "${aws_s3_bucket.data_bucket.arn}/*"
        ]
      },
      # {
      #   Sid    = "AllowAthenaAccess"
      #   Effect = "Allow"
      #   Principal = {
      #     Service = "athena.amazonaws.com"
      #   }
      #   Action = [
      #     "s3:GetObject",
      #     "s3:ListBucket"
      #   ]
      #   Resource = [
      #     aws_s3_bucket.data_bucket.arn,
      #     "${aws_s3_bucket.data_bucket.arn}/*"
      #   ]
      # },
      # {
      #   Sid    = "AllowQuickSightAccess"
      #   Effect = "Allow"
      #   Principal = {
      #     Service = "quicksight.amazonaws.com"
      #   }
      #   Action = [
      #     "s3:GetObject",
      #     "s3:ListBucket"
      #   ]
      #   Resource = [
      #     aws_s3_bucket.data_bucket.arn,
      #     "${aws_s3_bucket.data_bucket.arn}/*"
      #   ]
      # }
      {
        Sid    = "AllowProcessedDataAccess"
        Effect = "Allow"
        Principal = {
          Service = ["athena.amazonaws.com", "quicksight.amazonaws.com"]
        }
        Action = [
          "s3:GetObject",
          "s3:ListBucket"
        ]
        Resource = [
          aws_s3_bucket.data_bucket.arn,
          "${aws_s3_bucket.data_bucket.arn}/processed-data/*"
        ]
      }
    ]
  })
}

resource "aws_s3_object" "teams_config" {
  bucket = aws_s3_bucket.data_bucket.id
  key    = var.teams_config_file
  source = var.teams_config_file
  etag   = filemd5(var.teams_config_file)

  tags = local.common_tags

  # Force update when a change is detected
  lifecycle {
    replace_triggered_by = [
      terraform_data.teams_config_hash
    ]
  }
}

resource "terraform_data" "teams_config_hash" {
  input = filemd5(var.teams_config_file)
}