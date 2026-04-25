"""
ETL Service for Dashboard Data Processing
Handles Extraction, Transformation, and Loading of issue data.
"""
import pandas as pd
import logging
from typing import Dict, List, Any, Optional
from django.db import models
from django.db.models import Count, Q, Sum, Case, When, Value, CharField
from .models import Issue, SheetConnection
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

logger = logging.getLogger(__name__)

class DashboardETL:
    @staticmethod
    def extract(connection: SheetConnection, sheet_name: Optional[str] = None) -> models.QuerySet:
        """
        E: Extract - Get raw issues from database for a specific connection and optional sheet.
        """
        queryset = Issue.objects.filter(connection=connection)
        if sheet_name and sheet_name != 'all':
            queryset = queryset.filter(sheet_name=sheet_name)
        return queryset

    @staticmethod
    def transform(queryset: models.QuerySet, filters: Dict[str, Any] = None) -> Dict[str, Any]:
        """
        T: Transform - Clean, aggregate and structure data for the frontend.
        """
        if filters:
            if filters.get('status'):
                queryset = queryset.filter(status=filters['status'])
            if filters.get('search'):
                q = filters['search']
                queryset = queryset.filter(
                    Q(issue_message__icontains=q) |
                    Q(component_name__icontains=q) |
                    Q(issue_id__icontains=q)
                )

        # 1. Basic Stats
        total_count = queryset.count()
        if total_count == 0:
            return DashboardETL._get_empty_stats()

        fixed_count = queryset.filter(status='Fixed').count()
        pending_count = queryset.filter(status='Pending').count()
        unknown_count = total_count - fixed_count - pending_count
        
        completion_rate = round((fixed_count / total_count * 100), 1)

        # 2. Component Aggregation (Issues by Component)
        excluded_values = ['Unknown', 'Pending', 'Fixed', 'Feature', 'Improvement', '']
        component_query = queryset.annotate(
            clean_component=Case(
                When(Q(component_name__isnull=True) | Q(component_name__in=excluded_values), then=Value('Uncategorized')),
                default='component_name',
                output_field=CharField()
            )
        )

        component_stats = component_query.values('clean_component').annotate(
            total=Count('id'),
            fixed=Count('id', filter=Q(status='Fixed')),
            pending=Count('id', filter=Q(status='Pending')),
        ).order_by('-total')

        # Split for UI: Top 10 + others
        comp_labels = [c['clean_component'] for c in component_stats]
        comp_total = [c['total'] for c in component_stats]
        comp_fixed = [c['fixed'] for c in component_stats]
        comp_pending = [c['pending'] for c in component_stats]

        # Component Status Chart Data (Top 10 for clarity)
        top_10_stats = component_stats[:10]
        comp_status_labels = [c['clean_component'] for c in top_10_stats]
        comp_status_fixed = [c['fixed'] for c in top_10_stats]
        comp_status_pending = [c['pending'] for c in top_10_stats]
        comp_status_unknown = [c['total'] - c['fixed'] - c['pending'] for c in top_10_stats]

        # 3. Status Distribution
        status_stats = queryset.values('status').annotate(count=Count('id'))
        status_labels = [s['status'] or 'Unknown' for s in status_stats]
        status_values = [s['count'] for s in status_stats]

        # 4. Performance/Time Stats
        hours_stats = queryset.aggregate(
            planned=Sum('planned_hours', default=0),
            utilized=Sum('utilized_hours', default=0)
        )

        # 5. Resource/Table Stats (formatted for table)
        resource_stats = []
        for r in component_stats:
            resource_stats.append({
                'component_name': r['clean_component'],
                'total': r['total'],
                'fixed': r['fixed'],
                'pending': r['pending'],
                'completion_pct': round((r['fixed'] / r['total'] * 100), 1) if r['total'] > 0 else 0
            })

        return {
            'total_count': total_count,
            'fixed_count': fixed_count,
            'pending_count': pending_count,
            'unknown_count': unknown_count,
            'completion_rate': completion_rate,
            'labels': status_labels,
            'values': status_values,
            'comp_labels': comp_labels,
            'comp_total': comp_total,
            'comp_fixed': comp_fixed,
            'comp_pending': comp_pending,
            'comp_status_labels': comp_status_labels,
            'comp_status_fixed': comp_status_fixed,
            'comp_status_pending': comp_status_pending,
            'comp_status_unknown': comp_status_unknown,
            'component_chart_total': sum(comp_total),
            'total_planned_hours': round(hours_stats['planned'] or 0, 1),
            'total_utilized_hours': round(hours_stats['utilized'] or 0, 1),
            'resource_stats': resource_stats,
        }

    @staticmethod
    def load(data: Dict[str, Any], connection_id: Optional[int] = None, group_name: Optional[str] = None) -> Dict[str, Any]:
        """
        L: Load - Final structure for frontend delivery.
        Also triggers WebSocket update.
        """
        if group_name:
            DashboardETL.trigger_ws_update(data, connection_id, group_name)
        return data

    @staticmethod
    def trigger_ws_update(data: Dict[str, Any], connection_id: Optional[int], group_name: str):
        """
        Pushes data to user-specific WebSocket group.
        """
        channel_layer = get_channel_layer()
        if channel_layer:
            async_to_sync(channel_layer.group_send)(
                group_name,
                {
                    "type": "dashboard_update",
                    "data": {
                        "connection_id": connection_id,
                        "stats": data
                    }
                }
            )

    @staticmethod
    def send_notification(group_name: str, message: str, level: str = 'info'):
        """Sends a real-time notification to the user."""
        channel_layer = get_channel_layer()
        if channel_layer:
            async_to_sync(channel_layer.group_send)(
                group_name,
                {
                    "type": "notification",
                    "message": message,
                    "level": level
                }
            )

    @staticmethod
    def send_progress(group_name: str, value: int, label: str = "Processing..."):
        """Sends a real-time progress update to the user."""
        channel_layer = get_channel_layer()
        if channel_layer:
            async_to_sync(channel_layer.group_send)(
                group_name,
                {
                    "type": "progress",
                    "value": value,
                    "label": label
                }
            )

    @staticmethod
    def _get_empty_stats() -> Dict[str, Any]:
        return {
            'total_count': 0, 'fixed_count': 0, 'pending_count': 0, 'unknown_count': 0,
            'completion_rate': 0, 'labels': [], 'values': [],
            'comp_labels': [], 'comp_total': [], 'comp_fixed': [], 'comp_pending': [],
            'comp_status_labels': [], 'comp_status_fixed': [], 'comp_status_pending': [], 'comp_status_unknown': [],
            'component_chart_total': 0, 'total_planned_hours': 0, 'total_utilized_hours': 0,
            'resource_stats': [],
        }

def get_dashboard_data(connection: SheetConnection, sheet_name: Optional[str] = None, filters: Optional[Dict] = None, trigger_ws: bool = False, group_name: Optional[str] = None) -> Dict[str, Any]:
    """
    Main entry point for ETL dashboard data processing.
    """
    etl = DashboardETL()
    raw_data = etl.extract(connection, sheet_name)
    transformed_data = etl.transform(raw_data, filters)
    return etl.load(transformed_data, connection.id if trigger_ws else None, group_name)
