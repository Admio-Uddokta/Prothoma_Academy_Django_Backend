# Prothoma Academy — Django Backend & Database Design

Derived from the Figma screens: Home, Login/Signup/OTP/New Password, All Courses,
Single/Bundle Course Details, Teachers/Teacher Details, Dashboard, My Courses,
Enrolled Course Details (Lesson → Video / MCQ / CQ / Quiz), Payment, Account
(Profile, Password, Payment History, Help Center), Notifications, FAQ, Support
Center, About.

## 1. App breakdown (Django apps)

| App | Responsibility |
|---|---|
| `accounts` | Custom User, Profile, OTP verification, address |
| `courses` | Category, Teacher, Course, Bundle, Chapter, Enrollment, Review |
| `lessons` | Lesson (video/mcq/cq/quiz container), LessonProgress |
| `quizzes` | Question, Choice, QuizAttempt, AttemptAnswer, CQAnswer (uploaded file) |
| `payments` | Order, Payment, Coupon, Transaction history |
| `notifications` | Notification, NotificationPreference |
| `support` | FAQ, HelpCenterArticle, SupportTicket |

## 2. Core entities & relationships (ERD summary)

```
User (accounts) 1───1 Profile
User 1───* Enrollment *───1 Course
User 1───* Order 1───1 Payment
User 1───* Notification
User 1───* LessonProgress *───1 Lesson
User 1───* QuizAttempt *───1 Lesson (quiz/mcq/cq type)

Teacher 1───* Course
Category 1───* Course
Course *───* Bundle  (through BundleCourse)
Course 1───* Chapter 1───* Lesson
Lesson 1───1 VideoContent (optional)
Lesson 1───* Question (for MCQ/Quiz/CQ) 1───* Choice
Course 1───* Review *───1 User
Order 1───* OrderItem *───1 Course/Bundle
Coupon 1───* Order
```

## 3. Why this shape (mapped to screens)

- **Login / Signup / OTP / New Password** → `accounts.User` (email or phone login),
  `accounts.OTP` for verification codes with expiry, `is_verified` flag.
- **Home / All Courses / All Teachers** → `courses.Category`, `courses.Teacher`,
  `courses.Course` with search/filter fields (level, price, rating, is_bundle).
- **Single Course Details / Bundle Course Details** → `Course.chapters`,
  `Chapter.lessons`, `Bundle` (a Course grouping via `BundleCourse` M2M-through
  so a bundle has price != sum of parts), curriculum outline, "what you'll learn"
  bullet points (`CourseHighlight`).
- **Teacher Details** → `Teacher` profile (bio, designation, socials) + reverse
  FK to `Course`.
- **Dashboard** (streak, badges, continue learning) → `LessonProgress`
  (`is_completed`, `last_accessed`), `UserStreak`, `Badge`/`UserBadge`.
- **My Courses / Enrolled Course Details (tabs)** → `Enrollment`
  (`progress_percent`, `enrolled_at`, `expires_at`), tabs map to
  `Chapter`→`Lesson` listing plus a "resources/objectives" field on Lesson.
- **Lesson screens: Video / MCQ / CQ / Quiz** → single `Lesson` model with a
  `lesson_type` choice field (`video`, `mcq`, `cq`, `quiz`, `text`), and
  type-specific related models: `Question`+`Choice` (MCQ/Quiz), free-text
  `Question` with file upload answer (CQ — Bangladeshi board-exam style
  "creative question"), `VideoContent` (url, duration).
- **Payment / Payment History** → `Order`, `OrderItem`, `Payment`
  (gateway, transaction_id — icon set suggests bKash/Nagad/card, BDT currency),
  `Coupon` for discounts.
- **Account: Profile / Password / Payment History / Help Center** →
  `Profile` (avatar, phone, bio), password reset flow reuses `OTP`,
  `Payment` history query, `support.FAQ` / `SupportTicket`.
- **Notifications** → `Notification` (type, message, is_read, related object
  via generic FK for course/payment/system alerts).
- **FAQ / Support Center / About** → mostly static content models
  (`FAQ`, `HelpCenterArticle`, `AboutSection`) — CMS-like, editable from admin.

## 4. Notes on design choices

- Single `Lesson` model with `lesson_type` (not 4 separate tables) keeps
  chapter ordering simple and lets the frontend fetch one lesson list per
  chapter regardless of type.
- `Enrollment` is the join table between `User` and `Course`/`Bundle` and is
  the natural place for progress tracking and access expiry (useful if
  courses are sold as time-limited access).
- `QuizAttempt` + `AttemptAnswer` store submitted answers/scores rather than
  mutating `Question`, so history/analytics remain intact.
