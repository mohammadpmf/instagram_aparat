from django.core.management import call_command
from django.db import migrations


def create_shared_cache_table(apps, schema_editor):
    call_command(
        "createcachetable",
        "instaclone_shared_cache",
        database=schema_editor.connection.alias,
        verbosity=0,
    )


class Migration(migrations.Migration):
    dependencies = [("instagram", "0003_post_is_approved")]

    operations = [
        migrations.RunPython(create_shared_cache_table, migrations.RunPython.noop),
    ]
