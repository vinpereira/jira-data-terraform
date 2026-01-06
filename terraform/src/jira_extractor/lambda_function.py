import json
import boto3
import requests
from requests.auth import HTTPBasicAuth
import csv
import io
import os
import logging
from datetime import datetime
from pytz import timezone
from collections import OrderedDict

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

class Connection:
    def __init__(self, connection_config):
        self.connection_config = connection_config
        self.jira_connection = self.get_jira_connection()

    def get_jira_connection(self):
        username = self.connection_config['Username']
        api_token = self.connection_config['Password']
        domain = self.connection_config['Domain']

        logger.info('Authenticating...')
        logger.info(f'Connecting to: {domain}')

        session = requests.Session()
        session.auth = HTTPBasicAuth(username, api_token)
        session.headers.update({
            'Accept': 'application/json',
            'Content-Type': 'application/json'
        })

        try:
            response = session.get(f'{domain}/rest/api/3/myself')
            response.raise_for_status()
            user_data = response.json()
            logger.info(f"Authentication successful. Logged in as: {user_data.get('displayName')}")
        except requests.exceptions.RequestException as e:
            logger.error(f'Authentication failed: {str(e)}')
            if hasattr(e, 'response') and e.response is not None:
                logger.error(f'Response status: {e.response.status_code}')
                logger.error(f'Response body: {e.response.text}')
            raise Exception(f'Failed to connect to Jira: {str(e)}')
        
        jira = {
            'domain': domain,
            'session': session
        }

        return jira

class Query:
    def __init__(self, connection, query):
        self.jira = connection.jira_connection
        self.query = query
        self.issues = self.get_issues()
    
    def get_issues(self):
        logger.info('Getting Jira issues...')
        logger.info(f'JQL Query: {self.query}')

        all_issues = []
        max_results = 100
        next_page_token = None

        while True:
            url = f"{self.jira['domain']}/rest/api/3/search/jql"
            params = {
                'jql': self.query,
                'maxResults': max_results,
                'nextPageToken': next_page_token,
                'fields': '*all'
            }

            logger.info(f'Fetching issues from {url} with params: {params}')

            try:
                response = self.jira['session'].get(url, params=params)
                response.raise_for_status()
                data = response.json()

                issues = data.get('issues', [])

                logger.info(f'Retrieved {len(issues)} issues.')

                all_issues.extend(issues)

                if data.get('isLast', True):
                    break
                
                next_page_token = data.get('nextPageToken', None)
            except requests.exceptions.RequestException as e:
                logger.error(f'Error fetching issues: {str(e)}')
                logger.error(f"Response status: {response.status_code if 'response' in locals() else 'N/A'}")
                logger.error(f"Response body: {response.text if 'response' in locals() else 'N/A'}")
                raise
        
        logger.info(f'Getting Jira issues... done! Total retrieved: {len(all_issues)}')
        return all_issues
    
    def get_full_changelog(self, issue_key):
        logger.debug(f'Getting full changelog for issue: {issue_key}')

        all_histories = []
        start_at = 0
        max_results = 100

        while True:
            url = f"{self.jira['domain']}/rest/api/3/issue/{issue_key}/changelog"
            params = {
                'startAt': start_at,
                'maxResults': max_results
            }

            try:
                response = self.jira['session'].get(url, params=params)
                response.raise_for_status()
                data = response.json()

                histories = data.get('values', [])
                all_histories.extend(histories)

                total = data.get('total', 0)

                # Check if we need to continue pagination
                if start_at + len(histories) >= total or len(histories) == 0:
                    break

                start_at += max_results

                # Safety check
                if len(all_histories) > 10000:
                    logger.warning(f'Changelog too large for issue {issue_key}, stopping further requests.')
                    break
            except Exception as e:
                logger.error(f'Error fetching changelog for issue {issue_key}: {str(e)}')
                return []
        
        logger.debug(f'Getting full changelog for issue: {issue_key}... done! Total entries: {len(all_histories)}')
        return all_histories
    
