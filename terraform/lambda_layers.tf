locals {
  pyyaml_layer_exists      = fileexists("${path.module}/lambda_layers/pyyaml_layer.zip")
  requests_layer_exists     = fileexists("${path.module}/lambda_layers/requests_layer.zip")

  empty_layer_content = base64encode("Empty layer - please create with build scripts")
}

# Data source to create empty ZIP if PyYAML layer does not exists
data "archive_file" "pyyaml_layer_placeholder" {
  count = local.pyyaml_layer_exists ? 0 : 1

  type        = "zip"
  output_path = "${path.module}/lambda_layers/pyyaml_layer.zip"

  source {
    content  = "# Placeholder layer\n# Run the script to create the layer"
    filename = "README.txt"
  }
}

# Data source to create empty ZIP if requests layer does not exists
data "archive_file" "requests_layer_placeholder" {
  count = local.requests_layer_exists ? 0 : 1

  type        = "zip"
  output_path = "${path.module}/lambda_layers/requests_layer.zip"

  source {
    content  = "# Placeholder layer\n# Run the script to create the layer"
    filename = "README.txt"
  }
}

resource "aws_lambda_layer_version" "pyyaml_layer" {
  filename                 = "${path.module}/lambda_layers/pyyaml_layer.zip"
  layer_name               = "${local.name_prefix}-pyyaml-layer"
  compatible_runtimes      = ["python3.11"]
  compatible_architectures = ["x86_64"]
  description              = local.pyyaml_layer_exists ? "PyYAML 6.0.1 layer" : "Placeholder layer - build with script"

  source_code_hash = filebase64sha256("${path.module}/lambda_layers/pyyaml_layer.zip")

  depends_on = [
    data.archive_file.pyyaml_layer_placeholder
  ]
}

resource "aws_lambda_layer_version" "requests_layer" {
  filename                 = "${path.module}/lambda_layers/requests_layer.zip"
  layer_name               = "${local.name_prefix}-requests-layer"
  compatible_runtimes      = ["python3.11"]
  compatible_architectures = ["x86_64"]
  description              = local.requests_layer_exists ? "requests and pytz layer" : "Placeholder layer - build with script"

  source_code_hash = filebase64sha256("${path.module}/lambda_layers/requests_layer.zip")

  depends_on = [
    data.archive_file.requests_layer_placeholder
  ]
}