# Meeting 4 Design

## 1. Lead pipeline
New Enquiry -> Contacted -> Interested -> Demo Scheduled -> Follow-up -> Admission Confirmed -> Fees Paid -> Student Enrolled
Any open stage -> Not Interested (reason required).

| Stage | Set by | How |
|---|---|---|
| New Enquiry | Staff / upload / API | Enquiry saved |
| Contacted | Telecaller, counsellor | First completed follow-up |
| Interested, Follow-up | Telecaller, counsellor | Status update |
| Demo Scheduled | Telecaller, counsellor | Scheduling a Demo |
| Admission Confirmed | Counsellor, manager | Admission form |
| Fees Paid | System | Paid = total fees |
| Student Enrolled | Manager, admin | Enrol button |

Every change is stored with system date, time and user.

## 2. Follow-up workflow
Schedule (date, time, mode) -> Pending -> Completed (remark required, next follow-up optional) / Rescheduled / Cancelled.
A Pending follow-up past its time shows as Missed.

## 3. Reminders (in-app)
Upcoming (next 24 hours), overdue, demo, documents pending, fee pending.
SMS, WhatsApp and email are not included.

## 4. Lead assignment
- Lead added by a counsellor or telecaller stays with them.
- Otherwise round-robin among available counsellors.
- Manager can assign manually.
- Marking a user unavailable moves their open leads.

## 5. Duplicate handling
Mobile number is normalised to 10 digits and is unique. A repeat enquiry is merged into the old lead and listed in enquiry history. Bulk upload skips duplicates and reports counts.

## 6. Database
users 1-* leads 1-* enquiries, followups, activity_log; leads 1-1 admissions. See schema.sql.

## 7. API (JSON; paths start with /crm; call /api/login first and keep the cookie)
| Purpose | Method and path | Body / query |
|---|---|---|
| Login | POST /api/login | username, password |
| Create lead | POST /api/leads | name, mobile, email, course, city, source |
| Search leads | GET /api/leads | name, mobile, course, city, status, source, counsellor, from, to |
| Update status | PATCH /api/leads/{id}/status | status, reason |
| Add follow-up | POST /api/leads/{id}/followups | due_at, mode, remarks |
| Assign lead | POST /api/leads/{id}/assign | user_id (empty = round robin) |
| Dashboard | GET /api/dashboard | |

Meta Ads leads can be sent to Create Lead with source "Meta Ads". A direct Meta connection is not built.

## 8. Wireframes
    Dashboard                              Lead screen
    +------+-----------------------+       +------+---------------------------+
    | Menu | [Total][Today][Due]   |       | Menu | Name, mobile, status      |
    |      | [Missed][Pending]     |       |      | [pipeline stages]         |
    |      | [Admissions][Calls]   |       |      | Follow-ups   | Status     |
    |      | Due list  | Pipeline  |       |      | Timeline     | Admission  |
    +------+-----------------------+       +------+--------------+------------+
