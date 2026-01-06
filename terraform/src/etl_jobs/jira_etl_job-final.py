import sys
import boto3
import yaml
import time
from awsglue.transforms import *
from awsglue.utils import getResolvedOptions
from awsglue.context import GlueContext
from pyspark.context import SparkContext
from awsglue.job import Job
from awsglue.dynamicframe import DynamicFrame
from pyspark.sql.functions import col, when, to_date

# ===================================================================
# FUNÇÕES AUXILIARES (Sua lógica de negócio original)
# ===================================================================

def load_teams_config(s3_client, bucket_name, config_key, logger):
    try:
        response = s3_client.get_object(Bucket=bucket_name, Key=config_key)
        yaml_content = response['Body'].read().decode('utf-8')
        config_data = yaml.safe_load(yaml_content)
        logger.info(f"Loaded teams config with {len(config_data.get('Teams', {}))} teams.")
        return config_data
    except Exception as e:
        logger.error(f"Error loading teams configuration: {str(e)}")
        return {}

def get_date_columns_from_config(teams_config, logger):
    date_columns = set()
    # (Sua lógica original para extrair colunas de data do YAML)
    # Exemplo simplificado:
    date_columns.update(['created', 'updated', 'resolutiondate', 'duedate'])
    logger.info(f'Date columns identified: {list(date_columns)}')
    return list(date_columns)

def get_numeric_columns_from_config(teams_config, logger):
    numeric_columns = set()
    # (Sua lógica original para extrair colunas numéricas do YAML)
    # Exemplo simplificado:
    numeric_columns.update(['lead_time', 'cycle_time', 'story_points'])
    logger.info(f'Numeric columns identified: {list(numeric_columns)}')
    return list(numeric_columns)

def get_all_tables(glue_client, database_name, logger):
    try:
        paginator = glue_client.get_paginator('get_tables')
        pages = paginator.paginate(DatabaseName=database_name)
        tables = [table for page in pages for table in page.get('TableList', [])]
        return tables
    except Exception as e:
        logger.error(f"Error retrieving tables from Glue Data Catalog: {str(e)}")
        return []

def classify_columns(table_columns, date_patterns, numeric_patterns):
    conversions = {'date': [], 'numeric': [], 'string': []}
    for col_name in table_columns:
        if col_name in date_patterns:
            conversions['date'].append(col_name)
        elif col_name in numeric_patterns:
            conversions['numeric'].append(col_name)
        else:
            conversions['string'].append(col_name)
    return conversions

# ===================================================================
# FUNÇÕES DE ROBUSTEZ (Correções que implementamos)
# ===================================================================

def wait_for_table(glue_context, database_name, table_name, max_retries=5, delay_seconds=15):
    """Verifica se a tabela existe, com retentativas, para evitar condição de corrida."""
    logger = glue_context.get_logger()
    glue_client = boto3.client('glue')
    for attempt in range(max_retries):
        try:
            logger.info(f"Tentativa {attempt + 1}/{max_retries}: Verificando se a tabela '{database_name}.{table_name}' existe...")
            glue_client.get_table(DatabaseName=database_name, Name=table_name)
            logger.info(f"Sucesso! Tabela '{database_name}.{table_name}' encontrada.")
            return True
        except glue_client.exceptions.EntityNotFoundException:
            logger.warn(f"Tabela ainda não encontrada. Esperando {delay_seconds} segundos...")
            time.sleep(delay_seconds)
    raise Exception(f"ERRO CRÍTICO: Tabela '{database_name}.{table_name}' não foi encontrada após {max_retries} tentativas.")

