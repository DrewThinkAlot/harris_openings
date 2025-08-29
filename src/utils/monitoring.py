"""
Government Data Monitoring and Alert System

Provides comprehensive monitoring for data quality, scraping health,
and performance metrics with alerting capabilities.
"""
import json
import smtplib
import requests
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from dataclasses import dataclass
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import os
from pathlib import Path
from src.utils.logging import get_logger

log = get_logger("monitoring")

@dataclass
class AlertRule:
    """Configuration for an alert rule."""
    name: str
    condition: str  # Python expression to evaluate
    severity: str   # 'low', 'medium', 'high', 'critical'
    message: str
    enabled: bool = True

@dataclass
class MonitoringMetrics:
    """Container for monitoring metrics."""
    timestamp: datetime
    scraper_name: str
    records_found: int
    records_processed: int
    success_rate: float
    average_response_time: float
    error_count: int
    cache_hit_rate: float
    rate_limit_hits: int
    data_quality_score: float

class GovernmentDataMonitor:
    """
    Comprehensive monitoring system for government data scraping operations.
    """

    def __init__(self, metrics_dir: str = "logs/metrics", alerts_dir: str = "logs/alerts"):
        """
        Initialize the monitoring system.

        Args:
            metrics_dir: Directory to store metrics logs
            alerts_dir: Directory to store alert logs
        """
        self.metrics_dir = Path(metrics_dir)
        self.alerts_dir = Path(alerts_dir)
        self.metrics_dir.mkdir(parents=True, exist_ok=True)
        self.alerts_dir.mkdir(parents=True, exist_ok=True)

        # Default alert rules
        self.alert_rules = self._load_default_alert_rules()

        # Alert channels
        self.email_config = self._load_email_config()
        self.slack_webhook = os.getenv("SLACK_WEBHOOK_URL")

        # Monitoring state
        self.current_metrics: Dict[str, MonitoringMetrics] = {}
        self.alert_history: List[Dict] = []

        log.info("📊 Government data monitoring system initialized")

    def _load_default_alert_rules(self) -> List[AlertRule]:
        """Load default alert rules."""
        return [
            AlertRule(
                name="Low Success Rate",
                condition="success_rate < 0.8",
                severity="high",
                message="Success rate below 80% - scraping may be failing"
            ),
            AlertRule(
                name="High Error Count",
                condition="error_count > 10",
                severity="medium",
                message="High error count detected - check scraper health"
            ),
            AlertRule(
                name="No Data Found",
                condition="records_found == 0",
                severity="medium",
                message="No data found - website may have changed"
            ),
            AlertRule(
                name="Low Data Quality",
                condition="data_quality_score < 0.6",
                severity="low",
                message="Data quality score below acceptable threshold"
            ),
            AlertRule(
                name="Rate Limit Issues",
                condition="rate_limit_hits > 5",
                severity="high",
                message="Frequent rate limiting detected"
            )
        ]

    def _load_email_config(self) -> Optional[Dict[str, str]]:
        """Load email configuration from environment."""
        smtp_server = os.getenv("SMTP_SERVER")
        smtp_port = os.getenv("SMTP_PORT")
        smtp_user = os.getenv("SMTP_USER")
        smtp_pass = os.getenv("SMTP_PASS")
        alert_email = os.getenv("ALERT_EMAIL")

        if all([smtp_server, smtp_port, smtp_user, smtp_pass, alert_email]):
            return {
                'server': smtp_server,
                'port': int(smtp_port),
                'user': smtp_user,
                'pass': smtp_pass,
                'to': alert_email
            }
        return None

    def record_metrics(self, scraper_name: str, metrics: MonitoringMetrics) -> None:
        """
        Record metrics for a scraper operation.

        Args:
            scraper_name: Name of the scraper
            metrics: Metrics data to record
        """
        # Store in memory
        self.current_metrics[scraper_name] = metrics

        # Save to file
        metrics_file = self.metrics_dir / f"{scraper_name}_{metrics.timestamp.strftime('%Y%m%d_%H%M%S')}.json"
        try:
            with open(metrics_file, 'w') as f:
                json.dump({
                    'timestamp': metrics.timestamp.isoformat(),
                    'scraper_name': metrics.scraper_name,
                    'records_found': metrics.records_found,
                    'records_processed': metrics.records_processed,
                    'success_rate': metrics.success_rate,
                    'average_response_time': metrics.average_response_time,
                    'error_count': metrics.error_count,
                    'cache_hit_rate': metrics.cache_hit_rate,
                    'rate_limit_hits': metrics.rate_limit_hits,
                    'data_quality_score': metrics.data_quality_score
                }, f, indent=2, default=str)

        except Exception as e:
            log.error(f"❌ Failed to save metrics: {e}")

        # Check alert rules
        self._check_alerts(metrics)

        log.info(f"📊 Metrics recorded for {scraper_name}: {metrics.records_found} records, {metrics.success_rate:.1%} success rate")

    def _check_alerts(self, metrics: MonitoringMetrics) -> None:
        """
        Check metrics against alert rules and trigger alerts if needed.

        Args:
            metrics: Current metrics to check
        """
        for rule in self.alert_rules:
            if not rule.enabled:
                continue

            try:
                # Evaluate the condition
                condition_met = eval(rule.condition, {
                    'records_found': metrics.records_found,
                    'records_processed': metrics.records_processed,
                    'success_rate': metrics.success_rate,
                    'average_response_time': metrics.average_response_time,
                    'error_count': metrics.error_count,
                    'cache_hit_rate': metrics.cache_hit_rate,
                    'rate_limit_hits': metrics.rate_limit_hits,
                    'data_quality_score': metrics.data_quality_score
                })

                if condition_met:
                    self._trigger_alert(rule, metrics)

            except Exception as e:
                log.error(f"❌ Error evaluating alert rule '{rule.name}': {e}")

    def _trigger_alert(self, rule: AlertRule, metrics: MonitoringMetrics) -> None:
        """
        Trigger an alert for a rule violation.

        Args:
            rule: Alert rule that was triggered
            metrics: Current metrics that triggered the alert
        """
        alert_data = {
            'timestamp': datetime.now().isoformat(),
            'rule_name': rule.name,
            'severity': rule.severity,
            'message': rule.message,
            'scraper_name': metrics.scraper_name,
            'metrics': {
                'records_found': metrics.records_found,
                'success_rate': metrics.success_rate,
                'error_count': metrics.error_count,
                'data_quality_score': metrics.data_quality_score
            }
        }

        # Log alert
        log.warning(f"🚨 ALERT [{rule.severity.upper()}]: {rule.message} (Scraper: {metrics.scraper_name})")

        # Save alert to file
        alert_file = self.alerts_dir / f"alert_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        try:
            with open(alert_file, 'w') as f:
                json.dump(alert_data, f, indent=2, default=str)
        except Exception as e:
            log.error(f"❌ Failed to save alert: {e}")

        # Send notifications
        self._send_email_alert(alert_data)
        self._send_slack_alert(alert_data)

        # Add to history
        self.alert_history.append(alert_data)

    def _send_email_alert(self, alert_data: Dict) -> None:
        """Send alert via email."""
        if not self.email_config:
            return

        try:
            msg = MIMEMultipart()
            msg['From'] = self.email_config['user']
            msg['To'] = self.email_config['to']
            msg['Subject'] = f"🚨 Government Data Alert: {alert_data['rule_name']}"

            body = f"""
Government Data Monitoring Alert

Rule: {alert_data['rule_name']}
Severity: {alert_data['severity'].upper()}
Message: {alert_data['message']}

Scraper: {alert_data['scraper_name']}
Timestamp: {alert_data['timestamp']}

Metrics:
- Records Found: {alert_data['metrics']['records_found']}
- Success Rate: {alert_data['metrics']['success_rate']:.1%}
- Error Count: {alert_data['metrics']['error_count']}
- Data Quality Score: {alert_data['metrics']['data_quality_score']:.3f}

This is an automated alert from the Government Data Monitoring System.
            """

            msg.attach(MIMEText(body, 'plain'))

            server = smtplib.SMTP(self.email_config['server'], self.email_config['port'])
            server.starttls()
            server.login(self.email_config['user'], self.email_config['pass'])
            server.send_message(msg)
            server.quit()

            log.info(f"📧 Email alert sent to {self.email_config['to']}")

        except Exception as e:
            log.error(f"❌ Failed to send email alert: {e}")

    def _send_slack_alert(self, alert_data: Dict) -> None:
        """Send alert via Slack webhook."""
        if not self.slack_webhook:
            return

        try:
            severity_emoji = {
                'low': '⚠️',
                'medium': '🚨',
                'high': '🔴',
                'critical': '💥'
            }

            payload = {
                'text': f"{severity_emoji.get(alert_data['severity'], '🚨')} *Government Data Alert*\n"
                       f"*{alert_data['rule_name']}* ({alert_data['severity'].upper()})\n"
                       f"{alert_data['message']}\n"
                       f"Scraper: {alert_data['scraper_name']}\n"
                       f"Records Found: {alert_data['metrics']['records_found']}\n"
                       f"Success Rate: {alert_data['metrics']['success_rate']:.1%}"
            }

            response = requests.post(self.slack_webhook, json=payload, timeout=10)
            response.raise_for_status()

            log.info("📱 Slack alert sent successfully")

        except Exception as e:
            log.error(f"❌ Failed to send Slack alert: {e}")

    def get_monitoring_status(self) -> Dict[str, Any]:
        """
        Get current monitoring system status.

        Returns:
            Dict: Status information including recent alerts and metrics
        """
        recent_alerts = []
        if self.alert_history:
            # Get alerts from last 24 hours
            cutoff = datetime.now() - timedelta(hours=24)
            recent_alerts = [alert for alert in self.alert_history
                           if datetime.fromisoformat(alert['timestamp']) > cutoff]

        return {
            'active_scrapers': len(self.current_metrics),
            'total_alerts_today': len(recent_alerts),
            'alert_rules_active': len([rule for rule in self.alert_rules if rule.enabled]),
            'email_alerts_enabled': self.email_config is not None,
            'slack_alerts_enabled': self.slack_webhook is not None,
            'recent_alerts': recent_alerts[-5:]  # Last 5 alerts
        }

    def generate_health_report(self) -> str:
        """
        Generate a comprehensive health report.

        Returns:
            str: Formatted health report
        """
        status = self.get_monitoring_status()

        report = f"""
# Government Data Monitoring Health Report
Generated: {datetime.now().isoformat()}

## System Status
- Active Scrapers: {status['active_scrapers']}
- Alert Rules Active: {status['alert_rules_active']}
- Email Alerts: {'✅ Enabled' if status['email_alerts_enabled'] else '❌ Disabled'}
- Slack Alerts: {'✅ Enabled' if status['slack_alerts_enabled'] else '❌ Disabled'}

## Recent Activity (Last 24h)
- Total Alerts: {status['total_alerts_today']}

## Recent Alerts
"""

        for alert in status['recent_alerts']:
            report += f"- {alert['timestamp']}: {alert['rule_name']} ({alert['severity']})\n"

        if not status['recent_alerts']:
            report += "- No recent alerts\n"

        report += "\n## Current Metrics\n"
        for scraper_name, metrics in self.current_metrics.items():
            report += f"- {scraper_name}: {metrics.records_found} records, {metrics.success_rate:.1%} success rate\n"

        return report

# Global monitor instance
_monitor_instance = None

def get_monitor() -> GovernmentDataMonitor:
    """Get the global monitor instance."""
    global _monitor_instance
    if _monitor_instance is None:
        _monitor_instance = GovernmentDataMonitor()
    return _monitor_instance

# Convenience functions
def record_scraper_metrics(scraper_name: str, **metrics_kwargs) -> None:
    """Record metrics for a scraper operation."""
    monitor = get_monitor()
    metrics = MonitoringMetrics(
        timestamp=datetime.now(),
        scraper_name=scraper_name,
        **metrics_kwargs
    )
    monitor.record_metrics(scraper_name, metrics)

def get_monitoring_status() -> Dict[str, Any]:
    """Get current monitoring status."""
    monitor = get_monitor()
    return monitor.get_monitoring_status()

def generate_health_report() -> str:
    """Generate a health report."""
    monitor = get_monitor()
    return monitor.generate_health_report()
