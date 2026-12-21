from backend.app.database import db


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.String(32), primary_key=True)
    email = db.Column(db.String(254), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.String(32), nullable=False)

    access_tokens = db.relationship(
        "AccessToken", back_populates="user", cascade="all, delete-orphan"
    )
    job_applications = db.relationship(
        "JobApplication", back_populates="user", cascade="all, delete-orphan"
    )
    candidate_profile = db.relationship(
        "CandidateProfile", back_populates="user", cascade="all, delete-orphan",
        uselist=False,
    )
    resumes = db.relationship(
        "CandidateResume", back_populates="user", cascade="all, delete-orphan"
    )


class CandidateProfile(db.Model):
    __tablename__ = "candidate_profiles"
    __table_args__ = (
        db.CheckConstraint(
            "role_track IN ('it', 'teaching', 'both')",
            name="ck_candidate_profiles_role_track",
        ),
        db.CheckConstraint(
            "work_mode IN ('any', 'remote', 'hybrid', 'onsite')",
            name="ck_candidate_profiles_work_mode",
        ),
        db.CheckConstraint(
            "years_experience BETWEEN 0 AND 60",
            name="ck_candidate_profiles_experience",
        ),
    )

    user_id = db.Column(
        db.String(32), db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    first_name = db.Column(db.String(80), nullable=False, default="")
    last_name = db.Column(db.String(80), nullable=False, default="")
    headline = db.Column(db.String(160), nullable=False, default="")
    role_track = db.Column(db.String(20), nullable=False, default="it")
    target_roles = db.Column(db.JSON, nullable=False, default=list)
    location = db.Column(db.String(160), nullable=False, default="")
    work_mode = db.Column(db.String(20), nullable=False, default="any")
    years_experience = db.Column(db.Integer, nullable=False, default=0)
    skills = db.Column(db.JSON, nullable=False, default=list)
    teaching_subjects = db.Column(db.JSON, nullable=False, default=list)
    preferred_locations = db.Column(db.JSON, nullable=False, default=list)
    bio = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.String(32), nullable=False)
    updated_at = db.Column(db.String(32), nullable=False)

    user = db.relationship("User", back_populates="candidate_profile")


class CandidateResume(db.Model):
    __tablename__ = "candidate_resumes"
    __table_args__ = (
        db.CheckConstraint(
            "file_size BETWEEN 1 AND 5242880", name="ck_candidate_resumes_size"
        ),
        db.CheckConstraint(
            "parse_status IN ('parsed', 'no_text')",
            name="ck_candidate_resumes_parse_status",
        ),
        db.Index("idx_candidate_resumes_user_created", "user_id", "created_at"),
    )

    id = db.Column(db.String(32), primary_key=True)
    user_id = db.Column(
        db.String(32), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    original_filename = db.Column(db.String(180), nullable=False)
    media_type = db.Column(db.String(100), nullable=False)
    file_size = db.Column(db.Integer, nullable=False)
    sha256 = db.Column(db.String(64), nullable=False)
    storage_name = db.Column(db.String(80), nullable=False, unique=True)
    parse_status = db.Column(db.String(20), nullable=False)
    extracted_text = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.String(32), nullable=False)

    user = db.relationship("User", back_populates="resumes")


class AccessToken(db.Model):
    __tablename__ = "access_tokens"

    token_hash = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(
        db.String(32),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    expires_at = db.Column(db.String(32), nullable=False, index=True)
    created_at = db.Column(db.String(32), nullable=False)

    user = db.relationship("User", back_populates="access_tokens")


class JobApplication(db.Model):
    __tablename__ = "job_applications"
    __table_args__ = (
        db.CheckConstraint(
            "status IN ('saved', 'applied', 'interviewing', 'offer', 'rejected', "
            "'withdrawn')",
            name="ck_job_applications_status",
        ),
        db.Index("idx_job_applications_user_created", "user_id", "created_at"),
        db.Index("idx_job_applications_user_status", "user_id", "status"),
    )

    id = db.Column(db.String(32), primary_key=True)
    user_id = db.Column(
        db.String(32), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    company = db.Column(db.String(200), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    location = db.Column(db.String(200))
    url = db.Column(db.String(2048))
    status = db.Column(db.String(32), nullable=False, default="saved")
    notes = db.Column(db.String(10000))
    applied_on = db.Column(db.String(10))
    created_at = db.Column(db.String(32), nullable=False)
    updated_at = db.Column(db.String(32), nullable=False)

    user = db.relationship("User", back_populates="job_applications")
