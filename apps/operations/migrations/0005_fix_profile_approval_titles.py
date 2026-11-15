from django.db import migrations


def fix_profile_titles(apps, schema_editor):
    ApprovalRequest = apps.get_model("operations", "ApprovalRequest")
    TeacherProfile = apps.get_model("teacher_dashboard", "TeacherProfile")

    for req in ApprovalRequest.objects.filter(request_type__in=["profile", "teacher_signup"]):
        payload = (req.content_payload or {}).get("payload") or {}
        display_name = payload.get("full_name")

        if not display_name:
            profile = TeacherProfile.objects.filter(user_id=req.submitted_by_id).first()
            display_name = (getattr(profile, "full_name", None) or display_name) if profile else None

        if not display_name:
            owner = apps.get_model("authentication", "User").objects.filter(pk=req.submitted_by_id).first()
            display_name = owner.email if owner else "User"

        if req.request_type == "profile":
            new_title = f"{display_name} — Profile Update"
        else:
            new_title = f"{display_name} — Teacher Signup"

        if req.title != new_title:
            req.title = new_title[:255]
            req.save(update_fields=["title"])


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('operations', '0004_backfill_approval_titles'),
    ]

    operations = [
        migrations.RunPython(fix_profile_titles, noop_reverse),
    ]
