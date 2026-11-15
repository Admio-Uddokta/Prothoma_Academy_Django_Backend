from django.db import migrations


def backfill_approval_titles(apps, schema_editor):
    ApprovalRequest = apps.get_model("operations", "ApprovalRequest")
    Course = apps.get_model("courses", "Course")
    Bundle = apps.get_model("courses", "Bundle")
    User = apps.get_model("authentication", "User")

    action_map = {"create": "Add", "update": "Update", "delete": "Delete"}

    for req in ApprovalRequest.objects.all():
        workflow = req.content_payload or {}
        if not workflow.get("workflow_action"):
            continue

        action = str(workflow.get("workflow_action") or "").lower()
        label = action_map.get(action, action.capitalize())
        updates = {}

        new_subtitle = f"{label} request"
        if req.subtitle != new_subtitle:
            updates["subtitle"] = new_subtitle

        rt = req.request_type
        new_title = req.title

        owner = User.objects.filter(pk=req.submitted_by_id).first()
        owner_name = owner.email if owner else "User"

        if rt == "profile":
            full_name = (workflow.get("payload") or {}).get("full_name") or owner_name
            new_title = f"{full_name} — Profile Update"
        elif rt == "teacher_signup":
            full_name = (workflow.get("payload") or {}).get("full_name") or owner_name
            new_title = f"{full_name} — Teacher Signup"
        elif rt in ("course", "bundle"):
            payload = workflow.get("payload") or {}
            new_title = payload.get("name") or (
                (Course if rt == "course" else Bundle)
                .objects.filter(pk=workflow.get("target_id"))
                .values_list("name", flat=True)
                .first()
            )
        elif rt == "manual_enrollment":
            payload = workflow.get("payload") or {}
            student = User.objects.filter(pk=payload.get("user_id")).first()
            student_name = student.email if student else "Student"
            course = Course.objects.filter(pk=payload.get("course_id")).first()
            new_title = f"{student_name} — {course.name if course else 'Course'}"

        if new_title and req.title != new_title:
            updates["title"] = str(new_title)[:255]

        if updates:
            ApprovalRequest.objects.filter(pk=req.pk).update(**updates)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('operations', '0003_alter_approvalrequest_request_type'),
    ]

    operations = [
        migrations.RunPython(backfill_approval_titles, noop_reverse),
    ]
