"""Turn an idea into a task, job or project, in one transaction."""
from sqlalchemy.orm import Session

from ..models import Idea, Versioned
from .common import Invalid, first_line
from .items import create_job, create_project, create_task


def promote_idea(
    db: Session,
    idea: Idea,
    target: str,
    title: str | None = None,
    project_id: int | None = None,
    column_id: int | None = None,
) -> Versioned:
    if idea.status == "promoted":
        raise Invalid("idea already promoted")
    title = (title or first_line(idea.body_md)).strip()
    body = idea.body_md
    tags = list(idea.tags or [])
    result: Versioned
    if target == "project_task":
        pid = project_id or idea.project_id
        if not pid:
            raise Invalid("project_task needs a project_id")
        result = create_task(
            db,
            {"title": title, "description_md": body, "tags": tags, "project_id": pid, "column_id": column_id},
        )
        result_type = "task"
    elif target in ("life_task", "job_task"):
        result = create_task(
            db,
            {"title": title, "description_md": body, "tags": tags, "domain": target.split("_")[0]},
        )
        result_type = "task"
    elif target == "project":
        result = create_project(db, {"name": title, "description_md": body, "tags": tags})
        result_type = "project"
    elif target == "job":
        result = create_job(db, {"company": title, "notes_md": body, "tags": tags})
        result_type = "job"
    else:
        raise Invalid(f"unknown target {target}")
    idea.status = "promoted"
    idea.promoted_to_type = result_type
    idea.promoted_to_id = result.id
    db.flush()
    return result
