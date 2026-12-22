# Email when a scheduled job fails or cannot start. A trigger that never fires
# without an error is not detected.
resource "google_monitoring_notification_channel" "owner" {
  count        = var.alert_email == null ? 0 : 1
  display_name = "Owner email"
  type         = "email"
  labels       = { email_address = var.alert_email }
  depends_on   = [google_project_service.required]
}

resource "google_monitoring_alert_policy" "job_failed" {
  count                 = var.alert_email == null ? 0 : 1
  display_name          = "Demo job failed"
  combiner              = "OR"
  notification_channels = [google_monitoring_notification_channel.owner[0].id]

  conditions {
    display_name = "A Cloud Run job execution failed"
    condition_threshold {
      filter          = "resource.type = \"cloud_run_job\" AND metric.type = \"run.googleapis.com/job/completed_execution_count\" AND metric.labels.result = \"failed\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "0s"
      aggregations {
        alignment_period     = "300s"
        per_series_aligner   = "ALIGN_SUM"
        cross_series_reducer = "REDUCE_SUM"
        group_by_fields      = ["resource.labels.job_name"]
      }
    }
  }

  documentation {
    mime_type = "text/markdown"
    content   = "The demo keeps showing its last good forecast. Check the job log for `demo_forecast_failed`."
  }
}

resource "google_monitoring_alert_policy" "trigger_failed" {
  count                 = var.alert_email == null ? 0 : 1
  display_name          = "Demo schedule failed"
  combiner              = "OR"
  notification_channels = [google_monitoring_notification_channel.owner[0].id]

  conditions {
    display_name = "Cloud Scheduler could not start a job"
    condition_matched_log {
      filter = "resource.type=\"cloud_scheduler_job\" AND severity>=ERROR"
    }
  }

  alert_strategy {
    notification_rate_limit {
      period = "3600s"
    }
  }
}
