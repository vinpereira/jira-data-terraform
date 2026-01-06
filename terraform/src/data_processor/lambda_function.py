import json
import boto3
import os
import logging
import pandas as pd
import numpy as np
from datetime import datetime, timezone
from typing import Dict
from io import StringIO

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

pd.options.mode.copy_on_write = True

class JiraAnalyzer:
    def __init__(self, data_bucket: str):
        self.data_bucket = data_bucket
        self.s3_client = boto3.client("s3")

    def identify_date_columns(self, df):
        date_columns = []
        for col in df.columns:
            if df[col].dtype == 'object':
                try:
                    # Attempt to convert the column to datetime
                    pd.to_datetime(df[col])
                    logger.info(f'The column {col} was converted to datetime')
                    date_columns.append(col)
                except ValueError:
                    logger.info(f'The column {col} could not be converted to datetime')
        
        return date_columns

    def next_non_empty(self, row, statuses_to_analyze):
        for col in statuses_to_analyze:
            if pd.notna(row[col]):
                return col
        
        return np.nan

    def calculate_time_difference(self, start_date, end_date, today):
        today = pd.to_datetime(today)
        start_date = pd.to_datetime(start_date)
        end_date = pd.to_datetime(end_date)

        if not pd.isna(end_date):
            time_diff = (end_date - start_date).days + 1
        else:
            time_diff = (today - start_date).days + 1

        return time_diff

    def calculate_flow_efficiency(self, df, team):
        logger.info(f"Calculating flow efficiency for team: {team}")
        flow_efficiency = np.average(df['Work Time'])/np.average(df['Cycle Time'])

        logger.info(f"Flow efficiency for team {team}: {np.round(flow_efficiency*100, 2)}%")
        return flow_efficiency
    
    def load_csv_from_s3(self, s3_key: str) -> pd.DataFrame:
        try:
            response = self.s3_client.get_object(Bucket=self.data_bucket, Key=s3_key)
            csv_content = response['Body'].read().decode('utf-8')
            df = pd.read_csv(StringIO(csv_content))

            logger.info(f"Successfully loaded {len(df)} rows from S3: {s3_key}")
            return df
        except Exception as e:
            logger.error(f"Error loading CSV from S3: {s3_key} - {str(e)}")
            raise
    
    def save_csv_to_s3(self, df: pd.DataFrame, s3_key: str) -> None:
        try:
            csv_buffer = StringIO()
            df.to_csv(csv_buffer, index=False)

            self.s3_client.put_object(
                Bucket=self.data_bucket, 
                Key=s3_key, 
                Body=csv_buffer.getvalue(),
                ContentType='text/csv'
            )
            
            logger.info(f"Successfully saved {len(df)} rows to S3: {s3_key}")
        except Exception as e:
            logger.error(f"Error saving CSV to S3: {s3_key} - {str(e)}")
            raise
    
    def save_json_to_s3(self, data: Dict, s3_key: str) -> None:
        try:
            json_content = json.dumps(data, indent=2, default=str)

            self.s3_client.put_object(
                Bucket=self.data_bucket, 
                Key=s3_key, 
                Body=json_content,
                ContentType='application/json'
            )
            
            logger.info(f"Successfully saved JSON to S3: {s3_key}")
        except Exception as e:
            logger.error(f"Error saving JSON to S3: {s3_key} - {str(e)}")
            raise
    
    def process_issues(self, team_name: str, s3_key: str, analysis_config: Dict, today_formatted_date) -> Dict:
        issues_lead_time_start = analysis_config.get('Lead Time', {}).get('Start', '')
        issues_lead_time_end = analysis_config.get('Lead Time', {}).get('End', '')

        issues_cycle_time_start = analysis_config.get('Cycle Time', {}).get('Start', '')
        issues_cycle_time_end = analysis_config.get('Cycle Time', {}).get('End', '')

        issues_statuses_to_analyze = analysis_config.get('Statuses to Analyze', [])

        issues_working_statuses = analysis_config.get('Working Statuses', [])
        issues_waiting_statuses = analysis_config.get('Waiting Statuses', [])

        issues_resolutions = analysis_config.get('Resolutions', [])

        issues_percentiles = analysis_config.get('Percentiles', [])

        issues_issue_types = analysis_config.get('Issue Types', [])

        def apply_percentile_label(cycle_time):
            if cycle_time > issues_percentiles_values[3]:
                return '95+%'
            elif cycle_time > issues_percentiles_values[2]:
                return '85-95%'
            elif cycle_time > issues_percentiles_values[1]:
                return '70-85%'
            elif cycle_time > issues_percentiles_values[0]:
                return '50-70%'
            else:
                return '< 50%'
        
        logger.info(f'ISSUE LEVEL: Calculating lead time, cycle time, queue time...')

        df_issues = self.load_csv_from_s3(s3_key)

        # Return date columns as list
        date_columns = self.identify_date_columns(df_issues)

        # Use the list to convert date columns to date format
        df_issues[date_columns] = df_issues[date_columns].apply(pd.to_datetime, errors='coerce')

        df_issues = df_issues.copy()

        # Lead Time calculation
        df_issues['Lead Time'] = df_issues.apply(lambda row: self.calculate_time_difference(row[issues_lead_time_start], row[issues_lead_time_end], today_formatted_date), axis=1)

        # Replace all null values in first working status by the next non empty column
        if issues_working_statuses:
            df_issues[issues_working_statuses[0]] = df_issues.apply(lambda row: self.next_non_empty(row, issues_working_statuses) if pd.isna(row[issues_working_statuses[0]]) else row[issues_working_statuses[0]], axis=1)
        
        # Cycle Time calculation
        df_issues['Cycle Time'] = df_issues.apply(lambda row: self.calculate_time_difference(row[issues_cycle_time_start], row[issues_cycle_time_end], today_formatted_date), axis=1)

        # Fill NaN rows in Lead Time and Cycle Time with 0
        df_issues['Lead Time'] = df_issues['Lead Time'].fillna(0)
        df_issues['Cycle Time'] = df_issues['Cycle Time'].fillna(0)

        # Calculate time elapsed in each status
        for i in range(len(issues_statuses_to_analyze) - 1):
            df_issues[f'{issues_statuses_to_analyze[i]} Duration'] = df_issues.apply(lambda row: self.calculate_time_difference(row[issues_statuses_to_analyze[i]], row[issues_statuses_to_analyze[i + 1]], today_formatted_date), axis=1)
        
        # For the last status in the Status to Analyze list, it is required to use the Lead Time (or Cycle Time) end
        df_issues[f'{issues_statuses_to_analyze[-1]} Duration'] = df_issues.apply(lambda row: self.calculate_time_difference(row[issues_statuses_to_analyze[-1]], row[issues_lead_time_end], today_formatted_date), axis=1)

        # Filter dataframe by resolutions (done issues) and issue types
        df_issues_done = df_issues[(df_issues['Resolution'].isin(issues_resolutions) | df_issues['Resolution'].isna()) & df_issues['Issue Type'].isin(issues_issue_types)]

        df_issues_without_zero = df_issues.copy()

        df_issues_without_zero['Lead Time'] = df_issues_done.loc[df_issues_done['Lead Time'] > 0, 'Lead Time']
        df_issues_without_zero['Cycle Time'] = df_issues_done.loc[df_issues_done['Cycle Time'] > 0, 'Cycle Time']

        # Calculate percentiles based on Cycle Time
        issues_percentiles_values = np.percentile(df_issues_without_zero['Cycle Time'].dropna(), issues_percentiles)

        issues_percentiles_labels = [f'{percentile}%' for percentile in issues_percentiles]

        df_issues['Percentile'] = df_issues['Cycle Time'].apply(apply_percentile_label)

        for status in issues_statuses_to_analyze:
            df_issues[f'{status} Duration'] = df_issues[f'{status} Duration'].fillna(0)
        
        if issues_working_statuses:
            durations_columns = [f'{status} Duration' for status in issues_working_statuses if f'{status} Duration' in df_issues.columns]

            if durations_columns:
                df_issues['Work Time'] = df_issues[durations_columns].sum(axis=1)
                df_issues_without_zero['Work Time'] = df_issues[durations_columns].sum(axis=1)
            else:
                logger.warning('No columns specified on Working Statuses were found with Duration suffix in the DataFrame.')
        
        if issues_waiting_statuses:
            durations_columns = [f'{status} Duration' for status in issues_waiting_statuses if f'{status} Duration' in df_issues.columns]

            if durations_columns:
                df_issues['Queue Time'] = df_issues[durations_columns].sum(axis=1)
                df_issues_without_zero['Queue Time'] = df_issues[durations_columns].sum(axis=1)
            else:
                logger.warning('No columns specified on Waiting Statuses were found with Duration suffix in the DataFrame.')
        
        logger.info(f'ISSUE LEVEL: Calculating lead time, cycle time, and queue time... done!')

        ### Saving result analysis for each team in a CSV file ###
        current_date = datetime.now(timezone.utc)
        date_str = current_date.strftime("%Y%m%d_%H%M%S")

        # Save df filtered by resolutions
        filtered_key = f'reports/{team_name.upper()}/{team_name.upper()}-done-issues_{date_str}.csv'
        self.save_csv_to_s3(df_issues_done, filtered_key)

        # Save the metrics df
        detailed_key = f'reports/{team_name.upper()}/{team_name.upper()}-with-metrics_{date_str}.csv'
        self.save_csv_to_s3(df_issues, detailed_key)

        # Calculate flow efficiency
        flow_eff = self.calculate_flow_efficiency(df_issues_without_zero, team_name)

        return {
            'team_name': team_name,
            'extraction_level': 'issues',
            'status': 'success',
            'total_issues': len(df_issues),
            'completed_issues': len(df_issues_done),
            'avg_lead_time': float(df_issues_done['Lead Time'].mean()) if not df_issues_done.empty else 0,
            'avg_cycle_time': float(df_issues_done['Cycle Time'].mean()) if not df_issues_done.empty else 0,
            'flow_efficiency': flow_eff,
            'files_created': [filtered_key, detailed_key]
        }
    
    def process_epics(self, team_name: str, s3_key: str, analysis_config: Dict, today_formatted_date) -> Dict:
        epics_lead_time_start = analysis_config.get('Lead Time', {}).get('Start', '')
        epics_lead_time_end = analysis_config.get('Lead Time', {}).get('End', '')

        epics_cycle_time_start = analysis_config.get('Cycle Time', {}).get('Start', '')
        epics_cycle_time_end = analysis_config.get('Cycle Time', {}).get('End', '')

        epics_statuses_to_analyze = analysis_config.get('Statuses to Analyze', [])

        epics_working_statuses = analysis_config.get('Working Statuses', [])

        logger.info(f'EPIC LEVEL: Calculating lead time and cycle time...')

        df_epics = self.load_csv_from_s3(s3_key)

        # Return date columns as list
        date_columns = self.identify_date_columns(df_epics)

        # Use the list to convert date columns to date format
        df_epics[date_columns] = df_epics[date_columns].apply(pd.to_datetime, errors='coerce')

        df_epics = df_epics.copy()

        # Lead Time calculation
        df_epics['Lead Time'] = df_epics.apply(lambda row: self.calculate_time_difference(row[epics_lead_time_start], row[epics_lead_time_end], today_formatted_date), axis=1)

        # Replace all null values in first working status by the next non empty column
        if epics_working_statuses:
            df_epics[epics_working_statuses[0]] = df_epics.apply(lambda row: self.next_non_empty(row, epics_working_statuses) if pd.isna(row[epics_working_statuses[0]]) else row[epics_working_statuses[0]], axis=1)

        # Cycle Time calculation
        df_epics['Cycle Time'] = df_epics.apply(lambda row: self.calculate_time_difference(row[epics_cycle_time_start], row[epics_cycle_time_end], today_formatted_date), axis=1)

        # Fill NaN rows in Lead Time and Cycle Time with 0
        df_epics['Lead Time'] = df_epics['Lead Time'].fillna(0)
        df_epics['Cycle Time'] = df_epics['Cycle Time'].fillna(0)

        logger.info(f'EPIC LEVEL: Calculating lead time and cycle time... done!')

        ### Saving result analysis for each team in a CSV file ###
        current_date = datetime.now(timezone.utc)
        date_str = current_date.strftime("%Y%m%d_%H%M%S")

        # Save the metrics df
        epics_key = f'reports/{team_name.upper()}/{team_name.upper()}-epics-with-metrics_{date_str}.csv'
        self.save_csv_to_s3(df_epics, epics_key)

        return {
            'team_name': team_name,
            'extraction_level': 'epics',
            'status': 'success',
            'total_issues': len(df_epics),
            'avg_lead_time': float(df_epics['Lead Time'].mean()) if not df_epics.empty else 0,
            'avg_cycle_time': float(df_epics['Cycle Time'].mean()) if not df_epics.empty else 0,
            'files_created': [epics_key]
        }

