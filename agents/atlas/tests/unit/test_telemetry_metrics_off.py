"""Spec 113: ADK metrics export is off (cost)."""

def test_adk_cloud_metrics_export_disabled():
    """Spec 113: importing the app drops ADK's Cloud Monitoring metrics reader
    (billed as Prometheus samples) while tracing stays available."""
    import app.fast_api_app  # noqa: F401  (applies the patch)
    from google.adk.telemetry import google_cloud

    hooks = google_cloud.get_gcp_exporters(
        enable_cloud_tracing=False, enable_cloud_metrics=True, enable_cloud_logging=False,
        google_auth=(None, "test-project"),
    )
    assert hooks.metric_readers == []
