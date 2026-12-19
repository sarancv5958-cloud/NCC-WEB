# Render deployment

This project uses Flask + SQLite. The included `render.yaml` defines a paid Starter web service with a 1 GB persistent disk mounted at `/var/data`. The SQLite database and uploaded photos/videos are stored on that disk.

1. Push the contents of this folder to the root of a GitHub repository.
2. In Render choose **New → Blueprint** and connect the repository.
3. Set the secret `NCC_ADMIN_PASSWORD` when Render asks for it. Use a strong password and keep it private.
4. Deploy. The initial ANO registration number defaults to `ANO001`.
5. Log in using registration number `ANO001` and the `NCC_ADMIN_PASSWORD` you supplied.
6. If an older database already exists, the app adds the new `rank` column automatically; it does not erase cadet records.

The initial ANO account is created only when the users table is empty. Changing `NCC_ADMIN_PASSWORD` later does not reset an existing account password. Do not delete the persistent disk to reset credentials.

## New permissions
- **ANO / College Admin:** assign or change each approved cadet's rank in Dashboard → Cadets.
- **SUO:** can publish activity posts with photos and videos in Dashboard → Posts & media. SUO does not get permission to assign ranks or approve cadets.
- **JUO:** can publish only when ANO enables the publishing permission in Staff & permissions.
- **Cadets:** see their current assigned rank on their dashboard.

## Media
Public posts are visible to visitors. Internal posts require an approved signed-in member. Only publish photos/videos publicly when the unit has permission to share them.
