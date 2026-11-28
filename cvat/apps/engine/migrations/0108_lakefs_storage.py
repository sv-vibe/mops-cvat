# SPDX-License-Identifier: MIT

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("engine", "0107_remove_annotationguide_is_public")]

    operations = [
        migrations.AlterField(
            model_name="cloudstorage",
            name="provider_type",
            field=models.CharField(
                choices=[
                    ("AWS_S3_BUCKET", "Amazon S3"),
                    ("LAKEFS", "lakeFS"),
                    ("AZURE_CONTAINER", "Azure Blob Storage"),
                    ("GOOGLE_CLOUD_STORAGE", "Google Cloud Storage"),
                ],
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="cloudstorage",
            name="resolved_commit",
            field=models.CharField(editable=False, max_length=64, null=True),
        ),
        migrations.AddField(
            model_name="data",
            name="lakefs_source",
            field=models.JSONField(editable=False, null=True),
        ),
    ]
