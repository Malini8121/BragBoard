
from fastapi import FastAPI, Request, Form
from datetime import datetime, timedelta
from math import ceil

from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from database import SessionLocal
from models import (
    User,
    ShoutOut,
    ShoutOutRecipient,
    Reaction,
    Comment,
    Report,
    AdminLog
)
from auth import hash_password, verify_password


app = FastAPI()


# Session middleware
app.add_middleware(
    SessionMiddleware,
    secret_key="bragboard-development-secret-change-later"
)


# Static files and templates
app.mount("/static", StaticFiles(directory="app/static"), name="static")

templates = Jinja2Templates(directory="app/templates")


# Registration page
@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="register.html",
        context={}
    )


# Process registration
@app.post("/register", response_class=HTMLResponse)
def register_user(
    request: Request,
    name: str = Form(...),
    email: str = Form(...),
    department: str = Form(""),
    password: str = Form(...)
):
    db = SessionLocal()

    try:
        existing_user = db.query(User).filter(
            User.email == email
        ).first()

        if existing_user:
            return templates.TemplateResponse(
                request=request,
                name="register.html",
                context={
                    "error": "This email is already registered."
                },
                status_code=400
            )

        hashed_password = hash_password(password)

        new_user = User(
            name=name,
            email=email,
            department=department,
            password_hash=hashed_password,
            role="employee"
        )

        db.add(new_user)
        db.commit()

        return HTMLResponse(
            "<h2>Registration successful!</h2>"
            "<a href='/login'>Go to Login</a>"
        )

    finally:
        db.close()


# Login page
@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={}
    )


# Process login
@app.post("/login", response_class=HTMLResponse)
def login_user(
    request: Request,
    email: str = Form(...),
    password: str = Form(...)
):
    db = SessionLocal()

    try:
        user = db.query(User).filter(
            User.email == email
        ).first()

        if not user or not verify_password(
            password, user.password_hash
        ):
            return templates.TemplateResponse(
                request=request,
                name="login.html",
                context={
                    "error": "Invalid email or password."
                },
                status_code=400
            )

        request.session["user_id"] = user.id
        request.session["user_name"] = user.name
        request.session["user_role"] = user.role

        return RedirectResponse(
            url="/dashboard",
            status_code=303
        )

    finally:
        db.close()


# Logout
@app.get("/logout", response_class=HTMLResponse)
def logout(request: Request):
    request.session.clear()

    return HTMLResponse(
        "<h2>You have logged out successfully!</h2>"
        "<a href='/login'>Login Again</a>"
    )