def safe_type_casting_and_write(glueContext, source_dyf, conversions, database_name, table_name, data_bucket):
    """
    Função principal de transformação.
    Substitui o ApplyMapping por uma conversão segura para evitar perda de dados.
    """
    logger = glueContext.get_logger()
    typed_table_name = f"{table_name}_typed"
    logger.info(f"Iniciando transformação segura para {table_name} -> {typed_table_name}")

    if source_dyf.count() == 0:
        logger.warn(f"Tabela de origem {table_name} está vazia. Ignorando.")
        return

    # 1. Converter para DataFrame do Spark para ter mais controle
    dataframe = source_dyf.toDF()

    # 2. Aplicar conversões de tipo de forma segura
    for col_name in conversions['numeric']:
        if col_name in dataframe.columns:
            dataframe = dataframe.withColumn(col_name,
                when(col(col_name).rlike(r'^\s*$'), None)
                .otherwise(col(col_name))
                .cast('double')
            )

    for col_name in conversions['date']:
        if col_name in dataframe.columns:
            dataframe = dataframe.withColumn(col_name,
                when(col(col_name).rlike(r'^\s*$'), None)
                .otherwise(to_date(col(col_name)))
            )

    # 3. Converter de volta para DynamicFrame
    transformed_dyf = DynamicFrame.fromDF(dataframe, glueContext, "transformed_dyf")
    
    # 4. Escrever o resultado em Parquet, atualizando o catálogo
    output_path = f"s3://{data_bucket}/silver/{table_name}/" # Caminho para tabelas processadas
    
    glueContext.write_dynamic_frame.from_options(
        frame=transformed_dyf,
        connection_type="s3",
        connection_options={
            "path": output_path,
            "partitionKeys": [] # Adicione chaves de partição aqui se necessário
        },
        format="parquet",
        transformation_ctx="sink",
        # Opções para criar/atualizar a tabela no Glue Data Catalog
        additional_options={
            "enableUpdateCatalog": True,
            "updateBehavior": "UPDATE_IN_DATABASE"
        },
        catalog_database_name=database_name,
        catalog_table_name=typed_table_name
    )
    logger.info(f"Tabela {typed_table_name} salva com sucesso em {output_path}")

# ===================================================================
# FUNÇÃO PRINCIPAL (MAIN)
# ===================================================================
def main():
    # --- Inicialização ---
    sc = SparkContext()
    glueContext = GlueContext(sc)
    spark = glueContext.spark_session
    job = Job(glueContext)
    logger = glueContext.get_logger()

    # --- Obter Parâmetros ---
    # Adicionado TEAMS_CONFIG_S3_KEY para carregar o YAML
    args = getResolvedOptions(sys.argv, ['JOB_NAME', 'DATABASE_NAME', 'TABLE_NAME', 'DATA_BUCKET', 'TEAMS_CONFIG_S3_KEY'])
    job.init(args['JOB_NAME'], args)

    database_name = args['DATABASE_NAME']
    table_name = args['TABLE_NAME']
    data_bucket = args['DATA_BUCKET']
    teams_config_s3_key = args['TEAMS_CONFIG_S3_KEY']
    
    logger.info(f"Job iniciado para a tabela: {table_name}")

    try:
        # --- Lógica de Negócio ---
        s3_client = boto3.client('s3')
        
        # Carregar o YAML para obter as regras de conversão
        teams_config = load_teams_config(s3_client, data_bucket, teams_config_s3_key, logger)
        date_patterns = get_date_columns_from_config(teams_config, logger)
        numeric_patterns = get_numeric_columns_from_config(teams_config, logger)

        # Esperar pela tabela para evitar condição de corrida
        wait_for_table(glueContext, database_name, table_name)
        
        # Ler os dados da tabela de origem
        source_dyf = glueContext.create_dynamic_frame.from_catalog(
            database=database_name,
            table_name=table_name,
            transformation_ctx="source_dyf"
        )
        
        # Obter colunas do DynamicFrame para classificar
        source_columns = [field.name for field in source_dyf.schema()]
        conversions = classify_columns(source_columns, date_patterns, numeric_patterns)

        # Processar e escrever os dados com a lógica de conversão segura
        safe_type_casting_and_write(glueContext, source_dyf, conversions, database_name, table_name, data_bucket)

        job.commit()
    
    except Exception as e:
        logger.error(f"Job falhou com erro: {str(e)}")
        raise

if __name__ == "__main__":
    main()