class Parser:
    def __init__(self, query, status_mapping, feature_flags, attributes):
        self.query = query
        self.status_mapping = OrderedDict(status_mapping) if not isinstance(status_mapping, OrderedDict) else status_mapping
        self.mask_link = feature_flags.get('mask_link', False)
        self.mask_name = feature_flags.get('mask_name', False)
        self.attributes = attributes

        # Get first and last status dynamically
        status_keys = list(self.status_mapping.keys())
        self.first_status = status_keys[0] if status_keys else 'To Do'
        self.last_status = status_keys[-1] if status_keys else 'Done'

        logger.info(f'First status: {self.first_status}, Last status: {self.last_status}')

        self.data = self.parse_data()
    
    def parse_data(self):
        logger.info('Parsing Jira issue data...')
        logger.info(f'Number of issues to parse: {len(self.query.issues)}')

        data = []

        if not self.query.issues:
            logger.warning('No issues found to parse! Query returned no results.')
            return data

        for idx, issue in enumerate(self.query.issues):
            # Extract fields from the issue JSON structure
            fields = issue.get('fields', {})
            issue_key = issue.get('key', '')

            # Log progress every 10 issues
            if (idx + 1) % 10 == 0:
                logger.info(f'Processing issues {idx + 1}/{len(self.query.issues)}')
            
            # Build permalink
            domain = self.query.jira['domain']
            permalink = f"{domain}/browse/{issue_key}"

            row = {
                'ID': issue_key,
                'Link': '' if self.mask_link else permalink,
                'Name': '' if self.mask_name else fields.get('summary', '')
            }

            # Process attributes
            for attr_key, attr_value in self.attributes.items():
                attr_obj = fields.get(attr_value, None)
                if attr_obj:
                    if attr_value == 'parent':
                        row[attr_key] = attr_obj.get('key', '') if isinstance(attr_obj, dict) and 'key' in attr_obj else ''
                    elif isinstance(attr_obj, dict) and 'name' in attr_obj:
                        row[attr_key] = attr_obj.get('name', '')
                    else:
                        row[attr_key] = attr_obj
            
            # Process changelog
            full_changelog = self.query.get_full_changelog(issue_key)

            for history in full_changelog:
                created = history.get('created', '')
                items = history.get('items', [])

                for item in items:
                    if item.get('field') == 'status':
                        to_string = item.get('toString', '')

                        for key, values in self.status_mapping.items():
                            # Handle both single value and list
                            if isinstance(values, str):
                                values = [values]
                            
                            if to_string in values:
                                # Parse datetime
                                try:
                                    dt = datetime.fromisoformat(created.replace('Z', '+00:00'))
                                    dt = dt.astimezone(timezone('UTC'))
                                    current_date = dt.strftime('%Y-%m-%d')

                                    if key in row and row[key] < current_date:
                                        row[key] = current_date
                                    elif key not in row:
                                        row[key] = current_date
                                except Exception as e:
                                    logger.error(f'Error parsing date {created} for issue {issue_key}: {str(e)}')
                        
                        # Last status
                        status = fields.get('status', {})
                        if status.get('name') == self.last_status and fields.get('resolutiondate'):
                            try:
                                dt = datetime.fromisoformat(fields['resolutiondate'].replace('Z', '+00:00'))
                                dt = dt.astimezone(timezone('UTC'))
                                row[self.last_status] = dt.strftime('%Y-%m-%d')
                            except Exception as e:
                                logger.error(f'Error parsing resolution date {fields["resolutiondate"]} for issue {issue_key}: {str(e)}')

            # First status
            created_date = fields.get('created', '')
            if created_date:
                try:
                    dt = datetime.fromisoformat(created_date.replace('Z', '+00:00'))
                    dt = dt.astimezone(timezone('UTC'))
                    row[self.first_status] = dt.strftime('%Y-%m-%d')
                except Exception as e:
                    logger.error(f'Error parsing created date {created_date} for issue {issue_key}: {str(e)}')

            # Ordered Dict
            ordered_row = OrderedDict()
            for key in ['ID', 'Name', 'Link'] + list(self.status_mapping.keys()) + list(self.attributes.keys()):
                ordered_row[key] = row.get(key, '')
            
            # Date validation logic
            date_columns = list(self.status_mapping.keys())
            prev_date = None

            for col in date_columns:
                current_date = ordered_row.get(col, '')

                if prev_date is not None and current_date and current_date < prev_date:
                    ordered_row[col] = ''
                
                if current_date:
                    prev_date = current_date
                
            data.append(ordered_row)
        
        logger.info('Parsing Jira issue data... done!')
        return data

