"""
AI Service for NVIDIA NIM Integration
Provides robust, error-handled AI capabilities for sheet analysis and column mapping.
"""

import logging
import time
import json
import re
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass
from enum import Enum

import requests
from django.conf import settings
from .etl_service import DashboardETL

logger = logging.getLogger(__name__)


class AIErrorType(Enum):
    NETWORK_ERROR = "network_error"
    TIMEOUT_ERROR = "timeout_error"
    API_ERROR = "api_error"
    RATE_LIMIT_ERROR = "rate_limit_error"
    VALIDATION_ERROR = "validation_error"
    PARSE_ERROR = "parse_error"
    UNKNOWN_ERROR = "unknown_error"


@dataclass
class AIResult:
    success: bool
    data: Optional[Any] = None
    error: Optional[str] = None
    error_type: Optional[AIErrorType] = None
    retries_used: int = 0
    raw_response: Optional[Any] = None


@dataclass
class ColumnMappingResult:
    success: bool
    mapping: Optional[Dict[str, str]] = None
    missing_columns: Optional[List[str]] = None
    confidence: float = 0.0
    error: Optional[str] = None
    error_type: Optional[AIErrorType] = None
    retries_used: int = 0


class AIServiceConfig:
    MAX_RETRIES = 3
    RETRY_DELAY = 2.0
    TIMEOUT = 30
    MAX_ROWS_FOR_ANALYSIS = 100
    MAX_COLUMNS_DISPLAY = 20
    MAX_TOKEN_ESTIMATE = 4000
    MIN_CONFIDENCE_THRESHOLD = 0.6


