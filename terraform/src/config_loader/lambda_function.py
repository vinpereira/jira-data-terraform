import os
import logging
import boto3
from typing import Dict, Any

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

try:
    import yaml
    YAML_AVAILABLE = True
    logger.info("✅ PyYAML loaded from layer")
except ImportError:
    YAML_AVAILABLE = False
    logger.warning("⚠️ PyYAML not available - using placeholder layer")
    logger.warning("⚠️ Run: python3 build_pyyaml_layer.py and terraform apply to fix this")

def lambda_handler(event, context):
    """ Load teams configuration from YAML file in S3 and prepare for Step Function Map state """
    try:
        # Check if PyYAML is available
        layer_status = os.environ.get('PYTHON_LAYER_STATUS', 'unknown')
        logger.info(f"PyYAML Layer status: {layer_status}")

        if not YAML_AVAILABLE:
            logger.error("PyYAML is not available. Cannot process YAML configuration.")
            raise Exception(
                "PyYAML dependency missing. Please:\n"
                "1. Run: python3 build_pyyaml_layer.py\n"
                "2. Run: terraform apply"
                "3. Try again."
            )

        # Get configuration file from S3
        data_bucket = os.environ.get('DATA_BUCKET')
        config_file_key = os.environ.get('TEAMS_CONFIG_S3_KEY', 'config/teams.yaml')

        if not data_bucket:
            raise Exception("DATA_BUCKET environment variable is not set.")
        
        logger.info(f"Loading teams configuration from s3://{data_bucket}/{config_file_key}")

        # Read YAML from S3
        s3_client = boto3.client('s3')

        try:
            response = s3_client.get_object(Bucket=data_bucket, Key=config_file_key)
            yaml_content = response['Body'].read().decode('utf-8')
        except Exception as e:
            logger.error(f"Failed to read YAML file from S3: {str(e)}")
            raise Exception(f"Error reading configuration file from S3: {str(e)}")
        
        # Parse YAML content
        try:
            config_data = yaml.safe_load(yaml_content)
            teams_config = config_data.get('Teams', {})
            global_analysis_config = config_data.get('global_analysis_config', {})
        except yaml.YAMLError as e:
            logger.error(f"Failed to parse YAML content: {str(e)}")
            raise Exception(f"Error parsing YAML configuration: {str(e)}")
        
        logger.info(f"Processing configuration for {len(teams_config)} teams")
        
        # Prepare teams array for Step Functions Map state
        teams = []
        
        for team_name, team_config in teams_config.items():
            if not team_config.get('Enabled', True):
                logger.info(f"Skipping disabled team: {team_name}")
                continue
                
            # Process each extraction level for this team
            extraction_levels = team_config.get('Extraction Levels', {})
            
            # Add epic extraction if enabled
            if extraction_levels.get('epics', {}).get('Enabled', False):
                epic_config = extraction_levels['epics']

                # Get analysis config for epics (team-specific or global)
                analysis_config = epic_config.get('Analysis Config', {})
                if not analysis_config:
                    analysis_config = global_analysis_config.get('default_epics', {})
                    logger.info(f"Using global default epic analysis config for {team_name}")
                else:
                    logger.info(f"Using team-specific epic analysis config for {team_name}")
                
                if validate_analysis_config(analysis_config, team_name, 'epics'):
                    teams.append({
                        'team_name': team_name,
                        'project_key': team_config['Project Key'],
                        'extraction_level': 'epics',
                        'jql_filter': epic_config.get('JQL') or f"project = {team_config['Project Key']} AND issuetype = Epic AND updated >= -8w",
                        'workflow': epic_config.get('Workflow', {}),
                        'attributes': epic_config.get('Attributes', {}),
                        'feature_flags': epic_config.get('Feature Flags', {}),
                        'analysis_config': analysis_config
                    })
                    logger.info(f"Added epic extraction for team: {team_name}")
                else:
                    logger.error(f"Invalid analysis config for {team_name} epics - skipping")
                    continue
            
            # Add issue extraction if enabled
            if extraction_levels.get('issues', {}).get('Enabled', True):
                issue_config = extraction_levels['issues']

                # Get analysis config for issues (team-specific or global)
                analysis_config = issue_config.get('Analysis Config', {})
                if not analysis_config:
                    analysis_config = global_analysis_config.get('default_issues', {})
                    logger.info(f"Using global default issue analysis config for {team_name}")
                else:
                    logger.info(f"Using team-specific issue analysis config for {team_name}")
                
                if validate_analysis_config(analysis_config, team_name, 'issues'):
                    teams.append({
                        'team_name': team_name,
                        'project_key': team_config['Project Key'],
                        'extraction_level': 'issues',
                        'jql_filter': issue_config.get('JQL') or f"project = {team_config['Project Key']} AND issuetype = Epic AND updated >= -8w",
                        'workflow': issue_config.get('Workflow', {}),
                        'attributes': issue_config.get('Attributes', {}),
                        'feature_flags': issue_config.get('Feature Flags', {}),
                        'analysis_config': analysis_config
                    })
                    logger.info(f"Added issue extraction for team: {team_name}")
                else:
                    logger.error(f"Invalid analysis config for {team_name} issues - skipping")
                    continue
        
        # Validate configuration
        if not teams:
            logger.error("No teams configured for extraction")
            return {
                'teams': [],
                'total_extractions': 0,
                'config_processed_at': context.aws_request_id,
                'status': 'no_teams'
            }

        # Create result
        result = {
            'teams': teams,
            'total_extractions': len(teams),
            'config_processed_at': context.aws_request_id,
            'config_file_location': f"s3://{data_bucket}/{config_file_key}",
            'global_analysis_config': global_analysis_config,
            'status': 'success'
        }
        
        logger.info(f"Prepared {len(teams)} extraction jobs for processing")
        
        # Log summary by team
        team_summary = {}
        for team in teams:
            team_name = team['team_name']
            if team_name not in team_summary:
                team_summary[team_name] = []
            team_summary[team_name].append(team['extraction_level'])

        for team_name, levels in team_summary.items():
            logger.info(f"Team: {team_name}, Extraction Levels: {', '.join(levels)}")

        return result
        
    except Exception as e:
        logger.error(f"Error processing configuration: {str(e)}")
        raise Exception(f"Configuration processing failed: {str(e)}")

