from django.db import migrations, models


def keep_published_posts_visible(apps, schema_editor):
    Post = apps.get_model("instagram", "Post")
    Post.objects.using(schema_editor.connection.alias).filter(is_active=True).update(
        is_approved=True
    )


class Migration(migrations.Migration):
    dependencies = [("instagram", "0002_comment_text")]

    operations = [
        migrations.AddField(
            model_name="post",
            name="is_approved",
            field=models.BooleanField(
                default=False,
                help_text="Approved posts can be viewed publicly when active.",
            ),
        ),
        migrations.RunPython(keep_published_posts_visible, migrations.RunPython.noop),
    ]