- CQ lessons need a file upload / long-text answer — modeled via
  `CQSubmission` (student's own answer, optionally graded manually by a
  teacher, matching the "cloud-upload" icon seen in CQ screens).
- Money fields use `DecimalField` (never Float) and currency is BDT.
- Bengali academic terms kept as-is: **CQ = সৃজনশীল প্রশ্ন (Creative Question)**,
  **MCQ = বহুনির্বাচনী প্রশ্ন**.

See the `.py` files in each app folder for the actual Django models.

## 5. Roles & scoped access (confirmed design)

`accounts.User.role` ∈ `super_admin | admin | teacher | manager | student`.

- **Super Admin** — unrestricted, full platform access.
- **Admin** — created by a Super Admin from their dashboard (email/phone +
  password, no OTP). One Admin can be granted access to **multiple**
  Teachers; their dashboard aggregates every assigned Teacher's courses.
- **Teacher** — full control over their own `Course`s only (`Course.teacher`).
  Creates their own **Manager** account(s) from their dashboard.
- **Manager** — created by a Teacher (email/phone + password, no OTP).
  Scoped to **exactly one** Teacher (the one who created them), but a single
  Teacher can have several Managers.
- **Student** — normal enrolled user, public signup only.

Admin and Manager share an **identical fixed permission set** once granted
access to a teacher — full CRUD on that teacher's courses/chapters/lessons/
questions, read access to enrollments & payments, and support-ticket
handling for that teacher. The only structural difference is grant *count*
(admin: many teachers, manager: exactly one), modeled by a single junction
table, `accounts.TeacherAccess`:

```
TeacherAccess
- grantee     -> User (role = admin or manager)
- teacher     -> courses.Teacher
- granted_by  -> User (super_admin for admin grants, teacher for manager grants)
```
`TeacherAccess.clean()` enforces: only admin/manager grantees allowed, and a
manager may only ever hold one row.

## 6. Account creation flow (confirmed design)

- **Public signup is Student/Teacher only.** Admin accounts are created
  internally by a Super Admin; Manager accounts internally by a Teacher —
  both skip OTP since the creator is already an authenticated trusted user
  (`is_verified=True` set directly on creation).
- A user signs up with **either** phone **or** email (not both required) —
  `User.email` and `User.phone` are both nullable but a DB `CheckConstraint`
  (`user_requires_email_or_phone`) guarantees at least one is present.
- `User.username` is an internal, auto-populated field (`= email or phone`)
  used as `USERNAME_FIELD`, so Django's auth machinery works uniformly
  whichever identifier was chosen.
- Signup with phone → SMS OTP (`accounts.OTP`, `purpose=signup`) sent to
  that phone; signup with email → email OTP sent to that email.
  `User.is_verified` flips to `True` once the OTP is confirmed.
- **Google OAuth**: `User.auth_provider="google"`, `google_id` stored,
  `email` pulled from Google's profile, `is_verified=True` immediately
  (Google already verifies the email) — no OTP, no password required
  (`set_unusable_password()`).
- Password reset reuses the same `OTP` model with `purpose=reset_password`,
  sent to whichever of phone/email the account has on file.

> Implementation note (not modeled here): a custom Django auth backend is
> needed so `authenticate()` can look up a user by either raw phone or raw
> email and resolve it to `username` before the standard password check.

## 7. Compatibility-preserving implementation boundary

The current backend already has production-shaped teacher and student API
contracts built around the old `apps.content` model paths. To keep the
existing Next.js teacher dashboard unchanged, the domain model implementations
now live in their owning apps while their existing `content_*` database table
names are retained. The old `apps.content.models` module only re-exports the
models for compatibility with code that has not been migrated yet.

The following domain apps are now registered:

- `apps.courses` — category, subcategory, course, certificate, bundle, and
  course-highlight models.
- `apps.lessons` — module, lesson, and lesson-resource models.
- `apps.quizzes` — MCQ/CQ models and attempt models.
- `apps.payments` — enrollment, manual payment, payment instruction, coupon,
  order, order-item, and transaction models.
- `apps.notifications` — notifications and per-user notification settings.
- `apps.support` — FAQ, help-center articles, and scoped support tickets.

The existing `apps.authentication` user table was extended additively with
the new roles, username compatibility field, auth provider, Google ID,
shared profile, streak, and badge models. `TeacherAccess` lives in
`apps.teacher_dashboard` so the existing teacher profile relation and API
remain unchanged.

The migration transition is intentionally database-preserving: the existing
`content_*` tables are reused, and the transition migrations do not recreate
or delete them. New code should import models from the domain app that owns
them; legacy imports can remain temporarily while remaining modules migrate.