# Employee dashboard with pagination
@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(
    request: Request,
    query: str = "",
    department: str = "",
    date_filter: str = "",
    page: int = 1
):

    user_id = request.session.get("user_id")

    if not user_id:
        return HTMLResponse(
            "<h2>Please login first!</h2>"
            "<a href='/login'>Go to Login</a>",
            status_code=401
        )

    user_name = request.session.get("user_name")
    user_role = request.session.get("user_role")

    search_query = query.strip().lower()
    selected_department = department.strip()
    selected_date_filter = date_filter.strip()

    # Pagination settings
    per_page = 5

    db = SessionLocal()

    try:
        employees = db.query(User).filter(
            User.id != user_id
        ).order_by(User.name).all()

        departments = [
            row[0] for row in db.query(
                User.department
            ).filter(
                User.department.isnot(None),
                User.department != ""
            ).distinct().order_by(
                User.department
            ).all()
        ]

        shoutout_records = db.query(
            ShoutOut, User.name, User.department
        ).join(
            User, ShoutOut.sender_id == User.id
        ).order_by(
            ShoutOut.created_at.desc()
        ).all()

        # Calculate date range
        today = datetime.now().date()

        if selected_date_filter == "today":
            start_date = today

        elif selected_date_filter == "7days":
            start_date = today - timedelta(days=6)

        elif selected_date_filter == "30days":
            start_date = today - timedelta(days=29)

        else:
            start_date = None

        shoutouts = []

        for shoutout, sender_name, sender_department in shoutout_records:

            recipient_names = db.query(
                User.name
            ).join(
                ShoutOutRecipient,
                User.id == ShoutOutRecipient.recipient_id
            ).filter(
                ShoutOutRecipient.shoutout_id == shoutout.id
            ).all()

            recipients = [
                name[0] for name in recipient_names
            ]

            # Keyword search
            if search_query:
                searchable_text = (
                    shoutout.message + " " +
                    sender_name + " " +
                    " ".join(recipients)
                ).lower()

                if search_query not in searchable_text:
                    continue

            # Department filter
            if selected_department:
                if sender_department != selected_department:
                    continue

            # Date filter
            if start_date:
                if shoutout.created_at.date() < start_date:
                    continue

            like_count = db.query(Reaction).filter(
                Reaction.shoutout_id == shoutout.id,
                Reaction.type == "like"
            ).count()

            clap_count = db.query(Reaction).filter(
                Reaction.shoutout_id == shoutout.id,
                Reaction.type == "clap"
            ).count()

            star_count = db.query(Reaction).filter(
                Reaction.shoutout_id == shoutout.id,
                Reaction.type == "star"
            ).count()

            comment_records = db.query(
                Comment, User.name
            ).join(
                User, Comment.user_id == User.id
            ).filter(
                Comment.shoutout_id == shoutout.id
            ).order_by(
                Comment.created_at.asc()
            ).all()

            comments = []

            for comment, commenter_name in comment_records:
                comments.append({
                    "content": comment.content,
                    "user_name": commenter_name,
                    "created_at": comment.created_at
                })

            shoutouts.append({
                "id": shoutout.id,
                "sender_name": sender_name,
                "sender_id": shoutout.sender_id,
                "message": shoutout.message,
                "created_at": shoutout.created_at,
                "recipients": recipients,
                "like_count": like_count,
                "clap_count": clap_count,
                "star_count": star_count,
                "comments": comments
            })

        # Calculate pagination
        total_shoutouts = len(shoutouts)

        total_pages = max(
            1,
            ceil(total_shoutouts / per_page)
        )

        # Keep page number within valid limits
        current_page = max(1, page)
        current_page = min(current_page, total_pages)

        # Calculate which shout-outs to display
        start_index = (current_page - 1) * per_page
        end_index = start_index + per_page

        paginated_shoutouts = shoutouts[
            start_index:end_index
        ]

        return templates.TemplateResponse(
            request=request,
            name="dashboard.html",
            context={
                "user_name": user_name,
                "user_role": user_role,
                "employees": employees,
                "shoutouts": paginated_shoutouts,
                "search_query": query,
                "departments": departments,
                "selected_department": selected_department,
                "selected_date_filter": selected_date_filter,

                # Pagination information
                "current_page": current_page,
                "total_pages": total_pages,
                "total_shoutouts": total_shoutouts,
                "has_previous": current_page > 1,
                "has_next": current_page < total_pages
            }
        )

    finally:
        db.close()


# Create a shout-out
@app.post("/shoutouts")
def create_shoutout(
    request: Request,
    recipient_ids: list[int] = Form(...),
    message: str = Form(...)
):

    user_id = request.session.get("user_id")

    if not user_id:
        return HTMLResponse(
            "<h2>Please login first!</h2>"
            "<a href='/login'>Login</a>",
            status_code=401
        )

    db = SessionLocal()

    try:
        message = message.strip()

        if not message:
            return HTMLResponse(
                "<h2>Please enter an appreciation message.</h2>"
                "<a href='/dashboard'>Back to Dashboard</a>",
                status_code=400
            )

        recipient_ids = list(set(recipient_ids))

        employees = db.query(User).filter(
            User.id.in_(recipient_ids),
            User.id != user_id
        ).all()

        if not employees or len(employees) != len(recipient_ids):
            return HTMLResponse(
                "<h2>Please select valid colleagues.</h2>"
                "<a href='/dashboard'>Back to Dashboard</a>",
                status_code=400
            )

        new_shoutout = ShoutOut(
            sender_id=user_id,
            message=message
        )

        db.add(new_shoutout)
        db.flush()

        for employee in employees:
            recipient = ShoutOutRecipient(
                shoutout_id=new_shoutout.id,
                recipient_id=employee.id
            )
            db.add(recipient)

        db.commit()

        return RedirectResponse(
            url="/dashboard",
            status_code=303
        )

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


