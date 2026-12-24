# PocketBase Cross-Device Sync Setup (5 Steps)

This guide sets up a personal PocketBase (`v0.23+`) relay for syncing append-only `play_events` and Last-Write-Wins `user_settings` between Windows and Android instances of Sona (accessible via the diagnostic workbench launched with `--dart-define=UI=debug`).

## 1. Download and start PocketBase
- **Local Windows / LAN test:** Download the latest PocketBase Windows x64 binary from the official PocketBase release page and start it:
  ```powershell
  .\pocketbase.exe serve --http=0.0.0.0:8090
  ```
- **Linux VPS (HTTPS recommended):** Place `pocketbase` in `/opt/pocketbase/` and run behind Caddy/Nginx (or use PocketBase's built-in Let's Encrypt auto-TLS):
  ```bash
  ./pocketbase serve --https=pb.yourdomain.com
  ```

## 2. Create the Admin (Superuser) account
Open the Admin UI (`http://127.0.0.1:8090/_/` locally or `https://pb.yourdomain.com/_/` on your VPS) and create your initial superuser account.

## 3. Import the sync collections schema
1. In PocketBase Admin UI, open **Settings → Import collections**.
2. Load [`docs/pocketbase_collections.json`](pocketbase_collections.json) (choose **Merge** so the built-in `users` auth collection stays intact).
3. Review the two collections (`play_events` and `user_settings`), confirm both link `user` to `users` (`_pb_users_auth_`), and click **Review and Import**.
   - `play_events` is append-only (`deleteRule: null`) with a unique index on `client_id` and user-scoped rules (`user = @request.auth.id`).
   - `user_settings` enforces one LWW settings document per user (`UNIQUE (user)`) with `user = @request.auth.id`.

## 4. Create your personal sync user
In the Admin UI, open **Collections → `users` → New record** and create one user account (email + password) that all of your Sona devices will share.

## 5. Connect Sona (Debug Workbench)
1. Launch Sona with `flutter run -d windows --dart-define=UI=debug` and open the **Sync** tab.
2. Enter your PocketBase URL (e.g., `http://127.0.0.1:8090`, `http://<LAN-IP>:8090`, or `https://pb.yourdomain.com`), click **Save URL**, and click **Test Connection**.
3. Sign in with the `users` email and password from Step 4. The auth token is stored strictly in OS secure storage (`flutter_secure_storage`) and never written to SQLite.
4. Click **Sync Now** (or enable **Auto-Sync**) on Device A and Device B to merge cross-device analytics and EQ/loudness settings.
