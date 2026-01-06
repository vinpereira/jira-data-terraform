import sys
import boto3
import yaml
import time
from awsglue.transforms import *
from awsglue.utils import getResolvedOptions
from awsglue.context import GlueContext
from pyspark.context import SparkContext
from awsglue.job import Job

# Initialize
sc = SparkContext()
glueContext = GlueContext(sc)
spark = glueContext.spark_session
job = Job(glueContext)

# Logger
logger = glueContext.get_logger()

def wait_for_table(database_name, table_name, max_retries = 5, delay_seconds = 15):
    glue_client = boto3.client('glue')
    for attempt in range(max_retries):
        try:
            logger.info(f"Tentative {attempt + 1}/{max_retries}: Verifying if table '{database_name}.{table_name} exists...'")
            glue_client.get_table(DatabaseName=database_name, Name=table_name)
            logger.info('Success! Table found.')

            return True
        except glue_client.exceptions.EntityNotFoundException:
            logger.error(f'Table not found yet. Waiting {delay_seconds} seconds to try again...')
            time.sleep(delay_seconds)
    raise Exception(f"CRITICAL ERROR: table '{database_name}.{table_name} not found after {max_retries} attempts.'")

def load_teams_config(s3_client: str, bucket_name: str, config_key: str) -> dict:
    try:
        response = s3_client.get_object(Bucket=bucket_name, Key=config_key)
        yaml_content = response['Body'].read().decode('utf-8')
        config_data = yaml.safe_load(yaml_content)
        logger.info(f"Loaded teams config with {len(config_data.get('Teams', {}))} teams.")
        
        return config_data
    except Exception as e:
        logger.error(f"Error loading teams configuration: {str(e)}")
        return {}

def get_date_columns_from_config(teams_config):
    date_columns = set()
    for team_config in teams_config.get('Teams', {}).values():
        extraction_levels = team_config.get('Extraction Levels', {})
        for level_config in extraction_levels.values():
            workflow = level_config.get('Workflow', {})
            for analysis_status in workflow.keys():
                safe_status = analysis_status.lower().replace(' ', '_').replace('(', '').replace(')', '')
                date_columns.add(safe_status)
    
    date_columns.update(['due_date'])
    date_columns.discard('')
    
    logger.info(f'Date columns identified: {list(date_columns)}')
    return list(date_columns)

def get_numeric_columns_from_config(teams_config):
    numeric_columns = set()
    
    base_numerics_fields = [
        'lead_time', 'cycle_time', 'work_time', 'queue_time',
        'total_rework_days', 'remaining_items', 'story_points'
    ]
    numeric_columns.update(base_numerics_fields)
    
    for team_config in teams_config.get('Teams', {}).values():
        extraction_levels = team_config.get('Extraction Levels', {})
        
        for level_config in extraction_levels.values():
            workflow = level_config.get('Workflow', {})
            for analysis_status in workflow.keys():
                safe_field = analysis_status.lower().replace(' ', '_').replace('(', '').replace(')', '')
                numeric_columns.add(f"{safe_field}_duration")
    
    numeric_columns.discard('')

    logger.info(f'Numeric columns identified: {list(numeric_columns)}')
    
    return list(numeric_columns)

def get_all_tables(glue_client, database_name):
    try:
        paginator = glue_client.get_paginator('get_tables')
        pages = paginator.paginate(DatabaseName=database_name)
        tables = []
        for page in pages:
            tables.extend(page.get('TableList', []))
        
        return tables
    except Exception as e:
        logger.error(f"Error retrieving tables from Glue Data Catalog: {str(e)}")
        return []

def classify_columns(table_columns, date_patterns, numeric_patterns):
    conversions = {'date': [], 'numeric': [], 'string': []}
    
    for col in table_columns:
        col_lower = col.lower()
        
        if any(pattern.lower() in col_lower for pattern in date_patterns):
            conversions['date'].append(col)
        elif any(pattern.lower() in col_lower for pattern in numeric_patterns):
            conversions['numeric'].append(col)
        else:
            conversions['string'].append(col)
    
    return conversions