# Edit a shout-out page
@app.get("/shoutouts/{shoutout_id}/edit", response_class=HTMLResponse)
def edit_shoutout_page(
    request: Request,
    shoutout_id: int
):

    user_id = request.session.get("user_id")

    if not user_id:
        return RedirectResponse(
            url="/login",
            status_code=303
        )

    db = SessionLocal()

    try:
        shoutout = db.query(ShoutOut).filter(
            ShoutOut.id == shoutout_id
        ).first()

        if not shoutout:
            return HTMLResponse(
                "<h2>Shout-out not found!</h2>",
                status_code=404
            )

        if shoutout.sender_id != user_id:
            return HTMLResponse(
                "<h2>Access Denied!</h2>"
                "<p>You can only edit your own shout-outs.</p>"
                "<a href='/dashboard#recognition'>Back to Dashboard</a>",
                status_code=403
            )

        return templates.TemplateResponse(
            request=request,
            name="edit_shoutout.html",
            context={
                "shoutout": shoutout
            }
        )

    finally:
        db.close()


# Process shout-out editing
@app.post("/shoutouts/{shoutout_id}/edit")
def update_shoutout(
    request: Request,
    shoutout_id: int,
    message: str = Form(...)
):

    user_id = request.session.get("user_id")

    if not user_id:
        return RedirectResponse(
            url="/login",
            status_code=303
        )

    db = SessionLocal()

    try:
        shoutout = db.query(ShoutOut).filter(
            ShoutOut.id == shoutout_id
        ).first()

        if not shoutout:
            return HTMLResponse(
                "<h2>Shout-out not found!</h2>",
                status_code=404
            )

        if shoutout.sender_id != user_id:
            return HTMLResponse(
                "<h2>Access Denied!</h2>"
                "<p>You can only edit your own shout-outs.</p>"
                "<a href='/dashboard#recognition'>Back to Dashboard</a>",
                status_code=403
            )

        message = message.strip()

        if not message:
            return HTMLResponse(
                "<h2>Message cannot be empty!</h2>"
                "<a href='/dashboard#recognition'>Go Back</a>",
                status_code=400
            )

        shoutout.message = message

        db.commit()

        return RedirectResponse(
            url="/dashboard#recognition",
            status_code=303
        )

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


# Add or update a reaction
@app.post("/react/{shoutout_id}")
def add_reaction(
    request: Request,
    shoutout_id: int,
    reaction_type: str = Form(...)
):

    user_id = request.session.get("user_id")

    if not user_id:
        return HTMLResponse(
            "<h2>Please login first!</h2>"
            "<a href='/login'>Login</a>",
            status_code=401
        )

    if reaction_type not in ["like", "clap", "star"]:
        return HTMLResponse(
            "<h2>Invalid reaction type!</h2>",
            status_code=400
        )

    db = SessionLocal()

    try:
        shoutout = db.query(ShoutOut).filter(
            ShoutOut.id == shoutout_id
        ).first()

        if not shoutout:
            return HTMLResponse(
                "<h2>Shout-out not found!</h2>",
                status_code=404
            )

        existing_reaction = db.query(Reaction).filter(
            Reaction.shoutout_id == shoutout_id,
            Reaction.user_id == user_id
        ).first()

        if existing_reaction:
            existing_reaction.type = reaction_type

        else:
            new_reaction = Reaction(
                shoutout_id=shoutout_id,
                user_id=user_id,
                type=reaction_type
            )
            db.add(new_reaction)

        db.commit()

        return RedirectResponse(
            url="/dashboard#recognition",
            status_code=303
        )

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


