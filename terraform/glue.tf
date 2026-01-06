# ===================================================================
# 1. BANCO DE DADOS NO GLUE CATALOG
# ===================================================================
resource "aws_glue_catalog_database" "jira_database" {
  name        = "${local.name_prefix}-database"
  description = "Database for JIRA extracted data"
}

# ===================================================================
# 2. IAM ROLES E POLICIES
# ===================================================================

# --- Role para o Crawler do Glue ---
resource "aws_iam_role" "glue_crawler_role" {
  name = "${local.name_prefix}-glue-crawler-role"
  tags = local.common_tags

  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "glue.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "glue_crawler_service_role" {
  role       = aws_iam_role.glue_crawler_role.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSGlueServiceRole"
}

resource "aws_iam_role_policy" "glue_crawler_s3_policy" {
  name = "${local.name_prefix}-glue-crawler-s3-policy"
  role = aws_iam_role.glue_crawler_role.id

  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["s3:GetObject", "s3:ListBucket"]
      Resource = [
        aws_s3_bucket.data_bucket.arn,
        "${aws_s3_bucket.data_bucket.arn}/*"
      ]
    }]
  })
}

# --- Role para o Job ETL do Glue ---
resource "aws_iam_role" "glue_etl_role" {
  name = "${local.name_prefix}-glue-etl-role"
  tags = local.common_tags

  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "glue.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "glue_etl_policy" {
  name = "${local.name_prefix}-glue-etl-policy"
  role = aws_iam_role.glue_etl_role.id

  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [
      # Permissões para o S3 (leitura dos dados brutos, escrita dos processados)
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket"]
        Resource = [
          aws_s3_bucket.data_bucket.arn,
          "${aws_s3_bucket.data_bucket.arn}/*"
        ]
      },
      # Permissões para o Glue Data Catalog (ler tabelas, criar/atualizar tabelas)
      {
        Effect = "Allow"
        Action = [
          "glue:GetDatabase",
          "glue:GetTables",
          "glue:GetTable",
          "glue:CreateTable",
          "glue:UpdateTable",
          "glue:DeleteTable",
          "glue:GetPartitions",
          "glue:CreatePartition",
          "glue:UpdatePartition"
        ]
        Resource = [
          "arn:aws:glue:${var.aws_region}:${data.aws_caller_identity.current.account_id}:catalog",
          "arn:aws:glue:${var.aws_region}:${data.aws_caller_identity.current.account_id}:database/${aws_glue_catalog_database.jira_database.name}",
          "arn:aws:glue:${var.aws_region}:${data.aws_caller_identity.current.account_id}:table/${aws_glue_catalog_database.jira_database.name}/*"
        ]
      }
    ]
  })
}

# ===================================================================
# 3. UPLOAD DO SCRIPT ETL PARA O S3
# ===================================================================
resource "aws_s3_object" "etl_script" {
  bucket = aws_s3_bucket.data_bucket.id
  key    = "scripts/jira_etl_job.py"
  source = "${path.module}/src/etl_jobs/jira_etl_job.py" # Verifique se o caminho está correto
  etag   = filemd5("${path.module}/src/etl_jobs/jira_etl_job.py")
}

# ===================================================================
# 4. CRAWLER
# Crawler unificado que aponta para os caminhos antigos (sem partição de time).
# ===================================================================
resource "aws_glue_crawler" "jira_unified_crawler" {
  name          = "${local.name_prefix}-unified-crawler"
  database_name = aws_glue_catalog_database.jira_database.name
  role          = aws_iam_role.glue_crawler_role.arn

  s3_target {
    path = "s3://${aws_s3_bucket.data_bucket.id}/reports/issues/"
  }
  s3_target {
    path = "s3://${aws_s3_bucket.data_bucket.id}/reports/issues_completed/"
  }
  s3_target {
    path = "s3://${aws_s3_bucket.data_bucket.id}/reports/epics/"
  }

  configuration = jsonencode({
    Version       = 1.0
    CrawlerOutput = { Partitions = { AddOrUpdateBehavior = "InheritFromTable" } }
    Grouping      = { TableGroupingPolicy = "CombineCompatibleSchemas" }
  })

  tags = local.common_tags
}

