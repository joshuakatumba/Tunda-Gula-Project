from django.db import models


class JobRun(models.Model):
    """One run of a nightly job. Kept so a restart never runs a job twice in one day,
    and so the team can see what ran, how long it took and what went wrong."""

    name = models.CharField(max_length=60, db_index=True)
    day = models.DateField(db_index=True, help_text="Kampala date the run belongs to")
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    ok = models.BooleanField(null=True, help_text="Empty while running")
    manual = models.BooleanField(default=False)
    output = models.TextField(blank=True, default="", help_text="The last lines the job printed")

    class Meta:
        db_table = "tg_job_runs"
        ordering = ["-started_at"]

    def __str__(self):
        state = "running" if self.ok is None else ("ok" if self.ok else "failed")
        return f"{self.name} {self.day} ({state})"