# Add a comment
@app.post("/comment/{shoutout_id}")
def add_comment(
    request: Request,
    shoutout_id: int,
    content: str = Form(...)
):

    user_id = request.session.get("user_id")

    if not user_id:
        return HTMLResponse(
            "<h2>Please login first!</h2>"
            "<a href='/login'>Login</a>",
            status_code=401
        )

    db = SessionLocal()

    try:
        shoutout = db.query(ShoutOut).filter(
            ShoutOut.id == shoutout_id
        ).first()

        if not shoutout:
            return HTMLResponse(
                "<h2>Shout-out not found!</h2>",
                status_code=404
            )

        content = content.strip()

        if not content:
            return HTMLResponse(
                "<h2>Please enter a comment.</h2>"
                "<a href='/dashboard#recognition'>Go Back</a>",
                status_code=400
            )

        new_comment = Comment(
            shoutout_id=shoutout_id,
            user_id=user_id,
            content=content
        )

        db.add(new_comment)
        db.commit()

        return RedirectResponse(
            url="/dashboard#recognition",
            status_code=303
        )

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


# Report a shout-out
@app.post("/report/{shoutout_id}")
def report_shoutout(
    request: Request,
    shoutout_id: int,
    reason: str = Form(...)
):

    user_id = request.session.get("user_id")

    if not user_id:
        return HTMLResponse(
            "<h2>Please login first!</h2>"
            "<a href='/login'>Login</a>",
            status_code=401
        )

    reason = reason.strip()

    if not reason:
        return HTMLResponse(
            "<h2>Please provide a reason for reporting.</h2>"
            "<a href='/dashboard#recognition'>Go Back</a>",
            status_code=400
        )

    db = SessionLocal()

    try:
        shoutout = db.query(ShoutOut).filter(
            ShoutOut.id == shoutout_id
        ).first()

        if not shoutout:
            return HTMLResponse(
                "<h2>Shout-out not found!</h2>",
                status_code=404
            )

        existing_report = db.query(Report).filter(
            Report.shoutout_id == shoutout_id,
            Report.reported_by == user_id
        ).first()

        if existing_report:
            return HTMLResponse(
                "<h2>You have already reported this shout-out.</h2>"
                "<a href='/dashboard#recognition'>Back to Dashboard</a>"
            )

        new_report = Report(
            shoutout_id=shoutout_id,
            reported_by=user_id,
            reason=reason,
            status="pending"
        )

        db.add(new_report)
        db.commit()

        return HTMLResponse(
            "<h2>Report submitted successfully!</h2>"
            "<p>Thank you for helping keep BragBoard respectful.</p>"
            "<a href='/dashboard#recognition'>Back to Dashboard</a>"
        )

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


# Resolve a report (Admin only)
@app.post("/admin/reports/{report_id}/resolve")
def resolve_report(
    request: Request,
    report_id: int
):

    user_id = request.session.get("user_id")

    if not user_id:
        return RedirectResponse(
            url="/login",
            status_code=303
        )

    db = SessionLocal()

    try:
        admin = db.query(User).filter(
            User.id == user_id
        ).first()

        if not admin or admin.role != "admin":
            return HTMLResponse(
                "<h2>Access Denied!</h2>",
                status_code=403
            )

        report = db.query(Report).filter(
            Report.id == report_id
        ).first()

        if not report:
            return HTMLResponse(
                "<h2>Report not found!</h2>",
                status_code=404
            )

        if report.status == "resolved":
            return RedirectResponse(
                url="/admin#reports",
                status_code=303
            )

        report.status = "resolved"

        admin_log = AdminLog(
            admin_id=admin.id,
            action=f"Resolved report #{report.id}",
            target_id=report.id,
            target_type="report"
        )

        db.add(admin_log)
        db.commit()

        return RedirectResponse(
            url="/admin#reports",
            status_code=303
        )

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