def lambda_handler(event, context):
    try:
        logger.info('Starting Jira data analysis processing...')

        # Get extraction results from Step Functions
        extraction_results = event if isinstance(event, list) else [event]

        data_bucket = os.environ['DATA_BUCKET']
        analyzer = JiraAnalyzer(data_bucket)

        today = datetime.today().date()
        today_formatted_date = today.strftime("%Y-%m-%d")
        today_formatted_date = pd.to_datetime(today_formatted_date)

        analysis_results = []
        
        #Process each extraction result
        for result in extraction_results:
            if result.get('status') == 'success':
                team_name = result['team_name']
                extraction_level = result.get('extraction_level', 'issues')
                s3_key = result['s3_key']
                analysis_config = result.get('analysis_config', {})

                logger.info(f'Processing {extraction_level} for team: {team_name}')

                try:
                    if extraction_level == 'issues':
                        result_data = analyzer.process_issues(team_name, s3_key, analysis_config, today_formatted_date)
                        analysis_results.append(result_data)
                    elif extraction_level == 'epics':
                        result_data = analyzer.process_epics(team_name, s3_key, analysis_config, today_formatted_date)
                        analysis_results.append(result_data)
                
                except Exception as e:
                    logger.error(f'Failed to analyze data for {team_name} team {extraction_level}: {str(e)}')
                    analysis_results.append({
                        'team_name': team_name,
                        'extraction_level': extraction_level,
                        'status': 'error',
                        'error': str(e)
                    })
            else:
                # Handle failed extractions
                team_name = result.get('team_name', 'unknown')
                extraction_level = result.get('extraction_level', 'unknown')
                logger.error(f'Skipping failed extraction for {team_name} team {extraction_level}')
                analysis_results.append({
                    'team_name': team_name,
                    'extraction_level': extraction_level,
                    'status': 'error',
                    'error': 'Extraction failed'
                })
        
        # Create consolidated summary
        current_date = datetime.now(timezone.utc)
        summary = {
            'analysis_date': current_date.isoformat(),
            'total_extractions_processed': len(extraction_results),
            'successful_analyses': len([r for r in analysis_results if r.get('status') == 'success']),
            'failed_analyses': len([r for r in analysis_results if r.get('status') == 'error']),
            'results': analysis_results
        }

        # Save consolidated summary
        summary_key = f'analysis-results/summary/analysis_summary_{current_date.strftime("%Y%m%d_%H%M%S")}.json'
        analyzer.save_json_to_s3(summary, summary_key)

        logger.info(f'Analysis processing completed successfully!')
        logger.info(f"Successful analyses: {summary['successful_analyses']}")
        logger.info(f"Failed analyses: {summary['failed_analyses']}")

        return {
            'status': 'success',
            'summary': summary,
            'summary_file': f's3://{data_bucket}/{summary_key}',
            'processing_completed_at': current_date.isoformat()            
        }
    except Exception as e:
        logger.error(f'Error in data analysis processing: {str(e)}')
        raise Exception(f'Data analysis failed: {str(e)}')