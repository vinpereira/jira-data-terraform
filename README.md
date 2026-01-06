# Jira Data Pipeline
## Purpose
This project sets up an automated data pipeline to extract, process, and analyze Jira data. It uses various AWS services orchestrated by Terraform to reate a scalable and maintainable infrastructure.

## Architecture
The pipeline consists of the following AWS components:
1. **S3 Buckets:** Store raw and processed Jira data.
2. **Lambda Functions:**
    - Extractor: Fetches data from Jira API
    - Metrics Calculator: Processes the raw data
    - CSV Formatter: Formats the processed data into different CSVs, one for each purpose
3. **Step Function:** Orchestrates the Lambda functions in sequence.
4. **EventBridge:** Schedules the regular execution of the pipeline.
5. **SNS Topic:** Handles error notifications.
6. **Secrets Manager:** Securely stores Jira API credentials.

## How to Use
### Prerequisites
- AWS CLI configured with appropriate permissions
- Terraform installed (version 1.9.5 or later)
- Jira API credentials

### Setup
1.  Clone this repository

    `git clone [repository-url]`

    `cd jira-data-terraform`

2. Initialize Terraform

    `terraform init`

3. Create the `terraform.tfvars` file with your specific values

4. Review the planned changes

    `terraform plan`

5. Apply the Terraform configuration

    `terraform apply`

6. Confirm the changes when prompted

### Accessing Data
Once the pipeline is running, you can access the processed CSV files in the consumption S3 bucket using your preferred method (AWS Console, AWS CLI, or directly through your IDE).

### Maintenance
To update or modify the infrastructure
1. Make changes to the relevant Terraform files
2. Run `terraform plan` to review changes
3. Apply changes with `terraform apply`

### Notes
- Ensure you have necessary permissions in your AWS account before running Terraform
- Regularly review and update the Jira API credentials in Secrets Manager
- Monitor the SNS topic for any error notifications from the pipeline