def validate_analysis_config(config: Dict[str, Any], team_name: str, level: str) -> bool:
    """ Validate the analysis configuration structure """
    if not config:
        logger.error(f"Empty analysis config for {team_name} {level}")
        return False

    required_fields = [
        'Lead Time', 'Cycle Time', 'Statuses to Analyze', 'Working Statuses', 'Waiting Statuses',
        'Resolutions', 'Issue Types', 'Percentiles'
    ]

    missing_fields = []
    for field in required_fields:
        if field not in config:
            missing_fields.append(field)
    
    if missing_fields:
        logger.warning(f"Missing fields in {team_name} {level} analysis config: {', '.join(missing_fields)}")
        return False

    # Validate Lead Time and Cycle Time structure
    for time_type in ['Lead Time', 'Cycle Time']:
        time_config = config.get(time_type, {})
        if not isinstance(time_config, dict):
            logger.error(f"{time_type} for {team_name} {level} must be a dictionary")
            return False
        if 'Start' not in time_config or 'End' not in time_config:
            logger.error(f"{time_type} for {team_name} {level} must have 'Start' and 'End' keys")
            return False
    
    # Validate lists are actually lists
    list_fields = ['Statuses to Analyze', 'Working Statuses', 'Waiting Statuses', 'Resolutions', 'Issue Types', 'Percentiles']
    for field in list_fields:
        if not isinstance(config.get(field), list):
            logger.error(f"{field} for {team_name} {level} must be a list")
            return False
    
    # Validate percentiles are numbers
    percentiles = config.get('Percentiles', [])
    if not all(isinstance(p, (int, float)) and 0 <= p <= 100 for p in percentiles):
        logger.error(f"Percentiles for {team_name} {level} must be numbers between 0 and 100")
        return False

    return True