# ===================================================================
# 5. JOB ETL
# ===================================================================
resource "aws_glue_job" "jira_data_processor" {
  name                = "${local.name_prefix}-etl-job"
  role_arn            = aws_iam_role.glue_etl_role.arn
  glue_version        = "4.0"
  worker_type         = "G.1X"
  number_of_workers   = 2
  timeout             = 60

  command {
    script_location = "s3://${aws_s3_bucket.data_bucket.id}/${aws_s3_object.etl_script.key}"
    python_version  = "3"
  }

  execution_property {
    max_concurrent_runs = 3
  }

  default_arguments = {
    "--job-bookmark-option"   = "job-bookmark-disable"
    "--enable-metrics"        = "true"
    "--DATABASE_NAME"         = aws_glue_catalog_database.jira_database.name
    "--DATA_BUCKET"           = aws_s3_bucket.data_bucket.id
    "--TEAMS_CONFIG_S3_KEY"   = var.teams_config_file # Verifique se esta variável existe
  }

  depends_on = [aws_s3_object.etl_script]
  tags       = local.common_tags
}

# ===================================================================
# 6. WORKFLOW E TRIGGERS
# ===================================================================
resource "aws_glue_workflow" "jira_data_pipeline" {
  name = "${local.name_prefix}-pipeline"
  tags = local.common_tags
}

# Gatilho de partida: Inicia o crawler quando o workflow é executado.
resource "aws_glue_trigger" "start_pipeline_trigger" {
  name          = "${local.name_prefix}-start-pipeline-trigger"
  type          = "ON_DEMAND"
  workflow_name = aws_glue_workflow.jira_data_pipeline.name
  enabled       = true
  actions {
    crawler_name = aws_glue_crawler.jira_unified_crawler.name
  }
}

# Três gatilhos separados para contornar limitações da API e garantir o paralelismo.
resource "aws_glue_trigger" "issues_etl_trigger" {
  name          = "${local.name_prefix}-issues-etl-trigger"
  type          = "CONDITIONAL"
  workflow_name = aws_glue_workflow.jira_data_pipeline.name
  enabled       = true
  predicate {
    conditions {
      crawler_name = aws_glue_crawler.jira_unified_crawler.name
      crawl_state  = "SUCCEEDED"
    }
  }
  actions {
    job_name  = aws_glue_job.jira_data_processor.name
    arguments = { "--TABLE_NAME" = "issues" }
  }
}

resource "aws_glue_trigger" "issues_completed_etl_trigger" {
  name          = "${local.name_prefix}-issues-completed-etl-trigger"
  type          = "CONDITIONAL"
  workflow_name = aws_glue_workflow.jira_data_pipeline.name
  enabled       = true
  predicate {
    conditions {
      crawler_name = aws_glue_crawler.jira_unified_crawler.name
      crawl_state  = "SUCCEEDED"
    }
  }
  actions {
    job_name  = aws_glue_job.jira_data_processor.name
    arguments = { "--TABLE_NAME" = "issues_completed" }
  }
}

resource "aws_glue_trigger" "epics_etl_trigger" {
  name          = "${local.name_prefix}-epics-etl-trigger"
  type          = "CONDITIONAL"
  workflow_name = aws_glue_workflow.jira_data_pipeline.name
  enabled       = true
  predicate {
    conditions {
      crawler_name = aws_glue_crawler.jira_unified_crawler.name
      crawl_state  = "SUCCEEDED"
    }
  }
  actions {
    job_name  = aws_glue_job.jira_data_processor.name
    arguments = { "--TABLE_NAME" = "epics" }
  }
}

# ===================================================================
# DEPENDÊNCIAS AUXILIARES
# ===================================================================
data "aws_caller_identity" "current" {}

# Assumindo que você tem um aws_s3_bucket.data_bucket definido em outro lugar.
# Se não tiver, você precisará definir o recurso do bucket de dados aqui.
# Exemplo:
# resource "aws_s3_bucket" "data_bucket" {
#   bucket = "${local.name_prefix}-data-bucket"
# }