def process_and_write_table_with_dynamic_frames(glueContext, database_name, table_name, conversions, data_bucket):
    typed_table_name = f"{table_name}_typed"
    logger.info(f"Starting processing for {table_name} -> {typed_table_name}")

    # 1. Read data using Glue Catalog, which avoids "table not found" errors
    source_dyf = glueContext.create_dynamic_frame.from_catalog(
        database=database_name,
        table_name=table_name,
        transformation_ctx="source_dyf"
    )

    if source_dyf.count() == 0:
        logger.warn(f"Source table {table_name} is empty. Skipping.")
        return None

    # 2. Filter out rows with empty or null id
    filtered_dyf = Filter.apply(
        frame=source_dyf,
        f=lambda x: x["id"] is not None and x["id"] != ""
    )

    filtered_schema = filtered_dyf.schema()

    # 3. Handle partition key renaming (partition_0 -> project) if it exists
    if "partition_0" in [field.name for field in filtered_schema]:
        logger.info("Renaming partition_0 to project")
        renamed_dyf = RenameField.apply(
            frame=filtered_dyf,
            old_name="partition_0",
            new_name="project"
        )
    else:
        renamed_dyf = filtered_dyf

    # 4. Create the mapping for type casting
    # Format: (old_name, old_type, new_name, new_type)
    mappings = []

    renamed_schema = renamed_dyf.schema()
    current_schema_names = [field.name for field in renamed_schema]
    
    # Ensure 'project' is handled correctly if it exists as a column
    if 'project' in [f.name for f in renamed_dyf.schema()]:
        if 'project' in conversions['string']:
            conversions['string'].remove('project') # Avoid duplication
        mappings.append(("project", "string", "project", "string"))

    for col in conversions['string']:
        if col in current_schema_names:
            mappings.append((col, "string", col, "string"))
    for col in conversions['date']:
        if col in current_schema_names:
            mappings.append((col, "string", col, "date"))
    for col in conversions['numeric']:
        if col in current_schema_names:
            mappings.append((col, "string", col, "double"))
        
    # 5. Apply the type casting using ApplyMapping transform
    # This is much cleaner and more robust than building a SQL string.
    # It automatically handles casting empty strings ('') to null for date/numeric types.
    mapped_dyf = ApplyMapping.apply(
        frame=renamed_dyf,
        mappings=mappings,
        transformation_ctx="mapped_dyf"
    )
    
    # 6. Write the transformed data to a new S3 location in Parquet format
    output_path = f"s3://{data_bucket}/typed-tables/{table_name}/" # Use original table name for folder

    mapped_columns_names = [field.name for field in mapped_dyf.schema()]
    partition_keys = ['project'] if 'project' in mapped_columns_names else []
    
    dyf_to_save_on_s3 = glueContext.getSink(
        path=output_path,
        connection_type="s3",
        updateBahavior="UPDATE_IN_DATABASE",
        partitionKeys=partition_keys,
        enableUpdateCatalog=True,
        transformation_ctx="dyf_to_save_on_s3"
    )

    dyf_to_save_on_s3.setCatalogInfo(
        catalogDatabase=database_name,
        catalogTableName=typed_table_name
    )

    dyf_to_save_on_s3.setFormat('glueparquet', compression='snappy')
    dyf_to_save_on_s3.writeFrame(mapped_dyf)

    return typed_table_name

def main():
    logger.info("Starting Jira ETL Job (Refactored with DynamicFrames)")

    # Get job parameters
    required_params = [
        'JOB_NAME', 
        'DATA_BUCKET', 
        'DATABASE_NAME', 
        'TEAMS_CONFIG_S3_KEY'
    ]
    try:
        args = getResolvedOptions(sys.argv, required_params + ['TABLE_NAME'])
        table_type = args.get('TABLE_NAME')
    except:
        args = getResolvedOptions(sys.argv, required_params)
        table_type = None
    
    job.init(args['JOB_NAME'], args)

    data_bucket = args['DATA_BUCKET']
    database_name = args['DATABASE_NAME']
    teams_config_s3_key = args['TEAMS_CONFIG_S3_KEY']

    logger.info(f'Database: {database_name}')
    if table_type:
        logger.info(f'Target table prefix: {table_type}')
        wait_for_table(database_name, table_type)
    else:
        logger.info('Processing ALL tables in the database (manual run)')
    
    glue_client = boto3.client('glue')
    s3_client = boto3.client('s3')

    try:
        teams_config = load_teams_config(s3_client, data_bucket, teams_config_s3_key)
        date_patterns = get_date_columns_from_config(teams_config)
        numeric_patterns = get_numeric_columns_from_config(teams_config)
        tables = get_all_tables(glue_client, database_name)

        tables_to_process = []
        if table_type:
            # TARGETED RUN
            for table in tables:
                table_name = table['Name']
                if '_typed' in table_name: continue
                if (table_type == 'issues' and 'issues' in table_name and 'issues_completed' not in table_name) or \
                   (table_type == 'issues_completed' and 'issues_completed' in table_name) or \
                   (table_type == 'epics' and 'epics' in table_name):
                    tables_to_process.append(table)
                    logger.info(f'Found specific table to process: {table_name}')
                    break
        else:
            # MANUAL RUN
            tables_to_process = [table for table in tables if '_typed' not in table['Name']]
            logger.info(f'Processing ALL {len(tables_to_process)} unprocessed tables')

        if not tables_to_process:
            logger.warn("No tables found to process.")
            job.commit()
            return
        
        tables_created = 0
        for table in tables_to_process:
            table_name = table['Name']
            try:
                columns = [col['Name'] for col in table['StorageDescriptor']['Columns']]
                partitions = [part['Name'] for part in table.get('PartitionKeys', [])]
                conversions = classify_columns(columns + partitions, date_patterns, numeric_patterns)
                
                typed_table_name = process_and_write_table_with_dynamic_frames(glueContext, database_name, table_name, conversions, data_bucket)
                if typed_table_name:
                    logger.info(f'Successfully created: {typed_table_name}')
                    tables_created += 1
            except Exception as e:
                logger.error(f'Failed to process table: {table_name} - {str(e)}')
        
        logger.info(f'Job completed. {tables_created} typed tables were created/updated.')
        job.commit()
    
    except Exception as e:
        logger.error(f'Job failed with a critical error: {str(e)}')
        raise

if __name__ == "__main__":
    main()