# Admin dashboard
@app.get("/admin", response_class=HTMLResponse)
def admin_dashboard(request: Request):

    user_id = request.session.get("user_id")

    if not user_id:
        return RedirectResponse(
            url="/login",
            status_code=303
        )

    db = SessionLocal()

    try:
        admin = db.query(User).filter(
            User.id == user_id
        ).first()

        if not admin or admin.role != "admin":
            return HTMLResponse(
                "<h2>Access Denied!</h2>"
                "<p>Only administrators can access this page.</p>"
                "<a href='/dashboard'>Back to Dashboard</a>",
                status_code=403
            )

        total_employees = db.query(User).count()
        total_shoutouts = db.query(ShoutOut).count()
        total_comments = db.query(Comment).count()
        total_reactions = db.query(Reaction).count()
        total_reports = db.query(Report).count()

        employees = db.query(User).order_by(
            User.name
        ).all()

        report_records = db.query(Report).order_by(
            Report.created_at.desc()
        ).all()

        reports = []

        for report in report_records:

            reporter = db.query(User).filter(
                User.id == report.reported_by
            ).first()

            shoutout = db.query(ShoutOut).filter(
                ShoutOut.id == report.shoutout_id
            ).first()

            if shoutout:
                sender = db.query(User).filter(
                    User.id == shoutout.sender_id
                ).first()

                reports.append({
                    "id": report.id,
                    "shoutout_id": report.shoutout_id,
                    "message": shoutout.message,
                    "sender_name": sender.name if sender else "Unknown",
                    "reporter_name": reporter.name if reporter else "Unknown",
                    "reason": report.reason,
                    "status": report.status,
                    "created_at": report.created_at
                })

        return templates.TemplateResponse(
            request=request,
            name="admin.html",
            context={
                "user_name": admin.name,
                "total_employees": total_employees,
                "total_shoutouts": total_shoutouts,
                "total_comments": total_comments,
                "total_reactions": total_reactions,
                "total_reports": total_reports,
                "employees": employees,
                "reports": reports
            }
        )

    finally:
        db.close()


# Home route
@app.get("/")
def home():
    return {"message": "Welcome to BragBoard!"}


# Delete a shout-out
@app.post("/shoutouts/{shoutout_id}/delete")
def delete_shoutout(
    request: Request,
    shoutout_id: int
):

    user_id = request.session.get("user_id")

    if not user_id:
        return RedirectResponse(
            url="/login",
            status_code=303
        )

    db = SessionLocal()

    try:
        shoutout = db.query(ShoutOut).filter(
            ShoutOut.id == shoutout_id
        ).first()

        if not shoutout:
            return HTMLResponse(
                "<h2>Shout-out not found!</h2>",
                status_code=404
            )

        if shoutout.sender_id != user_id:
            return HTMLResponse(
                "<h2>Access Denied!</h2>"
                "<p>You can only delete your own shout-outs.</p>"
                "<a href='/dashboard#recognition'>Back to Dashboard</a>",
                status_code=403
            )

        # Delete related records first
        db.query(Comment).filter(
            Comment.shoutout_id == shoutout_id
        ).delete(synchronize_session=False)

        db.query(Reaction).filter(
            Reaction.shoutout_id == shoutout_id
        ).delete(synchronize_session=False)

        db.query(Report).filter(
            Report.shoutout_id == shoutout_id
        ).delete(synchronize_session=False)

        db.query(ShoutOutRecipient).filter(
            ShoutOutRecipient.shoutout_id == shoutout_id
        ).delete(synchronize_session=False)

        db.delete(shoutout)

        db.commit()

        return RedirectResponse(
            url="/dashboard#recognition",
            status_code=303
        )

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()