class Writer:
    def __init__(self, parser, output_file):
        self.parser = parser
        self.output_file = output_file
    
    def write_csv(self):
        logger.info('Wrinting CSV file...')

        csv_buffer = io.StringIO()

        fieldnames = ['ID', 'Name', 'Link'] + list(self.status_mapping.keys()) + list(self.attributes.keys())
        writer = csv.DictWriter(csv_buffer, fieldnames=fieldnames)
        writer.writeheader()
        for row in self.parser.data:
            writer.writerow(row)
        
        logger.info('Writing CSV file... done!')

        return csv_buffer.getvalue()

def get_jira_credentials():
    secret_arn = os.environ['JIRA_SECRET_ARN']

    secrets_client = boto3.client('secretsmanager')
    response = secrets_client.get_secret_value(SecretId=secret_arn)

    credentials = json.loads(response['SecretString'])
    return credentials['jira_url'], credentials['username'], credentials['api_token']

def lambda_handler(event, context):
    try:
        team_name = event['team_name']
        project_key = event['project_key']
        extraction_level = event.get('extraction_level', 'issues')
        jql_filter = event['jql_filter']
        workflow = event.get('workflow', {})
        attributes = event.get('attributes', {})
        feature_flags = event.get('feature_flags', {})

        logger.info(f'Starting {extraction_level} extraction for team: {team_name}')
        logger.info(f'Project: {project_key}')
        logger.info(f'JQL Filter: {jql_filter}')

        # Get Jira credentials
        jira_url, username, api_token = get_jira_credentials()

        config = {
            'Connection': {
                'Domain': jira_url,
                'Username': username,
                'Password': api_token
            },
            'Criteria': {
                'Query': jql_filter
            },
            'Workflow': workflow,
            'Attributes': attributes,
            'Feature Flags': feature_flags
        }

        logger.info(f"Config built - JQL Query: {config['Criteria']['Query']}")

        connection = Connection(config['Connection'])
        query = Query(connection, config['Criteria'])
        parser = Parser(query, config['Workflow'], config['Feature Flags'], config['Attributes'])

        logger.info(f'Parser created with {len(parser.data)} items')
        logger.info(f"Parser has status_mapping: {hasattr(parser, 'status_mapping')}")
        logger.info(f"Parser has attributes: {hasattr(parser, 'attributes')}")

        writer = Writer(parser, 'output.csv')
        csv_content = writer.write_csv()

        # Upload to S3
        s3_client = boto3.client('s3')
        data_bucket = os.environ['DATA_BUCKET']

        current_date = datetime.now(timezone('UTC'))

        if extraction_level == 'epics':
            s3_key = f"jira-data/year={current_date.year}/month={current_date.month:02d}/team={team_name}/level=epics/epics_{current_date.strftime('%Y%m%d_%H%M%S')}.csv"
        else:   # issues
            s3_key = f"jira-data/year={current_date.year}/month={current_date.month:02d}/team={team_name}/level=issues/issues_{current_date.strftime('%Y%m%d_%H%M%S')}.csv"
        
        s3_client.put_object(
            Bucket=data_bucket,
            Key=s3_key,
            Body=csv_content,
            ContentType='text/csv',
            Metadata={
                'team_name': team_name,
                'project_key': project_key,
                'extraction_level': extraction_level,
                'extraction_date': current_date.isoformat(),
                'issues_count': str(len(parser.data))
            }
        )

        logger.info(f'Results written to s3://{data_bucket}/{s3_key}')
        logger.info(f'Successfully extracted {len(parser.data)} {extraction_level} for team {team_name}')

        return {
            'team_name': team_name,
            'project_key': project_key,
            'extraction_level': extraction_level,
            'issues_extracted': len(parser.data),
            'file_path': f"s3://{data_bucket}/{s3_key}",
            's3_key': s3_key,
            'status': 'success',
            'analysis_config': event.get('analysis_config', {})
        }
    
    except Exception as e:
        logger.error(f'Error extracting {extraction_level} for team {team_name}: {str(e)}')
        return {
            'team_name': team_name,
            'extraction_level': extraction_level,
            'status': 'error',
            'error': str(e)
        }