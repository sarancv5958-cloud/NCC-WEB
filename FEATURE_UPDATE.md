# Rank assignment and Senior Under Officer media publishing

## ANO rank control
Open **Dashboard → Cadets**. For each approved cadet, choose a rank and press **Save rank**. Available ranks:
- Cadet
- Lance Corporal
- Corporal
- Sergeant
- Company Quartermaster Sergeant
- Junior Under Officer
- Senior Under Officer

Only `admin` and `ano` roles can change ranks. Every update is written to the audit log. The cadet sees the assigned rank on their dashboard. The cadet CSV export also includes the rank.

## Senior Under Officer publishing
A user whose role is `suo` can open **Dashboard → Posts & media → Create activity post** and upload multiple supported images/videos. They can choose Public or Internal visibility. A SUO cannot approve registrations, change ranks, or access ANO-only administration. JUO publishing remains controlled by the ANO's existing `can_publish` permission.

## Existing database compatibility
On startup, the app checks the existing `users` table and adds the `rank` column if it is missing. Existing users, posts, attendance, media metadata, and other records are preserved.
