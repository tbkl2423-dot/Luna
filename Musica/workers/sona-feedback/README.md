# Sona Feedback Worker

Cloudflare Worker (`sona-feedback`) that validates in-app feedback submissions from Sona Desktop (`POST /feedback`) and relays them to Discord as sanitized embeds.

## Security

- Never put the Discord webhook URL in source code, `cloudflare.config.ts`, or Git.
- Configure it exclusively as a Cloudflare Worker secret named `DISCORD_WEBHOOK_URL`.
- No client IP addresses, message bodies, or contact details are written to logs.

## Commands

```powershell
cd workers/sona-feedback
npm install
npm test
cf deploy --dry-run
cf deploy
```

To set the `DISCORD_WEBHOOK_URL` secret without saving it in shell history:

```powershell
$sec = Read-Host -Prompt "Discord Webhook URL" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
try {
  $val = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
  cf workers secrets update DISCORD_WEBHOOK_URL --worker sona-feedback --type secret_text --text $val
} finally {
  [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}
```