class DataOptimizer:
    @staticmethod
    def optimize_for_ai(df_data: List[Dict], max_rows: int = 100) -> List[Dict]:
        if not df_data:
            return []

        if len(df_data) <= max_rows:
            return df_data

        total_rows = len(df_data)
        step = total_rows / max_rows
        indices = [int(i * step) for i in range(max_rows)]

        optimized = [df_data[i] for i in indices]

        step_size = max(1, total_rows // max_rows)
        sampled_indices = list(range(0, total_rows, step_size))[:max_rows]
        optimized = [df_data[i] for i in sampled_indices]

        return optimized

    @staticmethod
    def extract_summary(df_data: List[Dict], columns: List[str]) -> Dict[str, Any]:
        if not df_data:
            return {"row_count": 0, "column_count": 0, "sample": []}

        summary = {
            "row_count": len(df_data),
            "column_count": len(columns),
            "columns": columns[:DataOptimizer.MAX_COLUMNS_DISPLAY],
            "sample": df_data[:3] if df_data else [],
            "has_data": any(bool(row) for row in df_data)
        }

        return summary

    @staticmethod
    def limit_columns(df_data: List[Dict], important_columns: List[str], max_cols: int = 15) -> List[Dict]:
        if not df_data:
            return []

        available_cols = [col for col in important_columns if col in df_data[0]] if df_data else []
        other_cols = [col for col in df_data[0].keys() if col not in available_cols] if df_data else []

        selected_cols = available_cols[:max_cols] + other_cols[:max(0, max_cols - len(available_cols))]

        return [{col: row.get(col, '') for col in selected_cols} for row in df_data]


class AIResponseValidator:
    @staticmethod
    def validate_column_mapping_response(response: Any) -> Tuple[bool, Optional[Dict], float]:
        if not response:
            return False, None, 0.0

        try:
            if isinstance(response, str):
                try:
                    response = json.loads(response)
                except json.JSONDecodeError:
                    return False, None, 0.0

            if not isinstance(response, dict):
                return False, None, 0.0

            mapping = response.get('mapping') or response.get('column_mapping') or {}
            confidence = float(response.get('confidence', 0.5))

            if not isinstance(mapping, dict):
                return False, None, 0.0

            if len(mapping) == 0:
                return False, None, 0.0

            return True, mapping, confidence

        except (json.JSONDecodeError, TypeError, ValueError) as e:
            logger.warning(f"Response validation failed: {e}")
            return False, None, 0.0

    @staticmethod
    def parse_column_mapping_from_text(text: str) -> Optional[Dict[str, str]]:
        if not text or not isinstance(text, str):
            return None

        try:
            text = text.strip()

            json_match = re.search(r'\{[^{}]*\}', text)
            if json_match:
                try:
                    parsed = json.loads(json_match.group())
                    if isinstance(parsed, dict) and len(parsed) > 0:
                        return parsed
                except json.JSONDecodeError:
                    pass

            mapping_patterns = [
                r'(?:issue_id|ID|number)["\s:]+([a-zA-Z0-9_\s]+)',
                r'(?:component|section|module)["\s:]+([a-zA-Z0-9_\s]+)',
                r'(?:message|error|issue)["\s:]+([a-zA-Z0-9_\s]+)',
                r'(?:comment|status|mcm)["\s:]+([a-zA-Z0-9_\s]+)',
            ]

            return None

        except Exception as e:
            logger.warning(f"Text parsing failed: {e}")
            return None


class NVIDIAAPIError(Exception):
    def __init__(self, message: str, error_type: AIErrorType, status_code: Optional[int] = None):
        super().__init__(message)
        self.message = message
        self.error_type = error_type
        self.status_code = status_code


class AIService:
    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None):
        self.api_key = api_key or getattr(settings, 'NVIDIA_API_KEY', None)
        self.base_url = base_url or getattr(settings, 'NVIDIA_API_URL', 'https://integrate.api.nvidia.com/v1')
        self.config = AIServiceConfig()

    def _get_headers(self) -> Dict[str, str]:
        return {
            'Authorization': f'Bearer {self.api_key}',
            'Content-Type': 'application/json',
        }

    def _make_request(self, endpoint: str, payload: Dict, retries: int = 0) -> AIResult:
        url = f"{self.base_url}/{endpoint}"
        current_retry = retries

        while current_retry <= self.config.MAX_RETRIES:
            try:
                logger.info(f"AI API Request to {endpoint} (attempt {current_retry + 1}/{self.config.MAX_RETRIES + 1})")

                response = requests.post(
                    url,
                    headers=self._get_headers(),
                    json=payload,
                    timeout=self.config.TIMEOUT
                )

                if response.status_code == 200:
                    try:
                        data = response.json()
                        logger.info(f"AI API Request successful for {endpoint}")
                        return AIResult(
                            success=True,
                            data=data,
                            retries_used=current_retry,
                            raw_response=data
                        )
                    except json.JSONDecodeError as e:
                        logger.error(f"Failed to parse AI response: {e}")
                        return AIResult(
                            success=False,
                            error=f"Invalid response format: {str(e)}",
                            error_type=AIErrorType.PARSE_ERROR,
                            retries_used=current_retry
                        )

                elif response.status_code == 429:
                    wait_time = self.config.RETRY_DELAY * (2 ** current_retry)
                    logger.warning(f"Rate limited. Waiting {wait_time}s before retry...")
                    if current_retry < self.config.MAX_RETRIES:
                        time.sleep(wait_time)
                        current_retry += 1
                        continue
                    return AIResult(
                        success=False,
                        error="Rate limit exceeded. Please try again later.",
                        error_type=AIErrorType.RATE_LIMIT_ERROR,
                        retries_used=current_retry
                    )

                elif response.status_code == 3003:
                    logger.error(f"Model request failed with code 3003")
                    if current_retry < self.config.MAX_RETRIES:
                        wait_time = self.config.RETRY_DELAY * (2 ** current_retry)
                        logger.info(f"Retrying after {wait_time}s...")
                        time.sleep(wait_time)
                        current_retry += 1
                        continue
                    return AIResult(
                        success=False,
                        error="Model Request failed. Please try again later. (3003)",
                        error_type=AIErrorType.API_ERROR,
                        retries_used=current_retry
                    )

                else:
                    error_msg = f"API Error: HTTP {response.status_code}"
                    try:
                        error_data = response.json()
                        error_msg = error_data.get('error', {}).get('message', error_msg)
                    except:
                        pass

                    logger.error(f"AI API Error: {error_msg}")
                    return AIResult(
                        success=False,
                        error=error_msg,
                        error_type=AIErrorType.API_ERROR,
                        retries_used=current_retry
                    )

            except requests.Timeout:
                logger.warning(f"Request timeout for {endpoint}")
                if current_retry < self.config.MAX_RETRIES:
                    wait_time = self.config.RETRY_DELAY * (2 ** current_retry)
                    logger.info(f"Retrying after timeout ({wait_time}s)...")
                    time.sleep(wait_time)
                    current_retry += 1
                    continue
                return AIResult(
                    success=False,
                    error="Request timed out. Please try again.",
                    error_type=AIErrorType.TIMEOUT_ERROR,
                    retries_used=current_retry
                )

            except requests.ConnectionError as e:
                logger.warning(f"Connection error: {e}")
                if current_retry < self.config.MAX_RETRIES:
                    wait_time = self.config.RETRY_DELAY * (2 ** current_retry)
                    logger.info(f"Retrying after connection error ({wait_time}s)...")
                    time.sleep(wait_time)
                    current_retry += 1
                    continue
                return AIResult(
                    success=False,
                    error="Network error. Please check your connection.",
                    error_type=AIErrorType.NETWORK_ERROR,
                    retries_used=current_retry
                )

            except Exception as e:
                logger.error(f"Unexpected error during AI request: {e}")
                return AIResult(
                    success=False,
                    error=f"Unexpected error: {str(e)}",
                    error_type=AIErrorType.UNKNOWN_ERROR,
                    retries_used=current_retry
                )

        return AIResult(
            success=False,
            error="Max retries exceeded",
            error_type=AIErrorType.UNKNOWN_ERROR,
            retries_used=current_retry
        )

    def analyze_columns(self, columns: List[str], sample_data: List[Dict] = None, context: str = "", group_name: Optional[str] = None) -> ColumnMappingResult:
        if group_name:
            DashboardETL.send_progress(group_name, 10, "Initializing AI analysis...")

        if not self.api_key:
            logger.error("NVIDIA API key not configured")
            return ColumnMappingResult(
                success=False,
                error="AI service not configured. Please set NVIDIA_API_KEY.",
                error_type=AIErrorType.API_ERROR
            )

        if not columns:
            return ColumnMappingResult(
                success=False,
                error="No columns provided for analysis",
                error_type=AIErrorType.VALIDATION_ERROR
            )

        if group_name:
            DashboardETL.send_progress(group_name, 30, "Optimizing data for AI...")

        optimized_sample = DataOptimizer.optimize_for_ai(sample_data or [], self.config.MAX_ROWS_FOR_ANALYSIS)
        limited_sample = DataOptimizer.limit_columns(optimized_sample, columns)

        if group_name:
            DashboardETL.send_progress(group_name, 50, "Sending request to NVIDIA AI...")

        prompt = self._build_column_mapping_prompt(columns, limited_sample, context)

        payload = {
            "model": "mistralai/mixtral-8x7b-instruct-v0.1",
            "messages": [
                {
                    "role": "system",
                    "content": "You are an expert data analyst. Analyze column names and sample data to identify standardized column mappings. Return JSON with mapping."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            "temperature": 0.3,
            "max_tokens": 1024,
            "stream": False
        }

        result = self._make_request("chat/completions", payload)

        if not result.success:
            return ColumnMappingResult(
                success=False,
                error=result.error,
                error_type=result.error_type,
                retries_used=result.retries_used
            )

        if group_name:
            DashboardETL.send_progress(group_name, 80, "Parsing AI response...")

        response_data = result.data
        content = None

        if isinstance(response_data, dict):
            choices = response_data.get('choices', [])
            if choices and len(choices) > 0:
                message = choices[0].get('message', {})
                content = message.get('content', '')

        if not content:
            return ColumnMappingResult(
                success=False,
                error="Empty response from AI",
                error_type=AIErrorType.PARSE_ERROR,
                retries_used=result.retries_used
            )

        is_valid, mapping, confidence = AIResponseValidator.validate_column_mapping_response(content)

        if not is_valid:
            parsed_mapping = AIResponseValidator.parse_column_mapping_from_text(content)
            if parsed_mapping:
                is_valid = True
                mapping = parsed_mapping
                confidence = 0.5

        if not is_valid:
            return ColumnMappingResult(
                success=False,
                error="Could not parse valid column mapping from AI response",
                error_type=AIErrorType.PARSE_ERROR,
                retries_used=result.retries_used
            )

        standard_names = {
            'issue_id': 'Issue ID',
            'component_name': 'Component Name',
            'issue_message': 'Issue Message',
            'mcm_comment': 'MCM Comments',
            'screenshot_url': 'Screenshot URL',
            'capanicus_comment': 'Capanicus Comment',
            'planned_hours': 'Planned Hours',
            'utilized_hours': 'Utilized Hours',
            'resource': 'Resource',
            'priority': 'Priority'
        }

        final_mapping = {}
        missing = []

        for key, standard in standard_names.items():
            if key in mapping:
                final_mapping[key] = mapping[key]
            else:
                missing.append(standard)

        confidence_score = confidence if is_valid else 0.0

        if confidence_score < self.config.MIN_CONFIDENCE_THRESHOLD:
            logger.warning(f"Low confidence ({confidence_score}) for column mapping")

        if group_name:
            DashboardETL.send_progress(group_name, 100, "AI Analysis complete!")

        return ColumnMappingResult(
            success=True,
            mapping=final_mapping,
            missing_columns=missing if missing else None,
            confidence=confidence_score,
            retries_used=result.retries_used
        )

    def _build_column_mapping_prompt(self, columns: List[str], sample_data: List[Dict], context: str = "") -> str:
        columns_str = ", ".join([f'"{col}"' for col in columns])

        sample_json = json.dumps(sample_data[:5], indent=2) if sample_data else "No sample data"

        prompt = f"""Analyze these columns and determine the standardized mapping:

Columns: [{columns_str}]

Sample Data:
{sample_json}

{context}

Standard column names to map to:
- issue_id: Issue ID, ID, Number, Ticket Number, etc.
- component_name: Component Name, Component, Section, Module, Area, Feature
- issue_message: Issue Message, Error, Issue, Message, Bug Description
- mcm_comment: MCM Comments, Comments, Status, Fixed, Test Status, Remarks
- screenshot_url: Screenshot URL, Screenshot, URL, Image
- capanicus_comment: Capanicus Comment, Developer Comment, Internal Notes
- planned_hours: Planned Hours, Estimated Hours
- utilized_hours: Utilized Hours, Actual Hours
- resource: Resource, Assigned To, Owner, Developer
- priority: Priority, Severity, Level

Return a JSON object with the mapping like:
{{"issue_id": "actual_column_name", "component_name": "actual_column_name", ...}}

Only include columns that match the standard names. Use exact column names from the provided list."""

        return prompt

    def suggest_status_classification(self, issue_message: str, current_status: str = "Unknown") -> AIResult:
        if not self.api_key:
            return AIResult(
                success=False,
                error="AI service not configured"
            )

        if not issue_message or len(issue_message.strip()) < 3:
            return AIResult(
                success=False,
                error="Issue message too short for classification"
            )

        prompt = f"""Classify this issue status based on comments:
Message: {issue_message}
Current Status: {current_status}

Status Options:
- Fixed: Resolved, Closed, Completed, Working correctly
- Pending: Open, In Progress, Not Fixed, Ongoing
- Unknown: Unclear, Insufficient information

Respond with only the status classification: Fixed, Pending, or Unknown"""

        payload = {
            "model": "mistralai/mixtral-8x7b-instruct-v0.1",
            "messages": [
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.1,
            "max_tokens": 50,
            "stream": False
        }

        return self._make_request("chat/completions", payload)


def get_ai_service() -> AIService:
    api_key = getattr(settings, 'NVIDIA_API_KEY', None)
    base_url = getattr(settings, 'NVIDIA_API_URL', None)
    return AIService(api_key=api_key, base_url=base_url)


def analyze_columns_with_fallback(
    columns: List[str],
    sample_data: List[Dict] = None,
    context: str = "",
    group_name: Optional[str] = None
) -> ColumnMappingResult:
    from .utils import map_columns as fallback_map_columns

    ai_service = get_ai_service()

    try:
        result = ai_service.analyze_columns(columns, sample_data, context, group_name)

        if result.success and result.mapping:
            logger.info(f"AI column analysis successful with {result.retries_used} retries")
            return result

        logger.warning(f"AI analysis failed: {result.error}. Using fallback method.")

    except Exception as e:
        logger.error(f"AI service exception: {e}")

    try:
        mapped, missing = fallback_map_columns(columns)
        mapped_clean = {k: v for k, v in mapped.items() if v is not None}

        return ColumnMappingResult(
            success=True,
            mapping=mapped_clean,
            missing_columns=missing if missing else None,
            confidence=0.5,
            error=f"AI unavailable - used fallback. Original error: {result.error if 'result' in locals() else str(e)}"
        )

    except Exception as fallback_error:
        logger.error(f"Fallback mapping also failed: {fallback_error}")
        return ColumnMappingResult(
            success=False,
            error=f"Both AI and fallback mapping failed: {str(fallback_error)}",
            error_type=AIErrorType.UNKNOWN_ERROR
        )
