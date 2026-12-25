# Documentation

## Database

- [Schema and attributes](database/DATABASE_SCHEMA.md)
- [Architecture diagram](database/DATABASE_SCHEMA.drawio) — open with diagrams.net.
- [PostgreSQL schema](database/postgresql.sql)

Patients own records; each record has one form. Repeated visits and history
entries use child tables. Original scan references belong to the record.

Saving does not require review. `review_status` is true when every flagged
field has been shown on screen, or no fields needed review.
